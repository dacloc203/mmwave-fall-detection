"""Theo dõi kết nối wlan0 bằng NetworkManager; không kiểm tra Internet."""
import logging
import os
import re
import subprocess
import threading
import time
from ..config import WIFI_INTERFACE, WIFI_POLL_SECONDS, WIFI_STALE_SECONDS

LOG = logging.getLogger("pi-fall.wifi")

class WifiMonitor(threading.Thread):
    """Theo doi ket noi Wi-Fi qua NetworkManager, KHONG dong nhat voi MQTT.
    Wi-Fi con noi router nhung router mat Internet KHONG kich fallback nay.
    Unknown (nmcli loi/tre) khong tu coi la mat Wi-Fi; log de nguoi dung biet.
    """
    def __init__(self):
        super().__init__(name="wifi-monitor", daemon=True)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.value = None
        self.checked_at = 0.0

    def snapshot(self):
        with self.lock:
            if time.monotonic() - self.checked_at > WIFI_STALE_SECONDS:
                return None
            return self.value

    def run(self):
        previous = "initial"
        while not self.stopping.is_set():
            value = None
            try:
                result = subprocess.run(
                    ["nmcli", "-g", "GENERAL.STATE", "device", "show", WIFI_INTERFACE],
                    capture_output=True, text=True, timeout=2, check=True,
                    env={**os.environ, "LC_ALL": "C"},
                )
                match = re.match(r"\s*(\d+)", result.stdout)
                if match is None:
                    raise ValueError("Khong doc duoc GENERAL.STATE")
                # NM_DEVICE_STATE: 100=activated, 0=unknown, 10=unmanaged.
                state = int(match.group(1))
                value = None if state in (0, 10) else state == 100
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            with self.lock:
                self.value = value
                self.checked_at = time.monotonic()
            if value != previous:
                LOG.info("Wi-Fi: %s", {True: "connected", False: "disconnected", None: "UNKNOWN: kiem tra nmcli/wlan0"}[value])
                previous = value
            self.stopping.wait(WIFI_POLL_SECONDS)

    def close(self):
        self.stopping.set()
        self.join(timeout=3)
