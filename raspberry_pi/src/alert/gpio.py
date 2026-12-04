"""Core 2, thread actuator: sở hữu MỌI chân GPIO; callback chỉ đưa lệnh vào queue.

Chân (src/config.py, số BCM): relay/còi RELAY_PIN=24, nút tắt còi BUTTON_PIN=16,
PWR_EN_SIM=23 (enable nguồn modem), LED tùy chọn. Nút nối GPIO xuống GND, pull-up nội;
phát một lệnh 'silence' (kèm ACK) sau mỗi chu kỳ nhấn-rồi-nhả đã chống dội.
PWR_EN_SIM chỉ đổi khi thread network gửi sự kiện 'sim_power'; khởi tạo và đóng = LOW.
AlertManager đóng thread network TRƯỚC thread này, nên PPP/SMS dừng xong rồi mới hạ nguồn.
"""
from contextlib import ExitStack
import logging
import time

from .. import config

LOG = logging.getLogger('pi-fall.gpio')
DEBOUNCE_SECONDS = config.DEBOUNCE_SECONDS


class ReleaseButton:
    """One command per debounced press-and-release, matching the original IoT code."""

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
        released, self.armed = self.armed, False
        return released


class ConsoleActuators:
    def start(self, command_sink):
        pass

    def handle(self, event):
        if event['type'] == 'fall':
            if event.get('pre_alarm_sec'):
                print(f"[actuator] PRE-ALARM ({event['pre_alarm_sec']:g}s) FALL t={event['time_sec']:.1f}s P={event['prob']:.3f}", flush=True)
            else:
                print(f"[actuator] FALL t={event['time_sec']:.1f}s P={event['prob']:.3f}", flush=True)
        elif event['type'] == 'sensor_fault':
            print(f"[actuator] SENSOR FAULT > {event['silent_sec']:g}s", flush=True)
        elif event['type'] == 'silence':
            if event.get('pre_alarm_cancelled'):
                print('[actuator] pre-alarm cancelled locally (no app/SIM alert)', flush=True)
            else:
                print('[actuator] alarm silenced', flush=True)
        elif event['type'] == 'sim_power':
            print(f"[actuator] PWR_EN_SIM -> {'HIGH' if event['on'] else 'LOW'} (console, không ghi GPIO)", flush=True)

    def tick(self, now):
        pass

    def close(self):
        pass


class GpioActuators:
    def __init__(self, *, relay_pin=config.RELAY_PIN, button_pin=config.BUTTON_PIN, leds=False,
                 red_pin=config.LED_RED_PIN, green_pin=config.LED_GREEN_PIN, active_low=config.RELAY_ACTIVE_LOW,
                 fall_pin=None, sim_power_pin=config.PWR_EN_SIM):
        if leds and (red_pin is None or green_pin is None):
            raise ValueError('--leds cần LED_RED_PIN và LED_GREEN_PIN trong src/config.py')
        pins = [relay_pin, button_pin] + ([red_pin, green_pin] if leds else [])
        pins += [pin for pin in (fall_pin, sim_power_pin) if pin is not None]
        if len(set(pins)) != len(pins):
            raise ValueError('GPIO pins must be distinct')
        self.pins = dict(relay=relay_pin, button=button_pin, red=red_pin, green=green_pin,
                         fall=fall_pin, sim_power=sim_power_pin)
        self.leds, self.active_low = leds, active_low
        self.stack = self.relay = self.red = self.green = self.sim_power = None

    def start(self, command_sink):
        from gpiozero import Button, LED, OutputDevice
        self.command_sink = command_sink
        self.stack = ExitStack()
        try:
            self.relay = self.stack.enter_context(OutputDevice(
                self.pins['relay'], active_high=not self.active_low, initial_value=False))
            if self.pins['sim_power'] is not None:
                # Enable mạch nguồn modem: active HIGH, khởi tạo LOW (tắt).
                self.sim_power = self.stack.enter_context(OutputDevice(
                    self.pins['sim_power'], active_high=True, initial_value=False))
            self.cancel = self.stack.enter_context(Button(self.pins['button'], pull_up=True, bounce_time=None))
            self.cancel_state = ReleaseButton(not self.cancel.is_pressed, time.monotonic())
            self.fall = None
            if self.pins['fall'] is not None:
                self.fall = self.stack.enter_context(Button(self.pins['fall'], pull_up=True, bounce_time=None))
                self.fall_state = ReleaseButton(not self.fall.is_pressed, time.monotonic())
            if self.leds:
                self.red = self.stack.enter_context(LED(self.pins['red']))
                self.green = self.stack.enter_context(LED(self.pins['green']))
        except Exception:
            self.close()
            raise

    def set_sim_power(self, on):
        on = bool(on)
        if self.sim_power is not None and bool(self.sim_power.value) != on:
            self.sim_power.value = on
            LOG.info("PWR_EN_SIM (BCM%s) -> %s", self.pins['sim_power'],
                     "HIGH: bật nguồn modem" if on else "LOW: tắt nguồn modem")

    def handle(self, event):
        if event['type'] == 'sim_power':
            self.set_sim_power(event['on'])
            return
        state = event['state']
        alarm = state['system_on'] and state['alarm_on']
        self.relay.value = alarm
        if self.red is not None:
            self.red.value = alarm
        if self.green is not None:
            self.green.value = state['system_on'] and not alarm

    def tick(self, now):
        if self.cancel_state.update(not self.cancel.is_pressed, now):
            self.command_sink('silence', acknowledge=True)
        if self.fall is not None and self.fall_state.update(not self.fall.is_pressed, now):
            self.command_sink('fall')

    def close(self):
        try:
            for device in (self.relay, self.red, self.green, self.sim_power):
                if device is not None:
                    device.off()
        finally:
            if self.stack is not None:
                self.stack.close()
                self.stack = None
