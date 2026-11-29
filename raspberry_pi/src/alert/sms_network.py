"""Theo dõi Wi-Fi/WAN cho gọi/SMS; không khởi tạo PPP, không chiếm UART/GPIO.
Tái sử dụng WifiInternetMonitor: 5s/vòng, 3 vòng lỗi; cần src/tools/setup_wifi_probe.py.
UNKNOWN không coi là mất mạng. Giữ sự kiện ngã trong RAM khi chờ kết luận,
không quá SIM_EVENT_TTL; có Internet trở lại thì bỏ sự kiện đang chờ.
"""
import logging
from .. import config
from .sim_internet import WifiInternetMonitor, WAN_FAIL_LIMIT
from .sim_alert import alert_via_sim_when_wifi_lost

LOG = logging.getLogger('pi-fall.sms-network')


class CallSmsNetworkMonitor:
    def __init__(self):
        self.monitor = WifiInternetMonitor()
        self.wifi = None
        self.pending_at = None
        self.last_status = 'initial'
        self.power_hold_until = float('-inf')
        self.power_on = False
        self.power_off_at = None  # Gán ở lần gọi đầu: actuator vừa khởi tạo GPIO23 = LOW.
        self.off_wait_logged = False

    def sim_power_needed(self, worker, now):
        """PWR_EN_SIM HIGH khi mất Wi-Fi/WAN hoặc SMS/cuộc gọi đang xử lý.
        Giữ thêm SIM_POWER_HOLD_SECONDS để Wi-Fi chập chờn không bật/tắt modem liên tục.
        Sau khi tắt, chờ đủ SIM_POWER_OFF_MIN_SECONDS (tụ VCC_SIM xả về 0V) mới bật lại,
        nếu không bo SIM không tự khởi động. SimAlertWorker tự chờ modem tới 75s.
        """
        if self.power_off_at is None:
            self.power_off_at = now
        if (self.network_status(now) is False
                or (worker is not None and worker.busy())):
            self.power_hold_until = now + config.SIM_POWER_HOLD_SECONDS
        wanted = now < self.power_hold_until
        if wanted and not self.power_on:
            wait = self.power_off_at + config.SIM_POWER_OFF_MIN_SECONDS - now
            if wait > 0:
                if not self.off_wait_logged:
                    LOG.info('Chờ %.0fs cho tụ VCC_SIM xả hết rồi mới bật nguồn modem.', wait)
                    self.off_wait_logged = True
                return False
        if self.power_on and not wanted:
            self.power_off_at = now
            self.off_wait_logged = False
        self.power_on = wanted
        return wanted

    def start(self):
        self.monitor.start()

    def close(self):
        self.monitor.close()

    def update(self, wifi):
        self.wifi = wifi
        self.monitor.update(wifi)

    def network_status(self, now):
        if self.wifi is False:
            return False  # Mất liên kết hoặc w: không đợi kiểm tra WAN.
        if self.wifi is not True:
            return None
        health = self.monitor.snapshot(now)
        if health is None:
            return None
        if health['failures'] >= WAN_FAIL_LIMIT:
            return False
        if health['outcome'] is True:
            return True
        return None  # 1-2 lần lỗi / lỗi helper: chưa đủ kết luận mất Internet.

    def service(self, new_fall, worker, now):
        status = self.network_status(now)
        if status is not self.last_status:
            LOG.info('Mạng cho gọi/SMS: %s.',
                     {True: 'Wi-Fi có Internet', False: 'mất Wi-Fi hoặc WAN lỗi 3 lần',
                      None: 'chưa đủ kết quả kiểm tra'}[status])
            self.last_status = status
        if new_fall:
            self.pending_at = now
            if status is None:
                LOG.warning('Có té ngã; chờ kết luận mạng tối đa %ss để xét gọi/SMS.',
                            config.SIM_EVENT_TTL)
        if self.pending_at is None:
            return False
        if now - self.pending_at >= config.SIM_EVENT_TTL:
            self.pending_at = None
            LOG.warning('Hết hạn sự kiện té ngã chờ kết luận mạng; chưa gửi SIM.')
            return False
        if status is True:
            self.pending_at = None
            return False
        if status is False:
            self.pending_at = None
            # Worker cũ giữ SMS trước, gọi sau, cooldown và quyền UART như cũ.
            return alert_via_sim_when_wifi_lost(False, True, worker)
        return False