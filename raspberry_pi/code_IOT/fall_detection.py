"""Nhận kết quả radar, lọc cửa sổ và phát sự kiện té ngã.
Chế độ mô phỏng không tạo RadarWorker, không mở USB UART, không nạp model.
Khung radar/model thật chưa hoàn thiện: xem radar_adapter.py và config.py.
"""
import logging
import math
from pathlib import Path
import queue
import threading
import time
from .config import (ADAPTER_READY, SERIAL_BAUD, SERIAL_PORT, MODEL_PATH,
                     PROJECT_ROOT, CLEAR_THRESHOLD, FALL_THRESHOLD,
                     CLEAR_WINDOWS, CONFIRM_WINDOWS, RESULT_MAX_AGE, STREAM_TIMEOUT)
from .radar_adapter import RadarAdapter

LOG = logging.getLogger("pi-fall.radar")

def validate_real_config():
    if not ADAPTER_READY:
        raise ValueError("Che do that chua duoc cau hinh: hoan thien RadarAdapter, roi dat ADAPTER_READY=True.")
    if not isinstance(SERIAL_BAUD, int) or SERIAL_BAUD <= 0:
        raise ValueError("Can dien SERIAL_BAUD theo firmware radar.")
    path = Path(MODEL_PATH).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not MODEL_PATH or not path.is_file():
        raise ValueError("MODEL_PATH phai tro den file model that.")
    if not 0 <= CLEAR_THRESHOLD < FALL_THRESHOLD <= 1:
        raise ValueError("Nguong phai thoa 0 <= CLEAR_THRESHOLD < FALL_THRESHOLD <= 1.")
    if min(CONFIRM_WINDOWS, CLEAR_WINDOWS) < 1:
        raise ValueError("So cua so xac nhan phai >= 1.")
    return path


class FallGate:
    """Xac nhan lien tiep va chi 1 su kien cho moi dot nga.
    Sau dismiss, diem cao lien tuc KHONG bat coi lai. Chi tai vu trang sau
    CLEAR_WINDOWS cua so lien tiep <= CLEAR_THRESHOLD. Mat du lieu xoa dem
    xac nhan nhung KHONG tu tai vu trang dot nga da canh bao.
    """
    def __init__(self):
        self.latched = False
        self.clear_counts()

    def clear_counts(self):
        self.high_count = self.low_count = 0

    def update(self, probability):
        if self.latched:
            self.low_count = self.low_count + 1 if probability <= CLEAR_THRESHOLD else 0
            if self.low_count >= CLEAR_WINDOWS:
                self.latched = False
                self.clear_counts()
            return False
        self.high_count = self.high_count + 1 if probability >= FALL_THRESHOLD else 0
        if self.high_count >= CONFIRM_WINDOWS:
            self.latched = True
            self.clear_counts()
            return True
        return False


class RadarWorker(threading.Thread):
    """Chi worker so huu serial/model; KHONG cham GPIO hoac MQTT.
    Main loop lay ket qua qua queue; epoch loai ket qua cu sau tat/bat.
    """
    def __init__(self, model_path):
        super().__init__(name="radar-uart-model", daemon=True)
        self.model_path = model_path
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.enabled = True
        self.epoch = 0
        self.results = queue.Queue(maxsize=16)
        self.connected = False
        self.last_score = 0.0
        self.sequence = 0

    def set_enabled(self, enabled):
        with self.lock:
            if enabled != self.enabled:
                self.enabled = enabled
                self.epoch += 1
                self.connected = False
                self.last_score = 0.0

    def state(self):
        with self.lock:
            return self.enabled, self.epoch

    def healthy(self, now):
        with self.lock:
            return self.enabled and self.connected and now - self.last_score <= RESULT_MAX_AGE

    def run(self):
        try:
            import serial  # pip install pyserial; chi can khi bat che do that
            adapter = RadarAdapter(self.model_path)
        except Exception:
            LOG.exception("Khong nap duoc radar/model. Mo phong KHONG duoc bat thay the.")
            return
        while not self.stop_event.is_set():
            enabled, epoch = self.state()
            if not enabled:
                self.stop_event.wait(0.05)
                continue
            try:
                adapter.reset()
                # 8N1/khong flow control chi la cau hinh khung. Sua theo firmware.
                with serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=0.1,
                                   write_timeout=1, exclusive=True) as port:
                    adapter.configure(port)
                    last_bytes = time.monotonic()
                    while not self.stop_event.is_set() and self.state() == (True, epoch):
                        data = port.read(min(max(port.in_waiting, 1), 4096))
                        if not data:
                            if time.monotonic() - last_bytes > STREAM_TIMEOUT:
                                raise TimeoutError("Radar khong gui du lieu UART.")
                            continue
                        received_at = time.monotonic()
                        last_bytes = received_at
                        for probability in adapter.feed(data):
                            probability = float(probability)
                            if not math.isfinite(probability) or not 0 <= probability <= 1:
                                raise ValueError("Model phai tra p_fall huu han trong [0, 1].")
                            # Timestamp truoc inference: ket qua xu ly qua cham se bi loai.
                            with self.lock:
                                if not self.enabled or self.epoch != epoch:
                                    break
                                self.connected = True
                                self.last_score = received_at
                                self.sequence += 1
                                item = (epoch, self.sequence, received_at, probability)
                            try:
                                self.results.put_nowait(item)
                            except queue.Full:
                                try:
                                    self.results.get_nowait()
                                except queue.Empty:
                                    pass
                                self.results.put_nowait(item)
            except Exception:
                LOG.exception("Radar/model loi; dong cong, thu lai sau 5 giay.")
            finally:
                with self.lock:
                    self.connected = False
            self.stop_event.wait(5)

    def close(self):
        self.stop_event.set()
        self.join(timeout=2)
        if self.is_alive():
            LOG.warning("Worker chua dung: kiem tra timeout/inference cua adapter.")


class FallDetector:
    """Điều phối radar thật; poll chạy trong main, I/O/model chạy trong worker."""
    def __init__(self, simulation_mode):
        self.worker = None if simulation_mode else RadarWorker(validate_real_config())
        self.gate = FallGate()
        self.previous_power = True
        self.last_sequence = None
        self.last_result_time = None

    def start(self):
        if self.worker is not None:
            self.worker.start()

    def poll(self, app, now):
        radar = self.worker
        if radar is None:
            return
        if self.previous_power != app.system_on:
            radar.set_enabled(app.system_on)
            self.gate = FallGate()
            self.last_sequence = self.last_result_time = None
            self.previous_power = app.system_on
        healthy = radar.healthy(now)
        app.set_radar_connected(healthy)
        if not healthy:
            self.gate.clear_counts()
        enabled, epoch = radar.state()
        for _ in range(16):
            try:
                result_epoch, seq, received_at, probability = radar.results.get_nowait()
            except queue.Empty:
                break
            if (not enabled or not healthy or result_epoch != epoch
                    or now - received_at > RESULT_MAX_AGE):
                self.gate.clear_counts()
                continue
            if ((self.last_sequence is not None and seq != self.last_sequence + 1)
                    or (self.last_result_time is not None
                        and received_at - self.last_result_time > RESULT_MAX_AGE)):
                self.gate.clear_counts()
            self.last_sequence, self.last_result_time = seq, received_at
            if self.gate.update(probability):
                LOG.info("Model xác nhận té ngã, p_fall=%.3f", probability)
                app.trigger_fall()

    def close(self):
        if self.worker is not None and self.worker.ident is not None:
            self.worker.close()
