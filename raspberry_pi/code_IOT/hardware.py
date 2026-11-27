"""GPIO: relay/còi, nút tắt còi/ACK và PWR_EN_SIM.
Giả lập té ngã chỉ bằng phím f trên bàn phím (simulation.py), không dùng GPIO.
Chỉ main thread gọi các phương thức này; worker SIM chỉ YÊU CẦU bật/tắt nguồn.
Số chân BCM: relay 24, PWR_EN_SIM 23, nút tắt còi 16.
Nút nối GPIO xuống GND, pull-up nội; phát một sự kiện khi nhấn rồi nhả.
"""
from contextlib import ExitStack
import logging
import time
from gpiozero import Button, OutputDevice
from .config import RELAY_PIN, BUTTON_PIN, PWR_EN_SIM, DEBOUNCE_SECONDS

LOG = logging.getLogger("pi-fall.hardware")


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


class HardwareIO:
    def __init__(self, active_low=False):
        self.active_low = active_low
        self.stack = ExitStack()

    def __enter__(self):
        try:
            self.relay = self.stack.enter_context(OutputDevice(
                RELAY_PIN, active_high=not self.active_low, initial_value=False))
            # Enable mạch nguồn modem: active HIGH, khởi tạo LOW (tắt).
            self.sim_power = self.stack.enter_context(OutputDevice(
                PWR_EN_SIM, active_high=True, initial_value=False))
            self.silence_input = self.stack.enter_context(Button(
                BUTTON_PIN, pull_up=True, bounce_time=None))
            now = time.monotonic()
            self.silence_button = ReleaseButton(not self.silence_input.is_pressed, now)
            return self
        except Exception:
            self.stack.close()
            raise

    def poll_silence_button(self, now):
        """True một lần sau mỗi chu kỳ nhấn-nhả nút tắt còi BCM16."""
        return self.silence_button.update(not self.silence_input.is_pressed, now)

    def update(self, system_on, alarm_on):
        self.relay.value = system_on and alarm_on

    def set_sim_power(self, on):
        on = bool(on)
        if bool(self.sim_power.value) != on:
            self.sim_power.value = on
            LOG.info("PWR_EN_SIM (BCM%s) -> %s", PWR_EN_SIM, "HIGH: bật nguồn modem" if on else "LOW: tắt nguồn modem")

    def off(self):
        """Tắt relay ngay; PWR_EN_SIM giữ nguyên để PPP/SMS dừng sạch trước."""
        self.update(False, False)

    def __exit__(self, exc_type, exc, traceback):
        try:
            self.off()
            self.set_sim_power(False)
        finally:
            self.stack.close()
