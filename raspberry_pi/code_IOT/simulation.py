"""Bàn phím f/s/q/w/r + Enter; relay/MQTT/SIM vẫn là thật.
w: giả lập mất Wi-Fi cho nhánh SIM; r: quay lại theo dõi Wi-Fi thật.
Không tắt radio Wi-Fi. Chế độ internet đổi route IPv4 THẬT qua SIM và nối lại MQTT.
SSH cùng LAN thường giữ được; SSH qua Internet/VPN có thể ngắt khi đổi route.
Khi SIMULATION_MODE=False, f/w bị khóa; s/q/r vẫn hoạt động.
"""
import logging
import select
import sys

LOG = logging.getLogger("pi-fall.simulation")


class KeyboardSimulation:
    def __init__(self, enabled, simulation_mode):
        self.enabled = enabled
        self.simulation_mode = simulation_mode
        self.force_wifi_lost = False  # Mặc định luôn dùng trạng thái Wi-Fi thật.

    def effective_wifi_state(self, actual_state):
        """Chỉ thay đầu vào nhánh SIM; giữ nguyên True/False/None khi không giả lập."""
        if self.simulation_mode and self.force_wifi_lost:
            return False
        return actual_state

    def poll(self):
        if not self.enabled or not select.select([sys.stdin], [], [], 0)[0]:
            return None
        line = sys.stdin.readline()
        if not line:
            self.enabled = False
            return None
        key = line.strip().lower()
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
                self.force_wifi_lost = True
                LOG.warning("GIẢ LẬP MẤT WI-FI: nhánh SIM hoạt động THẬT. "
                            "SIM_MODE=internet: bật PPP/đổi route; call_sms: f sẽ gọi/SMS. "
                            "Nhập r để theo dõi Wi-Fi thật trở lại.")
                return "wifi_lost"
            LOG.info("Phím w bị khóa trong chế độ radar thật.")
        elif key == "r":
            self.force_wifi_lost = False
            LOG.info("Đã bỏ giả lập mất Wi-Fi; dùng lại trạng thái wlan0 thật. "
                     "Chế độ Internet: về Wi-Fi sau khi ổn định 5s; không hủy cuộc gọi đã xếp hàng.")
            return "wifi_auto"
        return None