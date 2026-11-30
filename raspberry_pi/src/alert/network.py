"""Core 2, thread network: MQTT + Wi-Fi + SIM (vòng lặp mạng của code_IOT/main.py).

Mỗi tick (~20 ms) trên thread 'network' của AlertManager:
  wifi = False nếu đang giả lập mất Wi-Fi (phím w), ngược lại trạng thái wlan0 thật
  SIM_MODE="internet": SimInternetWorker quyết định Wi-Fi/PPP; MqttUplink nối lại theo
                       route đã kiểm tra; lệnh app/control/network chuyển cho worker.
  SIM_MODE="call_sms": CallSmsNetworkMonitor + SimAlertWorker: mất Wi-Fi/WAN + té ngã
                       -> SMS rồi gọi SIM_PHONE.
  PWR_EN_SIM: chỉ YÊU CẦU (command_sink 'sim_power_on/off'); thread actuator ghi GPIO.
  MqttUplink.tick(): ACK bridge, giao bản tin ngã QoS1 + PUBACK, trạng thái, heartbeat.
Các worker con (wifi-monitor, sim-ppp/wifi-wan-monitor, sim-alert, Paho) có thread
riêng để lệnh hệ thống/UART không chặn thread này.
sim=False (phát lại bản ghi với --mqtt): chỉ MQTT, không Wi-Fi monitor, không SIM.
"""
import logging
import re

from .. import config
from .mqtt.client import MqttUplink

LOG = logging.getLogger('pi-fall.network')


def validate_sim_config(sim_mode=None):
    """Gọi TRƯỚC khi mở GPIO/thread: lỗi cấu hình SIM báo ngay khi khởi động."""
    sim_mode = sim_mode or config.SIM_MODE
    if sim_mode not in ('call_sms', 'internet'):
        raise ValueError("SIM_MODE phải là 'call_sms' hoặc 'internet'")
    if sim_mode == 'call_sms':
        phone = config.SIM_PHONE.strip()
        if phone and not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
            raise ValueError("SIM_PHONE phải dạng +84..., bỏ số 0 đầu; chỉ dấu + và chữ số.")
    if config.SIM_BAUD <= 0:
        raise ValueError("SIM_BAUD phải > 0")


class NetworkBackend:
    def __init__(self, *, broker=config.BROKER, port=config.PORT, device_id=config.DEVICE_ID,
                 mqtt=True, sim=True, heartbeat_sec=config.HEARTBEAT_SECONDS,
                 ack_timeout=config.MQTT_ACK_TIMEOUT, sim_mode=None):
        self.sim_mode = (sim_mode or config.SIM_MODE) if sim else None
        if self.sim_mode is not None:
            validate_sim_config(self.sim_mode)
        self.uplink = MqttUplink(broker=broker, port=port, device_id=device_id, enabled=mqtt,
                                 heartbeat_sec=heartbeat_sec, ack_timeout=ack_timeout)
        self.uplink.sim_status = self.sim_snapshot
        self.wifi = self.internet = self.sms_network = self.sim_worker = None
        if self.sim_mode is not None:
            from .wifi_monitor import WifiMonitor
            self.wifi = WifiMonitor()
        if self.sim_mode == 'internet':
            from .sim.internet import SimInternetWorker
            self.internet = SimInternetWorker(broker, port)
            self.uplink.set_network(None)  # Chờ kiểm chứng route rồi mới nối MQTT.
        elif self.sim_mode == 'call_sms':
            from .sim.sms_alert import create_sim_alert_worker
            from .sim.sms_network import CallSmsNetworkMonitor
            self.sms_network = CallSmsNetworkMonitor()
            self.sim_worker = create_sim_alert_worker()
        self.force_wifi_lost = False
        self.new_fall = False
        self.sim_power = False      # Đã yêu cầu actuator (actuator khởi tạo LOW).
        self.command_sink = None

    # ---- giao diện backend của AlertManager ----
    def start(self, command_sink):
        self.command_sink = command_sink
        for worker in (self.wifi, self.internet, self.sms_network, self.sim_worker):
            if worker is not None:
                worker.start()
        self.uplink.start(command_sink)

    def handle(self, event):
        kind = event['type']
        if kind == 'wifi_override':
            self.force_wifi_lost = bool(event['lost'])
            return
        if kind == 'fall':
            self.new_fall = True
        self.uplink.handle(event)

    def wifi_state(self):
        """True/False/None như WifiMonitor; phím w (mô phỏng) ép False cho nhánh SIM."""
        if self.force_wifi_lost:
            return False
        return None if self.wifi is None else self.wifi.snapshot()

    def tick(self, now):
        if self.sim_mode is not None:
            self._service_sim(now)
        self.uplink.tick(now)

    def _service_sim(self, now):
        wifi = self.wifi_state()
        if self.internet is not None:
            self.internet.update(wifi)
            request = self.uplink.take_network_request()
            if request is not None:
                self.internet.request_network(request)
            self.uplink.set_network(self.internet.snapshot())
            # Worker quyết định thời điểm (trước quay số / sau khi dừng PPP).
            power = self.internet.sim_power_requested()
        else:
            if self.uplink.take_network_request() is not None:
                LOG.warning("Đổi mạng từ app cần SIM_MODE='internet'; đang dùng gọi/SMS.")
                self.uplink.dirty.set()
            # Gọi/SMS: mất liên kết HOẶC WAN lỗi 3 vòng; không bật PPP.
            self.sms_network.update(wifi)
            self.sms_network.service(self.new_fall, self.sim_worker, now)
            power = self.sms_network.sim_power_needed(self.sim_worker, now)
        self.new_fall = False
        self._request_sim_power(power)

    def _request_sim_power(self, on):
        on = bool(on)
        if on != self.sim_power and self.command_sink is not None:
            self.sim_power = on
            self.command_sink('sim_power_on' if on else 'sim_power_off')

    def sim_snapshot(self):
        """Mục 'sim' trong heartbeat (JSON-safe)."""
        if self.sim_mode is None:
            return None
        route = self.uplink.network_target
        return dict(mode=self.sim_mode, power=self.sim_power,
                    route=None if route is None else route[0],
                    wifi=self.wifi_state(), forced_wifi_lost=self.force_wifi_lost,
                    busy=bool(self.sim_worker is not None and self.sim_worker.busy()))

    def close(self):
        """Dừng PPP/SIM TRƯỚC (có thể mất tới ~72 s khi đang dừng PPP), rồi MQTT."""
        try:
            for worker in (self.internet, self.sim_worker, self.sms_network, self.wifi):
                if worker is not None and getattr(worker, 'ident', 1) is not None:
                    worker.close()
        finally:
            self.uplink.close()
