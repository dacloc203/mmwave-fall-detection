"""MQTT liên kết app/bridge: topic cũ, trạng thái retained và ACK phần cứng.
Callback mạng chỉ xếp hàng; main xử lý các lệnh và ACK.
Không điều khiển GPIO hoặc UART. Giữ QoS0 cho raw fall, QoS1 cho ACK.
ACK chờ trong RAM, retry đến khi bridge trả trạng thái mới; không lưu qua reboot.
"""
import json
import logging
import queue
import threading
import time
import uuid
import paho.mqtt.client as mqtt
from .config import (DEVICE_ID, ALERT_STATE_TOPIC, HARDWARE_ACK_TOPIC,
                     ACK_RETRY_SECONDS, ACK_STATE_WAIT_SECONDS)

LOG = logging.getLogger("pi-fall.mqtt")


class MqttApp:
    def __init__(self, device_id=DEVICE_ID):
        self.commands = queue.Queue(maxsize=8)
        self.falls = queue.Queue(maxsize=16)
        self.ready = threading.Event()
        self.dirty = threading.Event()
        self.dirty.set()
        self.last_state_attempt = -1.0
        self.pending_fall = False
        self.device_id = device_id
        # MQTT callback chi dua state vao queue; main loop so huu state/ACK/GPIO.
        self.alert_states = queue.Queue(maxsize=16)
        self.alert_state = None
        self.pending_ack = None
        self.ack_info = None
        self.last_ack_attempt = float("-inf")
        self.ack_wait_until = None
        self.subscribe_mid = None
        # Main cập nhật route đã kiểm tra; worker riêng mở/đóng socket MQTT.
        # None: đang đổi mạng/chưa kiểm chứng. ('wifi'/'sim', IPv4 nguồn).
        self.network_target = ('wifi', '')
        self.network_active = ('wifi', '')
        self.network_lock = threading.Lock()
        self.network_request = None  # Hộp thư: yêu cầu mới nhất thắng.
        self.network_changed = threading.Event()
        self.transport_stop = threading.Event()
        self.transport_thread = None
        self.broker = None
        self.port = None
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"RPI4-{uuid.getnode():012X}",
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )
        self.client.connect_timeout = 5.0
        self.client.will_set("system/availability", "offline", qos=1, retain=True)
        self.client.max_queued_messages_set(32)
        self.client.reconnect_delay_set(min_delay=5, max_delay=5)
        self.client.on_connect = self.on_connect
        self.client.on_connect_fail = self.on_connect_fail
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def enqueue(self, command):
        try:
            self.commands.put_nowait(command)
        except queue.Full:
            LOG.warning("Hang doi lenh day; hay gui lai lenh.")

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()
        if reason_code.is_failure:
            LOG.warning("MQTT tu choi ket noi: %s", reason_code)
            return
        rc, self.subscribe_mid = client.subscribe([
            ("app/control/power", 1),
            ("app/control/alert", 1),
            ("app/control/network", 1),
            (ALERT_STATE_TOPIC, 1),
        ])
        if rc != mqtt.MQTT_ERR_SUCCESS:
            LOG.error("Khong gui duoc SUBSCRIBE: %s", rc)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if mid != self.subscribe_mid:
            return
        if len(reason_codes) != 4 or any(code.is_failure for code in reason_codes):
            LOG.error("Broker tu choi subscribe. Kiem tra quyen truy cap topic.")
            return
        self.dirty.set()
        self.ready.set()
        LOG.info("MQTT da ket noi va dang ky du 4 topic; device_id=%s.", self.device_id)

    def on_connect_fail(self, client, userdata):
        LOG.warning("Chua ket noi duoc broker; se thu lai sau 5 giay.")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()
        LOG.info("MQTT ngat ket noi: %s", reason_code)

    def on_message(self, client, userdata, message):
        # JSON state dai hon 32 byte: xu ly TRUOC gioi han lenh ESP32 cu.
        # Cho phep retained state de dong bo sau khi Pi ket noi lai.
        if message.topic == ALERT_STATE_TOPIC:
            if len(message.payload) > 4096:
                return
            try:
                state = json.loads(message.payload.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return
            if (not isinstance(state, dict)
                    or type(state.get("version")) is not int or state["version"] != 1
                    or state.get("device_id") != self.device_id
                    or type(state.get("revision")) is not int or state["revision"] < 0
                    or type(state.get("active")) is not bool
                    or (state["active"] and (not isinstance(state.get("alert_id"), str)
                                            or not state["alert_id"]))
                    or (state.get("alert_id") is not None
                        and not isinstance(state["alert_id"], str))):
                LOG.warning("Bo qua alert_state sai dinh dang/device_id.")
                return
            # State inactive co the khong co alert_id: chuan hoa thanh None de
            # main loop luon doc duoc state["alert_id"] (tranh KeyError lam dung chuong trinh).
            state = {key: state.get(key) for key in
                     ("version", "device_id", "revision", "active", "alert_id")}
            try:
                self.alert_states.put_nowait(state)
            except queue.Full:
                try:
                    self.alert_states.get_nowait()
                except queue.Empty:
                    pass
                self.alert_states.put_nowait(state)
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
        """Main lấy yêu cầu; callback MQTT không chạy sudo hoặc chờ mạng."""
        with self.network_lock:
            value, self.network_request = self.network_request, None
            return value

    def queue_fall(self):
        # Sự kiện mới không thừa hưởng ACK chưa có ID của lần trước.
        self.ack_wait_until = None
        try:
            self.falls.put_nowait(1)
        except queue.Full:
            LOG.warning("Hàng đợi té ngã đầy; còi vẫn đang báo.")

    def request_hardware_ack(self, had_alarm):
        self.process_alert_states()
        if self.alert_state is not None and self.alert_state["active"]:
            # Bridge gom cac raw fall khi active thanh cung mot canh bao.
            # Bo cac raw fall chua gui TRUOC lan nhan nay, de chung khong
            # toi sau ACK va vo tinh mo lai canh bao vua duoc xac nhan.
            # Su kien nga MOI sau lan nhan van duoc gui binh thuong.
            self.pending_fall = False
            for _ in range(16):
                try:
                    self.falls.get_nowait()
                except queue.Empty:
                    break
            self.queue_hardware_ack(self.alert_state)
        elif had_alarm:
            # Raw fall='1' chua co ID; chi bridge co quyen cap ID.
            # Cho ngan cho ca nhan nut ngay sau f, khong cho vo han de
            # tranh mot lan nhan cu vo tinh xac nhan lan nga tuong lai.
            self.ack_wait_until = time.monotonic() + ACK_STATE_WAIT_SECONDS
            LOG.warning("Chua co ID canh bao; cho bridge toi da %.0fs de gui ACK.",
                        ACK_STATE_WAIT_SECONDS)
        else:
            LOG.info("Khong co canh bao active da dong bo de ACK.")

    def queue_hardware_ack(self, state):
        ack = {"version": 1, "device_id": self.device_id,
               "alert_id": state["alert_id"], "revision": state["revision"]}
        self.ack_wait_until = None
        if self.pending_ack == ack:
            return
        self.pending_ack = ack
        self.ack_info = None
        self.last_ack_attempt = float("-inf")
        LOG.info("Da xep ACK phan cung: %s revision=%s; cho bridge xac nhan.",
                 ack["alert_id"], ack["revision"])

    def process_alert_states(self):
        for _ in range(16):
            try:
                state = self.alert_states.get_nowait()
            except queue.Empty:
                break
            old = self.alert_state
            if old is not None and state["revision"] <= old["revision"]:
                # Revision cua database bridge tang don dieu. Duplicate/stale
                # khong duoc ghi de ID moi. Neu xoa DB bridge, khoi dong lai Pi.
                continue
            self.alert_state = state
            LOG.info("Bridge state: active=%s alert_id=%s revision=%s",
                     state["active"], state["alert_id"], state["revision"])
            ack = self.pending_ack
            if ack is not None and state["revision"] > ack["revision"]:
                if state["alert_id"] == ack["alert_id"] and not state["active"]:
                    LOG.info("Bridge da xac nhan ACK; da dung lap FCM cho canh bao %s.",
                             ack["alert_id"])
                else:
                    LOG.info("Bridge da chuyen trang thai; huy ACK cu, khong ACK canh bao moi.")
                self.pending_ack = None
                self.ack_info = None
            # State inactive tu app khong tu bat coi lai. Lenh dismiss cu
            # van duoc xu ly o process_commands, khong tao vong lap ACK.
        if self.ack_wait_until is not None:
            if time.monotonic() >= self.ack_wait_until:
                self.ack_wait_until = None
                LOG.warning("Het han cho ID bridge. Coi da tat; can nhan nut/s lai sau khi dong bo de dung FCM.")
            elif self.alert_state is not None and self.alert_state["active"]:
                self.queue_hardware_ack(self.alert_state)

    def service_ack(self, now):
        if self.pending_ack is None or not self.transport_ready():
            return
        if now - self.last_ack_attempt < ACK_RETRY_SECONDS:
            return
        # Khong cho mang trong main loop; nut/relay van dap ung ngay.
        # PUBACK chi xac nhan broker, KHONG phai bridge da dung FCM.
        if self.ack_info is not None:
            try:
                if not self.ack_info.is_published():
                    return  # Paho tu retransmit QoS1 khi ket noi lai.
            except (RuntimeError, ValueError):
                # MQTTMessageInfo co the giu rc=NO_CONN sau reconnect.
                # Gui lai CUNG ID/revision; bridge xu ly ACK trung an toan.
                pass
            self.ack_info = None
        self.last_ack_attempt = now
        info = self.client.publish(HARDWARE_ACK_TOPIC,
                                   json.dumps(self.pending_ack), qos=1, retain=False)
        if info.rc in (mqtt.MQTT_ERR_SUCCESS, mqtt.MQTT_ERR_NO_CONN):
            # QoS1 duoc Paho giu trong queue ca khi socket vua mat ket noi.
            self.ack_info = info
            LOG.info("Da dua ACK vao MQTT; dang cho state xac nhan tu bridge.")
        else:
            LOG.warning("Chua gui duoc ACK (rc=%s); se thu lai.", info.rc)

    def publish(self, topic, value, retain):
        # Giu QoS 0 nhu PubSubClient.publish trong code goc.
        return self.client.publish(topic, value, qos=0, retain=retain).rc == mqtt.MQTT_ERR_SUCCESS

    def service(self, now, system_on, radar_connected):
        self.service_ack(now)
        if not self.transport_ready():
            return
        if self.dirty.is_set():
            if now - self.last_state_attempt < 0.5:
                return
            self.last_state_attempt = now
            # Xoa TRUOC khi gui de khong lam mat yeu cau moi tu MQTT thread.
            self.dirty.clear()
            success = (
                self.publish("system/availability", "online", True)
                and self.publish("system/power", "1" if system_on else "0", True)
                and self.publish("system/radar_status", "connected" if system_on and radar_connected else "disconnected", True)
                and self.publish("system/network", self.network_target[0], True)
            )
            if not success:
                self.dirty.set()
                return
        if self.dirty.is_set() or not self.transport_ready():
            return
        if not self.pending_fall:
            try:
                self.falls.get_nowait()
                self.pending_fall = True
            except queue.Empty:
                return
        if self.publish("radar/fall_alert", "1", False):
            self.pending_fall = False
            LOG.info("Da dua ban tin te nga vao MQTT (QoS 0).")

    def transport_ready(self):
        with self.network_lock:
            return (self.network_target is not None
                    and self.network_target == self.network_active
                    and self.ready.is_set())

    def set_network(self, target):
        """Gọi từ main: target là snapshot SimInternetWorker, hoặc None.
        Không thực hiện I/O, không giữ main chờ ngắt/kết nối socket.
        """
        with self.network_lock:
            if self.network_target == target:
                return
            self.network_target = target
            self.ready.clear()
            self.dirty.set()
            self.network_changed.set()

    def _start_connection(self, target):
        self.client.connect_async(self.broker, self.port, keepalive=15,
                                  bind_address=target[1])
        self.client.loop_start()

    def _transport_loop(self):
        while not self.transport_stop.is_set():
            if not self.network_changed.wait(0.5):
                continue
            self.network_changed.clear()
            if self.transport_stop.is_set():
                break
            try:
                # Chỉ thread này đổi vòng mạng của Paho. Main vẫn đọc nút/relay.
                self._close_connection()
                self.ready.clear()
                with self.network_lock:
                    target = self.network_target
                    self.network_active = target
                if self.transport_stop.is_set():
                    break
                if target is not None:
                    LOG.info("Nối lại MQTT qua %s, bind IPv4 %s.", *target)
                    self._start_connection(target)
                self.dirty.set()
            except Exception:
                LOG.exception("Chuyển đường MQTT thất bại; thử lại sau 5 giây.")
                self.ready.clear()
                if not self.transport_stop.wait(5):
                    self.network_changed.set()
        self._close_connection()

    def _close_connection(self):
        try:
            if self.client.is_connected():
                info = self.client.publish("system/availability", "offline", qos=1, retain=True)
                info.wait_for_publish(timeout=2)
        except (RuntimeError, ValueError, OSError):
            LOG.exception("Không xác nhận được bản tin offline.")
        finally:
            self.client.disconnect()
            self.client.loop_stop()

    def start(self, broker, port):
        self.broker, self.port = broker, port
        # Khởi tạo async: không chờ Internet trong main.
        self.network_active = self.network_target
        if self.network_target is not None:
            self._start_connection(self.network_target)
        self.network_changed.clear()
        self.transport_thread = threading.Thread(target=self._transport_loop,
                                                  name='mqtt-route', daemon=True)
        self.transport_thread.start()

    def stop(self):
        if self.transport_thread is None:
            self._close_connection()
            return
        self.transport_stop.set()
        self.network_changed.set()
        self.transport_thread.join(timeout=15)
        if self.transport_thread.is_alive():
            LOG.warning("MQTT chưa dừng xong; relay đã được tắt bởi Controller.")