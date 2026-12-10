"""Core 2, thread network: MQTT tới app/bridge (dùng bởi alert/network.py).

- Heartbeat system/heartbeat, theo dõi PUBACK QoS1 của radar/fall_alert, ACK bridge.
- Đổi đường mạng (từ code_IOT/mqtt_app.py): set_network(('wifi'|'sim', IPv4 nguồn))
  ngắt rồi nối lại MQTT, bind vào IP nguồn đã kiểm tra; None = đang đổi mạng, chưa gửi.
- app/control/network (wifi/sim/auto): chỉ đưa vào hộp thư, network.py chuyển cho SIM worker.
Callback MQTT chỉ xếp hàng; không ghi GPIO, không mở UART.
Khi chưa có PUBACK quá ack_timeout: gọi sim_worker.submit() NẾU có gắn sim_worker
(mặc định không gắn: SMS/gọi do alert/network.py quyết định theo SIM_MODE).
"""
from datetime import datetime, timezone
import logging
import math
import queue
import threading
import time
import uuid
import json

from ... import config
from .bridge_ack import ALERT_STATE_TOPIC, HARDWARE_ACK_TOPIC, BridgeAck
from .alert_delivery import FallDelivery
from .. import perf_hook

LOG = logging.getLogger('pi-fall.mqtt')
BROKER = config.BROKER
DEVICE_ID = config.DEVICE_ID


class ConsoleUplink:
    def start(self, command_sink):
        pass

    def handle(self, event):
        if event['type'] not in ('state', 'telemetry'):
            print(f"[uplink] {event['type']}", flush=True)

    def tick(self, now):
        pass

    def close(self):
        pass


class MqttUplink:
    def __init__(self, *, broker=BROKER, port=config.PORT, device_id=DEVICE_ID, enabled=True,
                 heartbeat_sec=config.HEARTBEAT_SECONDS, ack_timeout=config.MQTT_ACK_TIMEOUT,
                 clock=time.monotonic):
        if not math.isfinite(heartbeat_sec) or heartbeat_sec < 1:
            raise ValueError('Heartbeat interval must be finite and >= 1 second')
        self.clock, self.heartbeat_sec = clock, heartbeat_sec
        self.started_at, self.boot_id = clock(), uuid.uuid4().hex
        self.last_heartbeat, self.heartbeat_sequence = float('-inf'), 0
        self.last_result_monotonic = None
        self.model_ready = False
        self.system_on = True
        self.radar_connected = False
        self.alarm_on = False
        self.fall_sequence = 0  # moi su kien te nga tang mot lan
        self.delivery = FallDelivery(ack_timeout=ack_timeout, clock=clock)
        self.connected = threading.Event()
        self.ready = threading.Event()
        self.dirty = threading.Event()
        self.dirty.set()
        self.last_state_attempt = -1.0
        self._published = queue.Queue()
        self._generation, self._loop_started = 0, False
        self._fallback_warning = False
        self.device_id = device_id
        self.bridge = BridgeAck(device_id, self.delivery.cancel_before, clock)
        self.subscribe_mid = None
        self.broker, self.port, self.enabled = broker, port, enabled
        self.wifi = self.sim_worker = self.client = None
        self.sim_status = None  # callable -> dict cho heartbeat (network.py gắn vào).
        self._command_sink = None
        # Đường mạng đã kiểm tra: ('wifi'|'sim', IPv4 nguồn); '' = để hệ điều hành chọn.
        # None: đang đổi mạng/chưa kiểm chứng -> không publish, không nối MQTT.
        self.network_target = ('wifi', '')
        self.network_active = ('wifi', '')
        self.network_lock = threading.Lock()
        self.network_request = None  # Hộp thư: yêu cầu mới nhất thắng.
        if enabled:
            import paho.mqtt.client as mqtt
            self.mqtt = mqtt
            self._create_client()

    def _create_client(self):
        options = ({'callback_api_version': self.mqtt.CallbackAPIVersion.VERSION2}
                   if hasattr(self.mqtt, 'CallbackAPIVersion') else {})
        self.client = self.mqtt.Client(client_id=f"RPI4-{uuid.getnode():012X}",
            protocol=self.mqtt.MQTTv311, clean_session=True, **options)
        self.client.will_set('system/availability', 'offline', qos=1, retain=True)
        self.client.max_queued_messages_set(64)
        self.client.reconnect_delay_set(min_delay=2, max_delay=10)
        for name in ('on_connect', 'on_connect_fail', 'on_subscribe', 'on_disconnect', 'on_message', 'on_publish'):
            setattr(self.client, name, getattr(self, name))

    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        self.ready.clear()
        failed = reason_code.is_failure if hasattr(reason_code, 'is_failure') else reason_code != 0
        if failed:
            self.connected.clear()
            LOG.warning("MQTT tu choi ket noi: %s", reason_code)
            return
        self.connected.set()
        self.dirty.set()
        self.last_heartbeat = float('-inf')
        rc, self.subscribe_mid = client.subscribe([
            ("app/control/power", 1),
            ("app/control/alert", 1),
            ("app/control/network", 1),
            (ALERT_STATE_TOPIC, 1),
        ])
        if rc != self.mqtt.MQTT_ERR_SUCCESS:
            LOG.error("Khong gui duoc SUBSCRIBE: %s", rc)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties=None):
        if mid != self.subscribe_mid:
            return
        if len(reason_codes) != 4 or any(
                code.is_failure if hasattr(code, 'is_failure') else code >= 128
                for code in reason_codes):
            LOG.error("Broker tu choi subscribe. Kiem tra quyen truy cap topic.")
            return
        self.dirty.set()
        self.ready.set()
        LOG.info("MQTT da ket noi va dang ky du 4 topic; device_id=%s.", self.device_id)

    def on_connect_fail(self, client, userdata):
        self.connected.clear()
        LOG.warning("Chua ket noi duoc broker; se tu thu lai.")

    def on_disconnect(self, client, userdata, flags_or_reason, reason_code=None, properties=None):
        # Paho 1.x passes rc; callback API 2 passes flags, reason_code, properties.
        reason_code = flags_or_reason if reason_code is None else reason_code
        self.ready.clear()
        self.connected.clear()
        LOG.info("MQTT ngat ket noi: %s", reason_code)

    def on_publish(self, client, userdata, mid, reason_code=None, properties=None):
        if client is self.client:
            failed = reason_code is not None and getattr(reason_code, 'is_failure', False)
            if not failed:
                self._published.put((self._generation, mid))

    def on_message(self, client, userdata, message):
        if message.topic == ALERT_STATE_TOPIC:
            self.bridge.receive(message.payload)
            return
        if len(message.payload) > 32:
            return
        try:
            value = message.payload.decode("utf-8").strip().lower()
        except UnicodeDecodeError:
            return
        if message.topic == "app/control/power":
            if value in ("1", "on"):
                self.enqueue("on")
            elif value in ("0", "off"):
                self.enqueue("off")
        elif message.topic == "app/control/alert" and value == "dismiss":
            perf_hook.emit('app_dismiss_received', 'topic=app/control/alert')
            self.enqueue("silence")
        elif message.topic == "app/control/network":
            if getattr(message, 'retain', False):
                LOG.warning("Bỏ lệnh mạng retained cũ; app cần publish retain=False.")
                return
            if value in ("wifi", "sim", "auto"):
                with self.network_lock:
                    self.network_request = value
                LOG.info("App yêu cầu mạng %s; chờ chuyển và kiểm tra đường thực tế.", value)

    def take_network_request(self):
        """Thread network lấy yêu cầu; callback MQTT không chạy sudo hoặc chờ mạng."""
        with self.network_lock:
            value, self.network_request = self.network_request, None
            return value

    def set_network(self, target):
        """target: snapshot SimInternetWorker ('wifi'|'sim', IPv4) hoặc None. Áp dụng ở tick()."""
        if self.network_target != target:
            self.network_target = target
            self.ready.clear()
            self.dirty.set()

    def route_ready(self):
        return self.network_target is not None and self.network_target == self.network_active

    def _connect(self):
        target = self.network_active
        if not self.enabled or target is None:
            return
        LOG.info("Nối MQTT qua %s, bind IPv4 %s.", target[0], target[1] or '(tự chọn)')
        self.client.connect_async(self.broker, self.port, keepalive=15, bind_address=target[1])
        self.client.loop_start()
        self._loop_started = True

    def _apply_route(self):
        """Đổi đường: gửi offline (chờ tối đa 2 s), ngắt, rồi nối lại qua IP nguồn mới.
        Chặn thread network vài giây; thread actuator (relay/nút) không bị ảnh hưởng."""
        if self.network_target == self.network_active:
            return
        if self.enabled and self._loop_started:
            self._stop_mqtt()
            self._loop_started = False
        self.ready.clear()
        self.connected.clear()
        self.network_active = self.network_target
        self._connect()
        self.dirty.set()

    def set_radar_connected(self, connected):
        if self.radar_connected != connected:
            self.radar_connected = connected
            self.dirty.set()

    def trigger_fall(self, details=None):
        """Receive an already-confirmed fall from AlertManager."""
        if not self.system_on:
            return
        # Mot lan nga moi khong duoc thua huong yeu cau ACK chua co ID.
        self.bridge.new_fall()
        self.alarm_on = True
        self.fall_sequence += 1
        event, queued = self.delivery.add(details)
        if not queued:
            self._fallback(event, 'mqtt_queue_full')
        LOG.info("Phat hien/mo phong te nga: bat coi.")

    def silence(self, acknowledge=False):
        had_alarm = self.alarm_on
        self.alarm_on = False
        self.bridge.silence(acknowledge=acknowledge, had_alarm=had_alarm)

    @property
    def pending_fall(self):
        return bool(self.delivery.events)

    def publish(self, topic, value, retain):
        return self.client.publish(topic, value, qos=0, retain=retain).rc == self.mqtt.MQTT_ERR_SUCCESS

    def _publish_hardware_ack(self, ack):
        info = self.client.publish(HARDWARE_ACK_TOPIC, json.dumps(ack), qos=1, retain=False)
        if info.rc in (self.mqtt.MQTT_ERR_SUCCESS, self.mqtt.MQTT_ERR_NO_CONN):
            return info
        LOG.warning('Chua gui duoc ACK (rc=%s); se thu lai.', info.rc)
        return None

    def _publish_fall(self, event):
        # Preserve the legacy payload for the existing app/FCM bridge.
        # An accepted publish is NOT completed delivery: wait for broker PUBACK.
        info = self.client.publish('radar/fall_alert', '1', qos=1, retain=False)
        perf_hook.emit('mqtt_publish_fall', f"topic=radar/fall_alert event_id={event.event_id} "
                                            f"mid={info.mid} rc={info.rc}")
        if info.rc in (self.mqtt.MQTT_ERR_SUCCESS, self.mqtt.MQTT_ERR_NO_CONN):
            LOG.info('Fall %s queued as QoS1 mid=%s; waiting for PUBACK', event.event_id, info.mid)
            return info
        LOG.warning('Fall %s could not be queued (rc=%s)', event.event_id, info.rc)
        return None

    def _fallback(self, event, reason):
        if self.sim_worker is None or not self.sim_worker.is_alive():
            if not self._fallback_warning:
                LOG.warning('Bản tin té ngã %s chưa được broker xác nhận (%s); còi vẫn báo. '
                            'SMS/gọi do SIM_MODE quyết định (alert/network.py).', event.event_id, reason)
                self._fallback_warning = True
            return False
        accepted = self.sim_worker.submit(event_id=event.event_id, reason=reason, occurred_at=event.occurred_at)
        # A live worker declines only when a nearby job/cooldown already covers it.
        LOG.warning('SIM fallback %s for fall %s (%s)', 'queued' if accepted else 'coalesced', event.event_id, reason)
        return True

    def _heartbeat(self, now):
        self.heartbeat_sequence += 1
        age = None if self.last_result_monotonic is None else max(0., now - self.last_result_monotonic)
        return dict(version=1, device_id=self.device_id, boot_id=self.boot_id,
                    sequence=self.heartbeat_sequence, utc=datetime.now(timezone.utc).isoformat(),
                    uptime_sec=round(max(0., now - self.started_at), 3), system_on=self.system_on,
                    alarm_on=self.alarm_on, radar_connected=self.radar_connected,
                    model_ready=self.model_ready, last_result_age_sec=None if age is None else round(age, 3),
                    control_ready=self.ready.is_set(), pending_hardware_ack=self.bridge.pending_ack is not None,
                    delivery=self.delivery.snapshot(),
                    sim=(self.sim_status() if self.sim_status is not None
                         else None if self.sim_worker is None else self.sim_worker.snapshot()))

    def _reset_expired_transport(self):
        # Paho has no public cancel-publish API. Replacing the client discards its
        # queued expired/canceled legacy messages so they cannot reopen an alarm.
        self.ready.clear()
        self.connected.clear()
        if self._loop_started:
            self.client.disconnect()
            self.client.loop_stop()
        self._generation += 1
        self.delivery.reset_transport()
        self.bridge.reset_transport()
        if self.enabled and self.client is not None and hasattr(self, 'mqtt'):
            # Luôn thay client, kể cả khi đang đổi route (loop đã dừng): nếu không, lần
            # nối lại sau đó sẽ phát lại bản tin đã hết hạn còn trong queue của client cũ.
            was_started, self._loop_started = self._loop_started, False
            self._create_client()
            if was_started:
                self._connect()
        self.dirty.set()

    def service_mqtt(self, now):
        while True:
            try:
                generation, mid = self._published.get_nowait()
            except queue.Empty:
                break
            if generation == self._generation:
                self.delivery.acknowledge(mid)
        if self.enabled:
            self._apply_route()
        route = self.route_ready()
        self.bridge.service_ack(now, ready=route and self.ready.is_set(), publish=self._publish_hardware_ack)
        # Ethernet can still reach MQTT while Wi-Fi is disconnected. Prefer the
        # actual MQTT path; Wi-Fi is only an immediate-fallback hint when it is down.
        wifi_lost = (not self.connected.is_set() and self.wifi is not None
                     and self.wifi.snapshot() is False)
        connected = self.enabled and route and self.connected.is_set()
        self.delivery.service(now, connected=connected,
                              publish=self._publish_fall, fallback=self._fallback, wifi_lost=wifi_lost)
        if self.delivery.reset_required:
            self._reset_expired_transport()
        if not connected:
            return
        if self.dirty.is_set() and now - self.last_state_attempt >= .5:
            self.last_state_attempt = now
            self.dirty.clear()
            success = (
                self.publish('system/availability', 'online', True)
                and self.publish('system/power', '1' if self.system_on else '0', True)
                and self.publish('system/radar_status', 'connected' if self.system_on and self.radar_connected else 'disconnected', True)
                and self.publish('system/network', self.network_target[0], True)
            )
            if not success:
                self.dirty.set()
        if now - self.last_heartbeat >= self.heartbeat_sec:
            heartbeat = json.dumps(self._heartbeat(now), allow_nan=False)
            if self.publish('system/heartbeat', heartbeat, False) and self.publish('system/availability', 'online', True):
                self.last_heartbeat = now

    def _stop_mqtt(self):
        try:
            if self.client.is_connected():
                info = self.client.publish("system/availability", "offline", qos=1, retain=True)
                info.wait_for_publish(timeout=2)
        except (RuntimeError, ValueError, OSError):
            LOG.exception("Khong xac nhan duoc ban tin offline.")
        finally:
            self.client.disconnect()
            self.client.loop_stop()

    def enqueue(self, command):
        # MQTT callback must never write GPIO or mutate dispatcher state.
        if self._command_sink is not None:
            self._command_sink(command)

    def start(self, command_sink):
        self._command_sink = command_sink
        # Khởi tạo async: không chờ Internet. network_target=None -> chờ route đã kiểm tra.
        self.network_active = self.network_target
        self._connect()

    def handle(self, event):
        state = event['state']
        if self.system_on != state['system_on']:
            self.system_on = state['system_on']
            self.dirty.set()
        self.set_radar_connected(state['radar_connected'])
        self.last_result_monotonic = state.get('last_result_monotonic', self.last_result_monotonic)
        self.model_ready = state.get('model_ready', self.model_ready)
        if event['type'] == 'fall':
            self.trigger_fall({key: event[key] for key in ('time_sec', 'prob') if key in event})
        elif event['type'] == 'silence':
            self.silence(acknowledge=event.get('acknowledge', False))
        self.alarm_on = state['alarm_on']

    def tick(self, now):
        self.bridge.process_alert_states()
        self.service_mqtt(now)

    def close(self):
        if self.client is not None:
            self._stop_mqtt()
