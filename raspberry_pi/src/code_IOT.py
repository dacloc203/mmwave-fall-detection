#!/usr/bin/env python3
"""Pi 4: relay, nut nhan-nha, MQTT tuong thich app ESP32.
GPIO danh so BCM. Wi-Fi do Raspberry Pi OS quan ly.
Chay: python pi_fall_controller.py --keyboard
Phim f + Enter: te nga; s + Enter: tat coi; q + Enter: thoat.
"""
import argparse
import logging
import queue
import select
import signal
import sys
import threading
import time
import uuid
from contextlib import ExitStack

import paho.mqtt.client as mqtt
from gpiozero import Button, OutputDevice, LED

BROKER = "15.134.228.181"
PORT = 1883
RELAY_PIN = 23
FALL_SIM_PIN = 27
BUTTON_PIN = 16
RELAY_ACTIVE_LOW = False
# LED thuong tuy chon: do BCM23, xanh BCM24; moi LED co dien tro rieng.
#RED_LED_PIN = 23
#GREEN_LED_PIN = 24
DEBOUNCE_SECONDS = 0.050
LOG = logging.getLogger("pi-fall")


class ReleaseButton:
    """Chi phat su kien sau mot chu ky nhan-roi-nha da chong doi."""
    def __init__(self, high, now):
        self.raw_high = self.stable_high = high
        self.armed = False
        self.changed_at = now

    def update(self, high, now):
        if high != self.raw_high:
            self.raw_high = high
            self.changed_at = now
        if now - self.changed_at < DEBOUNCE_SECONDS or self.stable_high == self.raw_high:
            return False
        self.stable_high = self.raw_high
        if not self.stable_high:
            self.armed = True
            return False
        released = self.armed
        self.armed = False
        return released


class Controller:
    def __init__(self, relay, red=None, green=None):
        self.relay, self.red, self.green = relay, red, green
        self.system_on = True
        self.alarm_on = False
        self.commands = queue.Queue(maxsize=8)
        self.falls = queue.Queue(maxsize=16)
        self.ready = threading.Event()
        self.dirty = threading.Event()
        self.dirty.set()
        self.last_state_attempt = -1.0
        self.pending_fall = False
        self.subscribe_mid = None
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"RPI4-{uuid.getnode():012X}",
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )
        self.client.will_set("system/availability", "offline", qos=1, retain=True)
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
        ])
        if rc != mqtt.MQTT_ERR_SUCCESS:
            LOG.error("Khong gui duoc SUBSCRIBE: %s", rc)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if mid != self.subscribe_mid:
            return
        if len(reason_codes) != 3 or any(code.is_failure for code in reason_codes):
            LOG.error("Broker tu choi subscribe. Kiem tra quyen truy cap topic.")
            return
        self.dirty.set()
        self.ready.set()
        LOG.info("MQTT da ket noi va dang ky du 3 topic.")

    def on_connect_fail(self, client, userdata):
        LOG.warning("Chua ket noi duoc broker; se thu lai sau 5 giay.")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()
        LOG.info("MQTT ngat ket noi: %s", reason_code)

    def on_message(self, client, userdata, message):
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
            if value == "wifi":
                self.dirty.set()
            else:
                LOG.info("Ban nay dung Wi-Fi; khong xac nhan chuyen sang SIM.")

    def process_commands(self):
        for _ in range(8):
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                break
            if command == "silence":
                self.silence()
            elif command in ("on", "off"):
                powered = command == "on"
                if self.system_on != powered:
                    self.system_on = powered
                    if not powered:
                        self.alarm_on = False
                    self.dirty.set()
                    LOG.info("He thong %s", "BAT" if powered else "TAT")

    def trigger_fall(self):
        """Diem tich hop radar sau nay; goi tu vong lap dieu khien chinh."""
        if not self.system_on:
            return
        self.alarm_on = True
        try:
            self.falls.put_nowait(1)
        except queue.Full:
            LOG.warning("Hang doi te nga day; coi van dang bao.")
        LOG.info("Phat hien/mo phong te nga: bat coi.")

    def silence(self):
        self.alarm_on = False
        LOG.info("Tat coi; he thong van giu trang thai bat/tat hien tai.")

    def update_outputs(self):
        self.relay.value = self.system_on and self.alarm_on
        if self.red is not None:
            self.red.value = self.system_on and self.alarm_on
        if self.green is not None:
            self.green.value = self.system_on and not self.alarm_on

    def publish(self, topic, value, retain):
        # Giu QoS 0 nhu PubSubClient.publish trong code goc.
        return self.client.publish(topic, value, qos=0, retain=retain).rc == mqtt.MQTT_ERR_SUCCESS

    def service_mqtt(self, now):
        if not self.ready.is_set():
            return
        if self.dirty.is_set():
            if now - self.last_state_attempt < 0.5:
                return
            self.last_state_attempt = now
            # Xoa TRUOC khi gui de khong lam mat yeu cau moi tu MQTT thread.
            self.dirty.clear()
            success = (
                self.publish("system/availability", "online", True)
                and self.publish("system/power", "1" if self.system_on else "0", True)
                and self.publish("system/radar_status", "connected" if self.system_on else "disconnected", True)
                and self.publish("system/network", "wifi", True)
            )
            if not success:
                self.dirty.set()
                return
        if self.dirty.is_set() or not self.ready.is_set():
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

    def start(self, broker, port):
        self.client.connect_async(broker, port, keepalive=15)
        self.client.loop_start()

    def stop(self):
        # Tat GPIO truoc khi cho mang.
        self.alarm_on = False
        self.relay.off()
        if self.red is not None:
            self.red.off()
        if self.green is not None:
            self.green.off()
        try:
            if self.client.is_connected():
                info = self.client.publish("system/availability", "offline", qos=1, retain=True)
                info.wait_for_publish(timeout=2)
        except (RuntimeError, ValueError):
            LOG.exception("Khong xac nhan duoc ban tin offline.")
        finally:
            self.client.disconnect()
            self.client.loop_stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker", default=BROKER)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--keyboard", action="store_true", help="f/s/q + Enter")
    parser.add_argument("--leds", action="store_true", help="Bat LED roi BCM23/24")
    parser.add_argument("--active-low", action="store_true", default=RELAY_ACTIVE_LOW)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
    stopped = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    with ExitStack() as stack:
        relay = stack.enter_context(OutputDevice(RELAY_PIN, active_high=not args.active_low, initial_value=False))
        fall_input = stack.enter_context(Button(FALL_SIM_PIN, pull_up=True, bounce_time=None))
        silence_input = stack.enter_context(Button(BUTTON_PIN, pull_up=True, bounce_time=None))
        red = stack.enter_context(LED(RED_LED_PIN)) if args.leds else None
        green = stack.enter_context(LED(GREEN_LED_PIN)) if args.leds else None
        app = Controller(relay, red, green)
        now = time.monotonic()
        fall_button = ReleaseButton(not fall_input.is_pressed, now)
        silence_button = ReleaseButton(not silence_input.is_pressed, now)
        keyboard = args.keyboard
        try:
            app.update_outputs()
            app.start(args.broker, args.port)
            LOG.info("San sang. Nut te nga BCM27; nut tat coi BCM22; relay BCM17.")
            while not stopped.is_set():
                now = time.monotonic()
                app.process_commands()
                fall_released = fall_button.update(not fall_input.is_pressed, now)
                silence_released = silence_button.update(not silence_input.is_pressed, now)
                if fall_released:
                    app.trigger_fall()
                if silence_released:
                    app.silence()
                if keyboard and select.select([sys.stdin], [], [], 0)[0]:
                    line = sys.stdin.readline()
                    if not line:
                        keyboard = False
                    elif line.strip().lower() == "f":
                        app.trigger_fall()
                    elif line.strip().lower() == "s":
                        app.silence()
                    elif line.strip().lower() == "q":
                        stopped.set()
                app.update_outputs()
                app.service_mqtt(now)
                stopped.wait(0.005)
        finally:
            app.stop()


if __name__ == "__main__":
    main()
