"""Lệnh AT UART cho A7680C: kiểm tra SIM/mạng, gửi SMS, gọi và gác máy.
Cần xác nhận firmware, baud, nguồn và dịch vụ thoại/SMS trên module thật.
Module này không điều khiển GPIO hay thiết lập Internet cho Pi.
"""
import logging
import re
import time
from ...config import SIM_CALL_SECONDS

LOG = logging.getLogger("pi-fall.sim.modem")

class ModemError(Exception):
    pass


class ATModem:
    """AT text-mode pho bien; CAN doi chieu manual dung model SIM.
    ATD...; chi duoc chap nhan KHONG co nghia nguoi nhan da nghe may.
    +CMGS chi bao modem/network nhan SMS, KHONG phai delivery report.
    Chi SimAlertWorker so huu cong; KHONG chay minicom/PPP cung luc.
    """
    def __init__(self, port, stopping):
        self.port = port
        self.stopping = stopping

    def response(self, timeout, prompt=False, cancellable=True):
        deadline = time.monotonic() + timeout
        data = bytearray()
        while time.monotonic() < deadline:
            if cancellable and self.stopping.is_set():
                raise ModemError("Dang dung chuong trinh")
            chunk = self.port.read(min(max(self.port.in_waiting, 1), 512))
            if not chunk:
                continue
            data.extend(chunk)
            if len(data) > 32768:
                raise ModemError("Phan hoi modem vuot gioi han")
            text = data.decode("ascii", errors="replace")
            lines = [line.strip() for line in text.splitlines()]
            if any(line == "ERROR" or line.startswith(("+CME ERROR:", "+CMS ERROR:"))
                   or line in ("NO CARRIER", "BUSY", "NO ANSWER", "NO DIALTONE")
                   for line in lines):
                raise ModemError("Modem tra loi ERROR/loi mang/cuoc goi")
            if prompt and b">" in data:
                return text
            if not prompt and "OK" in lines:
                return text
        raise ModemError("Timeout cho phan hoi modem")

    def command(self, command, timeout=3, prompt=False, cancellable=True):
        # Xoa URC/phan hoi cu truoc LENH MOI, khong xoa giua CMGS prompt va body.
        self.port.reset_input_buffer()
        self.port.write((command + "\r").encode("ascii"))
        return self.response(timeout, prompt, cancellable)

    def identify(self):
        def value(reply):
            return ' '.join(line.strip() for line in reply.splitlines()
                            if line.strip() and line.strip() != 'OK' and not line.strip().startswith('AT'))
        return dict(model=value(self.command('AT+CGMM')), firmware=value(self.command('AT+CGMR')))

    def prepare(self, deadline):
        while time.monotonic() < deadline and not self.stopping.is_set():
            try:
                self.command("AT", timeout=1)
                self.command("ATE0", timeout=1)
                reply = self.command("AT+CPIN?", timeout=2)
                if "+CPIN: READY" not in reply:
                    raise ModemError("SIM chua READY (kiem tra PIN/SIM)")
                registered = False
                for query in ("AT+CREG?", "AT+CEREG?"):
                    try:
                        reply = self.command(query, timeout=2)
                        # Dang ky home=1 hoac roaming=5.
                        if re.search(r"\+(?:CREG|CEREG):\s*\d+\s*,\s*[15](?:\s|,|$)", reply):
                            registered = True
                    except ModemError:
                        pass  # Mot so modem khong ho tro CEREG.
                if registered:
                    return
            except ModemError:
                pass
            self.stopping.wait(2)
        raise ModemError("Modem/SIM chua san sang hoac chua dang ky mang trong thoi han")

    def send_sms(self, phone, message):
        if not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone):
            raise ValueError('SMS recipient must be an international phone number')
        body = message.encode('ascii')  # Validate before entering the modem text prompt.
        if not body or len(body) > 160:
            raise ValueError('Use one nonempty ASCII SMS of at most 160 characters')
        self.command("AT+CMGF=1")
        self.command('AT+CSCS="GSM"')
        self.command(f'AT+CMGS="{phone}"', timeout=5, prompt=True)
        self.port.write(body + b"\x1a")
        reply = self.response(timeout=60)
        if not re.search(r"\+CMGS:\s*\d+", reply):
            raise ModemError("Khong co +CMGS xac nhan SMS")
        LOG.info("Modem da chap nhan SMS; chua xac nhan dien thoai da nhan.")

    def call(self, phone):
        if not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone):
            raise ValueError('Call recipient must be an international phone number')
        try:
            self.command(f"ATD{phone};", timeout=15)
            LOG.info("Modem chap nhan lenh goi; chua xac nhan nguoi nhan nghe may.")
            deadline = time.monotonic() + SIM_CALL_SECONDS
            buffer = b""
            while not self.stopping.is_set() and time.monotonic() < deadline:
                buffer = (buffer + self.port.read(min(max(self.port.in_waiting, 1), 512)))[-4096:]
                if any(value in buffer for value in (b"NO CARRIER", b"BUSY", b"NO ANSWER")):
                    break
        finally:
            try:
                # A76XX: ATH may be ignored unless CVHU=0; CHUP directly cancels voice calls.
                self.command("AT+CHUP", timeout=9, cancellable=False)
                calls = self.command('AT+CLCC', timeout=3, cancellable=False)
                if '+CLCC:' in calls:
                    raise ModemError('Modem still reports a call after AT+CHUP')
            except Exception as exc:
                raise ModemError('Cannot confirm call hangup; inspect modem immediately') from exc
