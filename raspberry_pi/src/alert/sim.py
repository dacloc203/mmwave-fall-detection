"""A7680C UART SMS/call (bản src cũ: gửi khi chưa có PUBACK).

KHÔNG còn dùng trong runtime: core 2 dùng sim_alert.py / sim_modem.py / sim_internet.py
(từ code_IOT) theo SIM_MODE. File này chỉ còn cho src/tools/hardware_check.py
(--modem/--sms/--call: định danh A7680C, AT+CHUP/CLCC) và tests/test_sim.py.
"""
from datetime import datetime
import logging
import os
import queue
import re
import subprocess
import threading
import time

LOG = logging.getLogger('pi-fall.sim')


SIM_PORT = "/dev/serial0"

SIM_BAUD = 115200  # Environment overrides are parsed by the CLI, not at import.

SIM_CALL_SECONDS = 25  # Thoi gian toi da tinh tu khi ATD duoc chap nhan.

SIM_COOLDOWN_SECONDS = 120  # Gom cac su kien gan nhau de tranh goi lien tuc.

SIM_EVENT_TTL = 180  # Bo yeu cau chua xu ly qua cu; queue chi nam trong RAM.

SIM_SETUP_TIMEOUT = 75  # Cho modem boot, SIM READY, dang ky mang.

WIFI_INTERFACE = "wlan0"

WIFI_POLL_SECONDS = 1.0

WIFI_STALE_SECONDS = 4.0

class WifiMonitor(threading.Thread):
    """Optional fast Wi-Fi-loss hint. PUBACK timeout also detects broker/Internet failure."""
    def __init__(self):
        super().__init__(name="wifi-monitor", daemon=True)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.value = None
        self.checked_at = 0.0

    def snapshot(self):
        with self.lock:
            if time.monotonic() - self.checked_at > WIFI_STALE_SECONDS:
                return None
            return self.value

    def run(self):
        previous = "initial"
        while not self.stopping.is_set():
            value = None
            try:
                result = subprocess.run(
                    ["nmcli", "-g", "GENERAL.STATE", "device", "show", WIFI_INTERFACE],
                    capture_output=True, text=True, timeout=2, check=True,
                    env={**os.environ, "LC_ALL": "C"},
                )
                match = re.match(r"\s*(\d+)", result.stdout)
                if match is None:
                    raise ValueError("Khong doc duoc GENERAL.STATE")
                # NM_DEVICE_STATE: 100=activated, 0=unknown, 10=unmanaged.
                state = int(match.group(1))
                value = None if state in (0, 10) else state == 100
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            with self.lock:
                self.value = value
                self.checked_at = time.monotonic()
            if value != previous:
                LOG.info("Wi-Fi: %s", {True: "connected", False: "disconnected", None: "UNKNOWN: kiem tra nmcli/wlan0"}[value])
                previous = value
            self.stopping.wait(WIFI_POLL_SECONDS)

    def close(self):
        self.stopping.set()
        self.join(timeout=3)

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

class SimAlertWorker(threading.Thread):
    """Gui SMS truoc roi goi; chi 1 job dang cho/hoat dong, co cooldown.
    Khong tu gui lai SMS neu timeout sau Ctrl-Z vi co the da gui thanh cong.
    Su kien da nhan van duoc xu ly neu Wi-Fi hoi phuc; dismiss chi tat coi.
    """
    def __init__(self, phone, port=SIM_PORT, baud=SIM_BAUD):
        super().__init__(name="sim-alert", daemon=True)
        self.phone, self.port, self.baud = phone, port, baud
        self.stopping = threading.Event()
        self.jobs = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.pending = False
        self.last_accepted = float("-inf")
        self.status = dict(stage='idle', event_id=None, reason=None, sms_submitted=False,
                           call_finished=False, error=None)

    def snapshot(self):
        with self.lock:
            return dict(self.status, pending=self.pending, running=self.is_alive())

    def _status(self, **values):
        with self.lock:
            self.status.update(values)

    def submit(self, *, event_id=None, reason='mqtt_unavailable', occurred_at=None):
        now = time.monotonic()
        with self.lock:
            if self.pending or now - self.last_accepted < SIM_COOLDOWN_SECONDS:
                LOG.warning("Gom canh bao SIM: dang xu ly hoac trong cooldown %ss.", SIM_COOLDOWN_SECONDS)
                return False
            self.pending = True
            self.last_accepted = now
            self.status = dict(stage='queued', event_id=event_id, reason=reason,
                               sms_submitted=False, call_finished=False, error=None)
        self.jobs.put_nowait((now, occurred_at or datetime.now().astimezone().isoformat(timespec="seconds"),
                             event_id, reason))
        return True

    def run(self):
        try:
            import serial
        except ImportError:
            LOG.error("Thieu pyserial: python -m pip install pyserial")
            return
        while not self.stopping.is_set():
            try:
                created_at, event_time, event_id, reason = self.jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if time.monotonic() - created_at > SIM_EVENT_TTL:
                    self._status(stage='expired')
                    LOG.warning("Bo canh bao SIM qua cu.")
                    continue
                # Mo cong lai trong luc modem dang boot; KHONG retry SMS/cuoc goi.
                deadline = min(created_at + SIM_EVENT_TTL, time.monotonic() + SIM_SETUP_TIMEOUT)
                port = None
                self._status(stage='preparing')
                while not self.stopping.is_set() and time.monotonic() < deadline:
                    try:
                        port = serial.Serial(self.port, self.baud, timeout=0.2,
                                             write_timeout=2, exclusive=True)
                        break
                    except (OSError, serial.SerialException):
                        self.stopping.wait(2)
                if port is None:
                    raise ModemError("Khong mo duoc UART SIM; kiem tra quyen/cong/nguon")
                with port:
                    modem = ATModem(port, self.stopping)
                    modem.prepare(deadline)
                    try:
                        modem.send_sms(self.phone, 'CANH BAO TE NGA! MQTT chua xac nhan. Kiem tra ngay. '
                                       + event_time + ' ID=' + (event_id or 'unknown')[:12])
                        self._status(stage='sms_submitted', sms_submitted=True)
                    except (ModemError, OSError):
                        self._status(stage='sms_unknown', error='SMS failed or delivery status unknown; no automatic resend')
                        LOG.exception("SMS loi/khong ro ket qua; KHONG tu gui lai de tranh trung.")
                        # ESC thoat text entry neu prompt/lenh bi gian doan.
                        port.write(b"\x1b")
                        self.stopping.wait(1)
                    if not self.stopping.is_set():
                        # Dong bo AT truoc khi goi, tranh lenh ATD bi coi la noi dung SMS.
                        modem.command("AT", timeout=3)
                        self._status(stage='calling')
                        modem.call(self.phone)
                        self._status(stage='finished', call_finished=True)
            except Exception:
                self._status(stage='error', error='Modem operation failed; inspect local logs')
                LOG.exception("Canh bao SIM chua hoan tat; kiem tra modem/mang/dich vu.")
            finally:
                with self.lock:
                    self.pending = False

    def close(self):
        self.stopping.set()
        self.join(timeout=15)
        if self.is_alive():
            LOG.warning("SIM worker chua dung; kiem tra cong UART.")

