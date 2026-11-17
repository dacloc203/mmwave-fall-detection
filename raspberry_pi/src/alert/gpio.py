"""GPIO belongs to the actuator thread; callbacks only enqueue commands."""
from contextlib import ExitStack
import time

DEBOUNCE_SECONDS = .05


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
            print(f"[actuator] FALL t={event['time_sec']:.1f}s P={event['prob']:.3f}", flush=True)
        elif event['type'] == 'sensor_fault':
            print(f"[actuator] SENSOR FAULT > {event['silent_sec']:g}s", flush=True)
        elif event['type'] == 'silence':
            print('[actuator] alarm silenced', flush=True)

    def tick(self, now):
        pass

    def close(self):
        pass


class GpioActuators:
    def __init__(self, *, relay_pin=23, button_pin=16, leds=False,
                 red_pin=24, green_pin=25, active_low=False, fall_pin=None):
        pins = [relay_pin, button_pin] + ([red_pin, green_pin] if leds else [])
        if fall_pin is not None:
            pins.append(fall_pin)
        if len(set(pins)) != len(pins):
            raise ValueError('GPIO pins must be distinct')
        self.pins = dict(relay=relay_pin, button=button_pin, red=red_pin, green=green_pin, fall=fall_pin)
        self.leds, self.active_low = leds, active_low
        self.stack = self.relay = self.red = self.green = None

    def start(self, command_sink):
        from gpiozero import Button, LED, OutputDevice
        self.command_sink = command_sink
        self.stack = ExitStack()
        try:
            self.relay = self.stack.enter_context(OutputDevice(
                self.pins['relay'], active_high=not self.active_low, initial_value=False))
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

    def handle(self, event):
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
            for device in (self.relay, self.red, self.green):
                if device is not None:
                    device.off()
        finally:
            if self.stack is not None:
                self.stack.close()
                self.stack = None
