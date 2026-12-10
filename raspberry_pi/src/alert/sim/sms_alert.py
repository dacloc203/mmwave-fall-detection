"""CHẾ ĐỘ 1: mất Wi-Fi + té ngã -> gửi SMS rồi gọi điện.
Thread network yêu cầu PWR_EN_SIM khi mất Wi-Fi; worker chờ modem khởi động (SIM_SETUP_TIMEOUT).
ACK/nút s không hủy cuộc gọi hoặc SMS đã xếp hàng (giữ hành vi cũ).
"""
from datetime import datetime
import logging
import queue
import re
import threading
import time
from ...config import (SIM_BAUD, SIM_PORT, SIM_PHONE, SIM_ALERT_ENABLED,
                      SIM_MODE, SIM_COOLDOWN_SECONDS, SIM_EVENT_TTL,
                      SIM_SETUP_TIMEOUT)
from .modem import ATModem, ModemError
from .. import perf_hook

LOG = logging.getLogger("pi-fall.sim.alert")


def create_sim_alert_worker():
    """Kiểm tra cấu hình trước khi core 2 khởi tạo GPIO và các thread."""
    if SIM_MODE != "call_sms":
        raise ValueError("SIM_MODE hiện chỉ hỗ trợ call_sms; xem hướng dẫn trong sim_internet.py.")
    phone = SIM_PHONE.strip()
    if phone and not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise ValueError("SIM_PHONE phải dạng +84..., bỏ số 0 đầu; chỉ dấu + và chữ số.")
    if SIM_BAUD <= 0:
        raise ValueError("SIM_BAUD phải > 0")
    if not phone or not SIM_ALERT_ENABLED:
        LOG.warning("Gọi/SMS chưa bật: cần SIM_PHONE và SIM_ALERT_ENABLED=True.")
        return None
    return SimAlertWorker(phone)


class SimAlertWorker(threading.Thread):
    """Gui SMS truoc roi goi; chi 1 job dang cho/hoat dong, co cooldown.
    Khong tu gui lai SMS neu timeout sau Ctrl-Z vi co the da gui thanh cong.
    Su kien da nhan van duoc xu ly neu Wi-Fi hoi phuc; dismiss chi tat coi.
    """
    def __init__(self, phone):
        super().__init__(name="sim-alert", daemon=True)
        self.phone = phone
        self.stopping = threading.Event()
        self.jobs = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.pending = False
        self.last_accepted = float("-inf")

    def submit(self):
        now = time.monotonic()
        with self.lock:
            if self.pending or now - self.last_accepted < SIM_COOLDOWN_SECONDS:
                LOG.warning("Gom canh bao SIM: dang xu ly hoac trong cooldown %ss.", SIM_COOLDOWN_SECONDS)
                return False
            self.pending = True
            self.last_accepted = now
        self.jobs.put_nowait((now, datetime.now().astimezone().isoformat(timespec="seconds")))
        return True

    def busy(self):
        """Dang co SMS/cuoc goi cho hoac dang chay: giu PWR_EN_SIM HIGH."""
        with self.lock:
            return self.pending

    def run(self):
        try:
            import serial
        except ImportError:
            LOG.error("Thieu pyserial: python -m pip install pyserial")
            return
        while not self.stopping.is_set():
            try:
                created_at, event_time = self.jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if time.monotonic() - created_at > SIM_EVENT_TTL:
                    LOG.warning("Bo canh bao SIM qua cu.")
                    continue
                # Mo cong lai trong luc modem dang boot; KHONG retry SMS/cuoc goi.
                deadline = min(created_at + SIM_EVENT_TTL, time.monotonic() + SIM_SETUP_TIMEOUT)
                port = None
                while not self.stopping.is_set() and time.monotonic() < deadline:
                    try:
                        port = serial.Serial(SIM_PORT, SIM_BAUD, timeout=0.2,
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
                        modem.send_sms(self.phone, "CANH BAO TE NGA! WiFi mat ket noi. Kiem tra ngay. " + event_time)
                        perf_hook.emit('sim_sms_sent')
                    except (ModemError, OSError):
                        perf_hook.emit('sim_sms_failed')
                        LOG.exception("SMS loi/khong ro ket qua; KHONG tu gui lai de tranh trung.")
                        # ESC thoat text entry neu prompt/lenh bi gian doan.
                        port.write(b"\x1b")
                        self.stopping.wait(1)
                    if not self.stopping.is_set():
                        # Dong bo AT truoc khi goi, tranh lenh ATD bi coi la noi dung SMS.
                        modem.command("AT", timeout=3)
                        modem.call(self.phone)
                        perf_hook.emit('sim_call_done')
            except Exception:
                LOG.exception("Canh bao SIM chua hoan tat; kiem tra modem/mang/dich vu.")
            finally:
                with self.lock:
                    self.pending = False

    def close(self):
        self.stopping.set()
        self.join(timeout=6)
        if self.is_alive():
            LOG.warning("SIM worker chua dung; kiem tra cong UART.")


def alert_via_sim_when_wifi_lost(wifi_connected, fall_detected, worker):
    """HAM 1: mat Wi-Fi + su kien nga -> gui SMS/goi o worker.
    PWR_EN_SIM do thread network yeu cau qua CallSmsNetworkMonitor.sim_power_needed().
    wifi_connected=None: chua biet, KHONG gia dinh la mat mang.
    """
    if wifi_connected is not False:
        return False
    if fall_detected and worker is not None:
        if not worker.is_alive():
            LOG.error("SIM worker khong hoat dong; chua gui duoc canh bao.")
            return False
        return worker.submit()
    if fall_detected:
        LOG.warning("Mat Wi-Fi + te nga, nhung SIM chua co so dien thoai/da vo hieu hoa.")
    return False
