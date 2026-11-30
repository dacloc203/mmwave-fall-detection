"""Bàn phím f/s/w/r/q + Enter (chuyển từ code_IOT/simulation.py).

Chạy trong MAIN process (process con của multiprocessing không có stdin); lệnh được
gửi sang core 2 qua queue và AlertManager xử lý như nút bấm/app:
  f  té ngã giả         (chỉ khi SIMULATION_MODE)      -> 'fall'
  s  tắt còi + ACK       (như nút vật lý)               -> 'silence'
  w  giả mất Wi-Fi       (chỉ khi SIMULATION_MODE)      -> 'wifi_lost'
  r  dùng lại Wi-Fi thật                                -> 'wifi_auto'
  q  thoát chương trình                                 -> 'quit' (main xử lý)
Relay/MQTT/SIM vẫn là THẬT. w không tắt radio Wi-Fi; SIM_MODE=internet đổi route IPv4
THẬT qua SIM và nối lại MQTT. SSH qua Internet/VPN có thể ngắt khi đổi route.
"""
from collections import deque
import io
import logging
import os
import select
import sys

LOG = logging.getLogger("pi-fall.keyboard")


class KeyboardSimulation:
    def __init__(self, enabled, simulation_mode):
        self.enabled = enabled
        self.simulation_mode = simulation_mode
        self.lines = deque()
        self.partial = ''

    def _read(self):
        """Đọc thẳng từ file descriptor: readline() của Python giữ các dòng sau trong bộ đệm
        riêng mà select() không thấy, làm phím gõ liền nhau (vd. s rồi q) bị kẹt."""
        if not select.select([sys.stdin], [], [], 0)[0]:
            return
        try:
            data = os.read(sys.stdin.fileno(), 4096).decode(errors='replace')
        except (AttributeError, ValueError, io.UnsupportedOperation):
            data = sys.stdin.readline()   # stdin giả trong test (StringIO)
        if not data:
            self.enabled = False  # stdin đã đóng (chạy nền): bỏ đọc phím.
            return
        *complete, self.partial = (self.partial + data).split('\n')
        self.lines.extend(complete)

    def poll(self):
        """Không chặn: trả action (mỗi lần một dòng) hoặc None."""
        if self.enabled and not self.lines:
            self._read()
        if not self.lines:
            return None
        key = self.lines.popleft().strip().lower()
        if key == "f":
            if self.simulation_mode:
                return "fall"
            LOG.info("Phím f bị khóa trong chế độ radar thật.")
        elif key == "s":
            return "silence"
        elif key == "q":
            return "quit"
        elif key == "w":
            if self.simulation_mode:
                LOG.warning("GIẢ LẬP MẤT WI-FI: nhánh SIM hoạt động THẬT. "
                            "SIM_MODE=internet: bật PPP/đổi route; call_sms: f sẽ gọi/SMS. "
                            "Nhập r để theo dõi Wi-Fi thật trở lại.")
                return "wifi_lost"
            LOG.info("Phím w bị khóa trong chế độ radar thật.")
        elif key == "r":
            LOG.info("Đã bỏ giả lập mất Wi-Fi; dùng lại trạng thái wlan0 thật. "
                     "Chế độ Internet: về Wi-Fi sau khi ổn định; không hủy cuộc gọi đã xếp hàng.")
            return "wifi_auto"
        return None


def forward(action, post):
    """Chuyển action bàn phím thành lệnh AlertManager; post(command, acknowledge=False)."""
    if action == "fall":
        post("fall")
    elif action == "silence":
        post("silence", acknowledge=True)
    elif action in ("wifi_lost", "wifi_auto"):
        post(action)
