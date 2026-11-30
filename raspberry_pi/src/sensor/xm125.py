"""
Nguồn frame từ radar XM125 (Acconeer A121) qua UART, thu liên tục (streaming) cho main.py.
Cấu hình KHỚP data_acquisition.connect_sensor() (cấu hình lúc thu dữ liệu train); sai khác một thông số là
ảnh trên Pi lệch phân phối so với lúc train. assert bên dưới kiểm tra khớp hằng số trong dsp.py.

Giao diện giống FileSource: iterable trả về frame complex64 (n_sweeps, n_bins) (cùng dtype với sources.load_iq_frames).
Thuộc tính `missed` = số frame đã mất cộng dồn (sensor_worker cộng vào số thứ tự để core 1 biết cột bị mất).
persistent=True (runtime src.main): radar chưa cắm hoặc mất kết nối thì thử mở lại mỗi
RADAR_RETRY_SECONDS, KHÔNG BAO GIỜ bỏ cuộc; trong lúc chờ yield None (~0.5 s/lần) để
sensor_worker vẫn kiểm tra được lệnh dừng. persistent=False (công cụ kiểm tra): lỗi mở
cổng báo ngay, mất kết nối thử RECONNECT_TRIES lần rồi dừng.
exptool tự có timeout đọc (đặt theo nhịp frame khi start session): rút radar -> get_next() báo lỗi, không treo.

  python xm125.py --port /dev/ttyUSB0 --seconds 5      # thử nhanh: in nhịp frame, số frame mất
  python xm125.py --mock --seconds 5                   # chạy với radar giả của exptool (không cần phần cứng)
"""
import sys
from pathlib import Path
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.sensor"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import time

import numpy as np

from .. import config
from .dsp import FRAME_RATE, N_FFT, SWEEP_RATE

DEFAULT_PORT = "COM7" if sys.platform == "win32" else config.RADAR_PORT
BAUDRATE = config.RADAR_BAUD
RECONNECT_TRIES = 5             # tự chọn: ~vài chục giây thử lại trước khi bỏ cuộc (lúc đó watchdog core 2 đã báo lỗi)
RECONNECT_WAIT_SEC = 3.0
RETRY_SEC = config.RADAR_RETRY_SECONDS
WAIT_TICK_SEC = 0.5             # nhịp yield None khi đang chờ nối lại

# Khớp data_acquisition.connect_sensor(); sửa ở src/config.py (RADAR_SENSOR/PROFILE/PRF)
SENSOR = dict(config.RADAR_SENSOR)
RADAR_PROFILE, RADAR_PRF = config.RADAR_PROFILE, config.RADAR_PRF

# Những thông số mà DSP (dsp.py) đã giả định
assert SENSOR["sweeps_per_frame"] == N_FFT and SENSOR["frame_rate"] == FRAME_RATE and SENSOR["sweep_rate"] == SWEEP_RATE


def make_sensor_config():
    from acconeer.exptool import a121
    sensor = a121.SensorConfig()
    for name, value in SENSOR.items():
        setattr(sensor, name, value)
    sensor.profile = getattr(a121.Profile, RADAR_PROFILE)
    sensor.prf = getattr(a121.PRF, RADAR_PRF)
    return sensor


class Xm125Source:
    """Iterable vô hạn các frame từ radar; tự nối lại khi mất kết nối. Dừng bằng close() hoặc đóng generator."""

    def __init__(self, port: str = DEFAULT_PORT, mock: bool = False, persistent: bool = False):
        self.port, self.mock, self.persistent = port, mock, persistent
        self.missed = 0                 # frame đã mất (cộng dồn), gồm cả khoảng thời gian đang nối lại
        self._client = None

    # --- kết nối ---
    def _open(self):
        from acconeer.exptool import a121
        if self.mock:
            client = a121.Client.open(mock=True)
        else:
            client = a121.Client.open(serial_port=self.port, override_baudrate=BAUDRATE)
        client.setup_session(make_sensor_config())
        client.start_session()
        self._client = client

    def close(self):
        client, self._client = self._client, None
        if client is None:
            return
        for step in (client.stop_session, client.close):
            try:
                step()
            except Exception:
                pass

    def _reconnect(self) -> bool:
        self.close()
        for attempt in range(1, RECONNECT_TRIES + 1):
            time.sleep(RECONNECT_WAIT_SEC)
            try:
                self._open()
                print(f"[xm125] đã nối lại radar (lần thử {attempt})", flush=True)
                return True
            except Exception as exc:
                print(f"[xm125] nối lại lần {attempt}/{RECONNECT_TRIES} thất bại: {exc!r}", flush=True)
        return False

    def _wait(self, seconds):
        """Chờ nhưng vẫn yield None đều đặn để bên gọi kiểm tra được lệnh dừng."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            time.sleep(min(WAIT_TICK_SEC, left))
            yield None

    def _connect_forever(self):
        """Mở radar; lỗi thì đóng cổng, chờ RETRY_SEC rồi thử lại, mãi mãi (yield None khi chờ)."""
        attempt = 0
        while True:
            try:
                self._open()
                if attempt:
                    print(f"[xm125] đã mở lại radar {self.port} sau {attempt} lần thử", flush=True)
                return
            except Exception as exc:
                self.close()
                attempt += 1
                if attempt == 1 or attempt % 12 == 0:   # log lần đầu rồi ~mỗi phút, tránh tràn log
                    print(f"[xm125] chưa mở được radar {self.port} ({exc!r}); thử lại mỗi {RETRY_SEC:g}s "
                          f"(lần {attempt}). Relay/nút/MQTT vẫn chạy.", flush=True)
            yield from self._wait(RETRY_SEC)

    # --- streaming ---
    def __iter__(self):
        period = 1.0 / FRAME_RATE
        if self.persistent:
            yield from self._connect_forever()
        else:
            self._open()
        prev_tick = last_wall = None
        warned_saturated = False
        try:
            while True:
                try:
                    result = self._client.get_next()
                except Exception as exc:
                    print(f"[xm125] lỗi đọc frame: {exc!r}", flush=True)
                    start = last_wall if last_wall is not None else time.monotonic()
                    if self.persistent:
                        self.close()
                        yield from self._connect_forever()
                    elif not self._reconnect():
                        return
                    self.missed += max(1, round((time.monotonic() - start) / period) - 1)  # tick của phiên mới bắt đầu lại
                    prev_tick = None
                    continue
                now = time.monotonic()
                tick_time = result.tick_time
                if prev_tick is not None:
                    lost = round((tick_time - prev_tick) / period) - 1   # tick do server radar đóng dấu, không bị lệch bởi trễ UART
                    if lost > 0:
                        self.missed += lost
                        print(f"[xm125] mất {lost} frame (tổng {self.missed})", flush=True)
                prev_tick, last_wall = tick_time, now
                if result.data_saturated and not warned_saturated:
                    warned_saturated = True
                    print("[xm125] CẢNH BÁO: dữ liệu radar bão hòa (data_saturated)", flush=True)
                yield result.frame.astype(np.complex64)
        finally:
            self.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=DEFAULT_PORT)
    parser.add_argument("--mock", action="store_true", help="radar giả của exptool")
    parser.add_argument("--seconds", type=float, default=5.0)
    args = parser.parse_args()
    source = Xm125Source(args.port, args.mock)
    start, n = time.monotonic(), 0
    for frame in source:
        n += 1
        if n == 1:
            print(f"frame đầu: shape={frame.shape} dtype={frame.dtype}", flush=True)
        if time.monotonic() - start >= args.seconds:
            break
    source.close()
    elapsed = time.monotonic() - start
    print(f"{n} frame trong {elapsed:.1f}s = {n / elapsed:.2f} Hz (kỳ vọng {FRAME_RATE:.0f} Hz), mất {source.missed}")


if __name__ == "__main__":
    main()
