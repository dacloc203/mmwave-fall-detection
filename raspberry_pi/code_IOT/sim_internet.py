"""Internet A7680C qua PPP trên UART; PWR_EN_SIM (BCM23) HIGH khi cần SIM.
Worker chỉ YÊU CẦU nguồn; main đọc sim_power_requested() và ghi GPIO.
Thứ tự: bật nguồn -> chờ SIM_POWER_ON_DELAY -> start PPP; stop PPP -> tắt nguồn.

Cài setup_sim_ppp.py một lần trước khi chạy. Chỉ bật SIM_MODE='internet'.
PPP và SimAlertWorker KHÔNG được cùng mở /dev/serial0.
Worker này chạy lệnh hệ thống/kiểm tra mạng; main chỉ đọc snapshot, không chờ.
w giả mất Wi-Fi nhưng kích PPP/đổi default route THẬT. r theo dõi lại Wi-Fi.
Chỉ IPv4; không thay các route LAN hoặc tắt radio Wi-Fi.
BẢN WAN: mỗi 5s kiểm tra TLS qua wlan0; cả hai đích lỗi 3 vòng liên tiếp -> SIM.
Wi-Fi phục hồi thành công qua nhiều lần kiểm tra trong ít nhất 30s -> Wi-Fi.
Cần setup_wifi_probe.py và main.py/mqtt_app.py cùng bản hỗ trợ lệnh mạng app.
App sim: giữ SIM. App wifi: chuyển ngay nếu WAN Wi-Fi tốt, sau đó tự dự phòng.
App auto: bỏ giữ SIM, phục hồi Wi-Fi theo thời gian ổn định 30s.
Lựa chọn chỉ giữ trong RAM; khởi động chương trình lại sẽ về auto.
"""
import ipaddress
import json
import logging
import socket
import subprocess
import threading
import time
from . import config

LOG = logging.getLogger('pi-fall.sim-internet')
SERVICE = 'pi-sim-ppp.service'
PPP_INTERFACE = 'ppp-sim'
RETRY_SECONDS = 10.0
PROBE_SECONDS = 3.0
# Số lần kiểm tra đường tới broker lỗi LIÊN TIẾP trước khi bỏ đường đang dùng.
# 1 lần lỗi thoáng qua (4G chập chờn) không được làm MQTT ngắt rồi nối lại.
PROBE_FAIL_LIMIT = 3
SNAPSHOT_MAX_AGE = 10.0


def run_command(args, timeout=4):
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout,
                          check=True)


def probe_route(broker, port, expected_interface):
    """Đòi route IPv4 đúng interface, có IP nguồn và TCP đến broker thành công.
    TCP probe chưa phải MQTT login; MqttApp xác nhận SUBACK sau đó.
    Broker dùng địa chỉ IPv4 để không lệ thuộc DNS khi đang chuyển mạng.
    """
    route = json.loads(run_command(['ip', '-j', '-4', 'route', 'get', broker]).stdout)[0]
    if route.get('dev') != expected_interface:
        return None
    source = route.get('prefsrc') or route.get('src')
    if not source:
        return None
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.settimeout(3)
        connection.bind((source, 0))
        connection.connect((broker, port))
    return source


# Kiểm tra này độc lập với broker; broker hỏng không tự kích SIM.
WAN_CHECK_SECONDS = 5.0
WAN_FAIL_LIMIT = 3
WIFI_RECOVERY_SECONDS = 30.0
WAN_MAX_AGE = 12.0
WIFI_PROBE_COMMAND = ['/usr/bin/sudo', '-n', '/usr/bin/python3', '-I',
                      '/usr/local/libexec/pi-wifi-probe.py']


class WifiInternetMonitor(threading.Thread):
    """Mỗi vòng mới tăng bộ đếm đúng một lần; main chạy 5ms không tăng đếm.
    Thread riêng để quay số PPP/kiểm tra broker không làm chậm lịch kiểm tra WAN.
    Lỗi helper/quyền/cấu hình => UNKNOWN, không giả thành mất Internet.
    """
    def __init__(self):
        super().__init__(name='wifi-wan-monitor', daemon=True)
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.wifi = None
        self.epoch = 0
        self.failures = 0
        self.good_since = None
        self.latest = None
        self.last_diagnostic = float('-inf')

    def update(self, wifi):
        with self.lock:
            if wifi is not self.wifi:
                self.wifi = wifi
                self.epoch += 1
                self.failures = 0
                self.good_since = None
                self.latest = None

    def snapshot(self, now=None):
        if now is None:
            now = time.monotonic()
        with self.lock:
            if self.latest is None or now - self.latest['checked_at'] > WAN_MAX_AGE:
                return None
            return dict(self.latest)

    def _probe(self):
        completed = run_command(WIFI_PROBE_COMMAND, timeout=4.5)
        payload = json.loads(completed.stdout)
        if (not isinstance(payload, dict) or payload.get('version') != 1
                or payload.get('interface') != config.WIFI_INTERFACE
                or payload.get('status') not in ('online', 'offline', 'unknown')):
            raise ValueError('Helper WAN sai phiên bản/interface/kết quả; chạy lại setup_wifi_probe.py.')
        if payload['status'] == 'unknown':
            raise ValueError('Helper WAN UNKNOWN: ' + json.dumps(payload.get('results'), ensure_ascii=False))
        return payload['status'] == 'online'

    def _record(self, outcome, now, epoch):
        with self.lock:
            if epoch != self.epoch or self.wifi is not True:
                return  # Bỏ kết quả bắt đầu trước khi w/r hoặc Wi-Fi đổi trạng thái.
            # Một khoảng gián đoạn giám sát không tính là chuỗi liên tiếp.
            if self.latest is not None and now - self.latest['checked_at'] > WAN_MAX_AGE:
                self.failures = 0
                self.good_since = None
            if outcome is True:
                self.failures = 0
                if self.good_since is None:
                    self.good_since = now
            elif outcome is False:
                self.failures = min(WAN_FAIL_LIMIT, self.failures + 1)
                self.good_since = None
            else:
                self.failures = 0
                self.good_since = None
            self.latest = {'outcome': outcome, 'failures': self.failures,
                           'good_since': self.good_since, 'checked_at': now}
            count = self.failures
        if outcome is False:
            LOG.warning('Internet qua %s thất bại %s/%s lần liên tiếp.',
                        config.WIFI_INTERFACE, count, WAN_FAIL_LIMIT)

    def poll_once(self):
        with self.lock:
            wifi, epoch = self.wifi, self.epoch
        if wifi is not True:
            return  # Mất liên kết/UNKNOWN do main xử lý; không tạo probe sai đường.
        try:
            outcome = self._probe()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            outcome = None
            now = time.monotonic()
            if now - self.last_diagnostic >= 30:
                detail = (getattr(exc, 'stderr', None) or str(exc)).strip()
                LOG.error('Chưa kiểm tra được WAN: %s. Kiểm tra setup_wifi_probe.py/quyền sudo.', detail)
                self.last_diagnostic = now
        self._record(outcome, time.monotonic(), epoch)

    @staticmethod
    def next_check(started, finished):
        # Nhịp start-to-start 5s; nếu quá hạn thì bỏ nhịp, không đếm bù dồn dập.
        due = started + WAN_CHECK_SECONDS
        return due if finished < due else finished + WAN_CHECK_SECONDS

    def run(self):
        due = time.monotonic()
        while not self.stop_event.is_set():
            if self.stop_event.wait(max(0.0, due - time.monotonic())):
                break
            started = time.monotonic()
            self.poll_once()
            due = self.next_check(started, time.monotonic())

    def close(self):
        self.stop_event.set()
        if self.ident is not None:
            self.join(timeout=6)


class SimInternetWorker(threading.Thread):
    def __init__(self, broker, port):
        super().__init__(name='sim-ppp', daemon=True)
        # Phiên bản này kiểm chứng chính xác đường IPv4, không phân giải hostname.
        ipaddress.IPv4Address(broker)
        self.broker, self.port = broker, port
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.wifi_state = None
        self.network_mode = 'auto'  # Chỉ worker sửa; 'sim' giữ SIM tới lệnh mới.
        self.pending_network_request = None
        self.result = None
        self.result_at = 0.0
        self.desired_sim = False
        self.recovery_not_before = 0.0
        self.wan = WifiInternetMonitor()
        self.applied_sim = None
        self.last_control_attempt = float('-inf')
        self.last_probe = float('-inf')
        self.last_error = None
        self.probe_failures = 0
        self.power_requested = False  # Main đọc để ghi PWR_EN_SIM.
        self.power_on_at = None

    def sim_power_requested(self):
        with self.lock:
            return self.power_requested

    def _request_power(self, on, now):
        with self.lock:
            if self.power_requested == on:
                return
            self.power_requested = on
        if on:
            self.power_on_at = now
            LOG.info('Cần SIM: yêu cầu PWR_EN_SIM HIGH; chờ modem khởi động %.0fs rồi mới quay số PPP.',
                     config.SIM_POWER_ON_DELAY)
        else:
            self.power_on_at = None
            LOG.info('PPP đã dừng: yêu cầu PWR_EN_SIM LOW.')

    def update(self, wifi_connected):
        """True/False/None; None không coi là đã phục hồi Wi-Fi."""
        self.wan.update(wifi_connected)
        with self.lock:
            self.wifi_state = wifi_connected
            # Ngừng xác nhận route cũ ngay khi main nhận mất Wi-Fi.
            if wifi_connected is False and self.result and self.result[0] != 'sim':
                self.result = None

    def snapshot(self):
        with self.lock:
            if self.pending_network_request is not None:
                return None
            if time.monotonic() - self.result_at > SNAPSHOT_MAX_AGE:
                return None
            return self.result  # ('sim' hoặc 'wifi', IP nguồn) / None

    def request_network(self, value):
        if value not in ('wifi', 'sim', 'auto'):
            raise ValueError('Mạng phải là wifi, sim hoặc auto')
        with self.lock:
            self.pending_network_request = value
            self.result = None

    def _apply_network_request(self, value, wifi_state, health, now):
        if value == 'sim':
            self.network_mode = 'sim'
            self.desired_sim = True
            LOG.info('App chọn SIM: bật/giữ PPP, không tự quay về Wi-Fi.')
        elif value == 'wifi':
            if wifi_state is True and health is not None and health['outcome'] is True:
                self.network_mode = 'auto'
                self.desired_sim = False
                LOG.info('App chọn Wi-Fi: WAN tốt, dừng PPP và chuyển về Wi-Fi.')
            else:
                LOG.warning('Chưa thể chọn Wi-Fi: chưa có kiểm tra WAN thành công; '
                            'giữ chế độ hiện tại. Khôi phục Wi-Fi rồi gửi lại lệnh.')
        elif value == 'auto':
            self.network_mode = 'auto'
            self.recovery_not_before = now
            LOG.info('App chọn AUTO: Wi-Fi/PPP tự chuyển, chờ Wi-Fi ổn định 30s.')
        if value is not None:
            self.last_probe = float('-inf')

    def _set_result(self, value, now):
        with self.lock:
            if self.pending_network_request is not None:
                value = None  # Không công bố kết quả cũ trong lúc có yêu cầu mới.
            previous = self.result
            self.result, self.result_at = value, now
        if value != previous:
            if value:
                LOG.info('Đường tới broker đã kiểm tra: %s, IP nguồn %s.', *value)
            else:
                LOG.info('Đang chờ đường mạng tới broker; relay/nút vẫn hoạt động.')

    def _control(self, on):
        action = 'start' if on else 'stop'
        # Quyền sudo chỉ dành đúng 2 lệnh này, do setup_sim_ppp.py tạo.
        run_command(['/usr/bin/sudo', '-n', '/usr/bin/systemctl', action, SERVICE],
                    timeout=30)
        LOG.info('Đã yêu cầu PPP %s.', action)

    def step(self, now):
        with self.lock:
            wifi_state = self.wifi_state
            request, self.pending_network_request = self.pending_network_request, None
        health = self.wan.snapshot(now)
        self._apply_network_request(request, wifi_state, health, now)
        if self.network_mode == 'sim':
            self.desired_sim = True
            self.recovery_not_before = now
        elif wifi_state is False:
            # Mất liên kết thật hoặc w: giữ hành vi cũ, không đợi 3 vòng WAN.
            self.recovery_not_before = now
            self.desired_sim = True
        elif wifi_state is True and health is not None:
            if health['failures'] >= WAN_FAIL_LIMIT:
                if not self.desired_sim:
                    LOG.warning('Wi-Fi còn kết nối nhưng WAN lỗi 3 vòng: chuyển sang SIM.')
                self.desired_sim = True
                self.recovery_not_before = now
            elif (self.desired_sim and health['outcome'] is True
                  and health['good_since'] is not None
                  and health['checked_at'] - max(health['good_since'],
                                                 self.recovery_not_before) >= WIFI_RECOVERY_SECONDS):
                LOG.info('Internet qua Wi-Fi phục hồi ổn định ít nhất 30s: quay về Wi-Fi.')
                self.desired_sim = False
        else:
            # UNKNOWN/stale không chứng minh mạng đã phục hồi.
            self.recovery_not_before = now

        if self.desired_sim:
            self._request_power(True, now)  # Nguồn modem TRƯỚC khi quay số.

        if self.applied_sim != self.desired_sim:
            self._set_result(None, now)
            if self.desired_sim and now - self.power_on_at < config.SIM_POWER_ON_DELAY:
                return  # Modem đang khởi động; không quay số PPP sớm.
            if now - self.last_control_attempt < RETRY_SECONDS:
                return
            self.last_control_attempt = now
            self._control(self.desired_sim)
            self.applied_sim = self.desired_sim
            self.last_control_attempt = float('-inf')  # Chỉ backoff khi lệnh bị lỗi.
            self.last_probe = float('-inf')
            self.probe_failures = 0

        if self.applied_sim is False:
            self._request_power(False, now)  # Chỉ tắt nguồn SAU khi PPP đã dừng.

        if now - self.last_probe < PROBE_SECONDS:
            return
        self.last_probe = now
        if self.desired_sim:
            kind, interface = 'sim', PPP_INTERFACE
        elif wifi_state is True:
            kind, interface = 'wifi', config.WIFI_INTERFACE
        else:
            self._set_result(None, now)
            return
        self._probe_path(kind, interface)

    def _probe_path(self, kind, interface):
        """Kiểm tra đường tới broker; chịu được lỗi thoáng qua.
        Thành công: công bố (kind, IP nguồn). Lỗi < PROBE_FAIL_LIMIT lần liên tiếp
        trên CÙNG đường đang dùng: giữ kết quả cũ để MQTT không bị ngắt vô ích.
        """
        try:
            source = probe_route(self.broker, self.port, interface)
            detail = 'route không đi qua ' + interface if not source else None
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
            source = None
            detail = (getattr(exc, 'stderr', None) or str(exc)).strip()
        now = time.monotonic()
        if source:
            if self.probe_failures:
                LOG.info('Đường %s tới broker đã ổn định lại.', kind)
            self.probe_failures = 0
            self._set_result((kind, source), now)
            return
        self.probe_failures += 1
        with self.lock:
            current = self.result
        keep = (current is not None and current[0] == kind
                and self.probe_failures < PROBE_FAIL_LIMIT)
        if self.probe_failures <= PROBE_FAIL_LIMIT:
            LOG.warning('Kiểm tra đường %s tới broker lỗi %s/%s: %s',
                        kind, self.probe_failures, PROBE_FAIL_LIMIT, detail)
        self._set_result(current if keep else None, now)

    def run(self):
        self.wan.start()
        try:
            while not self.stop_event.is_set():
                try:
                    self.step(time.monotonic())
                    self.last_error = None
                except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
                    self._set_result(None, time.monotonic())
                    detail = (getattr(exc, 'stderr', None) or str(exc)).strip()
                    if detail != self.last_error:
                        LOG.warning('PPP/kiểm tra mạng: %s', detail)
                        self.last_error = detail
                self.stop_event.wait(0.5)
        finally:
            self.wan.close()
            try:
                self._control(False)
                self._request_power(False, time.monotonic())
            except (OSError, subprocess.SubprocessError):
                LOG.exception('Chưa dừng được PPP; dùng: sudo systemctl stop %s', SERVICE)
            # main vẫn hạ PWR_EN_SIM khi thoát HardwareIO, kể cả khi stop PPP lỗi.
            self._set_result(None, time.monotonic())

    def close(self):
        self.stop_event.set()
        self.join(timeout=72)
        if self.is_alive():
            LOG.error('PPP chưa kết thúc; kiểm tra journalctl của %s.', SERVICE)
