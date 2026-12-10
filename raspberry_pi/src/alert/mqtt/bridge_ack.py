"""Bridge state validation and hardware ACK lifecycle, owned by the network thread.

MQTT callbacks only queue validated state. A bridge revision confirms an ACK;
PUBACK alone does not. This module accesses neither GPIO nor the modem.
"""
import json
import logging
import queue
import time

from .. import perf_hook

LOG = logging.getLogger('pi-fall.bridge-ack')
ALERT_STATE_TOPIC = 'system/alert_state'
HARDWARE_ACK_TOPIC = 'device/alert_ack'
ACK_RETRY_SECONDS = 2.
ACK_STATE_WAIT_SECONDS = 10.


class BridgeAck:
    def __init__(self, device_id, cancel_before, clock=time.monotonic):
        self.device_id, self.cancel_before, self.clock = device_id, cancel_before, clock
        self.alert_states = queue.Queue(maxsize=16)
        self.alert_state = self.pending_ack = self.ack_info = None
        self.last_ack_attempt = float('-inf')
        self.ack_wait_until = self._silence_before = None

    def receive(self, payload):
        """MQTT callback: validate and enqueue, including retained bridge state."""
        if len(payload) > 4096:
            return
        try:
            state = json.loads(payload.decode("utf-8"))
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
        try:
            self.alert_states.put_nowait(state)
        except queue.Full:
            try:
                self.alert_states.get_nowait()
            except queue.Empty:
                pass
            self.alert_states.put_nowait(state)

    def new_fall(self):
        # An old button press must never acknowledge a later incident.
        self.ack_wait_until = self._silence_before = None

    def reset_transport(self):
        # Retry the same ID/revision after discarding the old MQTT client.
        self.ack_info = None

    def silence(self, *, acknowledge, had_alarm):
        self._silence_before = self.clock()
        if not acknowledge:
            self.cancel_before(self._silence_before)
        LOG.info("Tat coi; he thong van giu trang thai bat/tat hien tai.")
        if acknowledge:
            self.process_alert_states()
            if self.alert_state is not None and self.alert_state["active"]:
                # Bridge gom cac raw fall khi active thanh cung mot canh bao.
                # Bo cac raw fall chua gui TRUOC lan nhan nay, de chung khong
                # toi sau ACK va vo tinh mo lai canh bao vua duoc xac nhan.
                # Su kien nga MOI sau lan nhan van duoc gui binh thuong.
                self.cancel_before(self._silence_before)
                self.queue_hardware_ack(self.alert_state)
            elif had_alarm:
                # Raw fall='1' chua co ID; chi bridge co quyen cap ID.
                # Cho ngan cho ca nhan nut ngay sau f, khong cho vo han de
                # tranh mot lan nhan cu vo tinh xac nhan lan nga tuong lai.
                self.ack_wait_until = self.clock() + ACK_STATE_WAIT_SECONDS
                LOG.warning("Chua co ID canh bao; cho bridge toi da %.0fs de gui ACK.",
                            ACK_STATE_WAIT_SECONDS)
            else:
                LOG.info("Khong co canh bao active da dong bo de ACK.")

    def queue_hardware_ack(self, state):
        if self._silence_before is not None:
            self.cancel_before(self._silence_before)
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
            # Server (bridge) đã tạo/đổi cảnh báo -> mốc gần nhất với lúc app nhận FCM
            perf_hook.emit('bridge_state', f"active={state['active']} alert_id={state['alert_id']} "
                                           f"revision={state['revision']}")
            LOG.info("Bridge state: active=%s alert_id=%s revision=%s",
                     state["active"], state["alert_id"], state["revision"])
            ack = self.pending_ack
            if ack is not None and state["revision"] > ack["revision"]:
                if state["alert_id"] == ack["alert_id"] and not state["active"]:
                    perf_hook.emit('bridge_ack_confirmed', f"alert_id={ack['alert_id']}")
                    LOG.info("Bridge da xac nhan ACK; da dung lap FCM cho canh bao %s.",
                             ack["alert_id"])
                else:
                    LOG.info("Bridge da chuyen trang thai; huy ACK cu, khong ACK canh bao moi.")
                self.pending_ack = None
                self.ack_info = None
            # State inactive tu app khong tu bat coi lai. Lenh dismiss cu
            # van duoc xu ly o process_commands, khong tao vong lap ACK.
        if self.ack_wait_until is not None:
            if self.clock() >= self.ack_wait_until:
                self.ack_wait_until = None
                LOG.warning("Het han cho ID bridge. Coi da tat; can nhan nut/s lai sau khi dong bo de dung FCM.")
            elif self.alert_state is not None and self.alert_state["active"]:
                self.queue_hardware_ack(self.alert_state)

    def service_ack(self, now, *, ready, publish):
        if self.pending_ack is None or not ready:
            return
        if now - self.last_ack_attempt < ACK_RETRY_SECONDS:
            return
        # Never wait for PUBACK here; GPIO has an independent service queue.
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
        info = publish(self.pending_ack)
        perf_hook.emit('mqtt_publish_hw_ack', f"alert_id={self.pending_ack['alert_id']} "
                                              f"revision={self.pending_ack['revision']} queued={info is not None}")
        if info is not None:
            self.ack_info = info
            LOG.info("Da dua ACK vao MQTT; dang cho state xac nhan tu bridge.")
