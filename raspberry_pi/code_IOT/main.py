#!/usr/bin/env python3
"""File chính: python code_IOT/main.py --keyboard --device-id pi-01.
Hoặc: python -m code_IOT --keyboard (từ thư mục raspberry_pi).
"""
# Cho phép cả chạy file trực tiếp lẫn python -m code_IOT.
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "code_IOT"

import argparse
import logging
import signal
import threading
import time
from . import config

LOG = logging.getLogger("pi-fall.main")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker", default=config.BROKER)
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--device-id", default=config.DEVICE_ID)
    parser.add_argument("--keyboard", action="store_true", help="f/s/q/w/r + Enter; w: giả mất Wi-Fi, r: theo dõi thật")
    parser.add_argument("--active-low", action="store_true", default=config.RELAY_ACTIVE_LOW)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")

    # Import sau parse_args để --help không cần GPIO/thư viện phần cứng.
    from .hardware import HardwareIO
    from .mqtt_app import MqttApp
    from .controller import Controller
    from .simulation import KeyboardSimulation
    from .fall_detection import FallDetector
    from .wifi_monitor import WifiMonitor
    from .sim_alert import create_sim_alert_worker

    detector = FallDetector(config.SIMULATION_MODE)
    if config.SIM_MODE not in ('call_sms', 'internet'):
        raise ValueError("SIM_MODE phải là 'call_sms' hoặc 'internet'")
    # Chọn một chế độ; không để hai worker cùng chiếm UART.
    sim_worker = create_sim_alert_worker() if config.SIM_MODE == 'call_sms' else None
    internet = None
    sms_network = None
    if config.SIM_MODE == 'internet':
        from .sim_internet import SimInternetWorker
        internet = SimInternetWorker(args.broker, args.port)
    else:
        from .sms_network import CallSmsNetworkMonitor
        sms_network = CallSmsNetworkMonitor()
    wifi = WifiMonitor()
    keyboard = KeyboardSimulation(args.keyboard, config.SIMULATION_MODE)
    stopped = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())

    # PWR_EN_SIM (BCM23) khởi tạo LOW; HIGH khi mất Wi-Fi; LOW khi thoát.
    with HardwareIO(args.active_low) as hardware:
        mqtt_app = MqttApp(device_id=args.device_id)
        if internet is not None:
            mqtt_app.set_network(None)  # Chờ kiểm chứng route rồi mới nối MQTT.
        app = Controller(hardware, mqtt_app, config.SIMULATION_MODE)
        last_fall_sequence = 0
        try:
            wifi.start()
            if internet is not None:
                internet.start()
            if sms_network is not None:
                sms_network.start()
            if sim_worker is not None:
                sim_worker.start()
            app.update_outputs()
            mqtt_app.start(args.broker, args.port)
            detector.start()
            LOG.info("Chế độ %s; SIM_MODE=%s; relay BCM%s; nút tắt còi BCM%s; PWR_EN_SIM BCM%s.",
                     "MÔ PHỎNG" if config.SIMULATION_MODE else "RADAR THẬT",
                     config.SIM_MODE, config.RELAY_PIN, config.BUTTON_PIN,
                     config.PWR_EN_SIM)
            if args.keyboard:
                LOG.info("Phím + Enter: f=ngã, s=tắt còi/ACK, w=giả mất Wi-Fi, "
                         "r=theo dõi Wi-Fi thật, q=thoát. f/w chỉ dùng trong mô phỏng.")
            while not stopped.is_set():
                now = time.monotonic()
                app.process_commands()
                detector.poll(app, now)  # Không làm gì khi đang mô phỏng.
                if hardware.poll_silence_button(now):
                    app.silence(acknowledge=True)
                action = keyboard.poll()
                if action == "fall":
                    app.trigger_fall()
                elif action == "silence":
                    app.silence(acknowledge=True)
                elif action == "quit":
                    stopped.set()
                app.update_outputs()
                new_fall = app.fall_sequence != last_fall_sequence
                last_fall_sequence = app.fall_sequence
                # w/r ghi đè trạng thái Wi-Fi; chế độ internet sẽ đổi route THẬT.
                # Log WifiMonitor vẫn báo trạng thái wlan0 THẬT.
                wifi_connected = keyboard.effective_wifi_state(wifi.snapshot())
                if internet is not None:
                    internet.update(wifi_connected)
                    network_request = mqtt_app.take_network_request()
                    if network_request is not None:
                        internet.request_network(network_request)
                    mqtt_app.set_network(internet.snapshot())
                    # Worker quyết định thời điểm (trước quay số / sau khi dừng PPP).
                    hardware.set_sim_power(internet.sim_power_requested())
                else:
                    if mqtt_app.take_network_request() is not None:
                        LOG.warning("Đổi mạng từ app cần SIM_MODE='internet'; đang dùng gọi/SMS.")
                        mqtt_app.dirty.set()
                    # Gọi/SMS: mất liên kết HOẶC WAN lỗi 3 vòng; không bật PPP.
                    sms_network.update(wifi_connected)
                    sms_network.service(new_fall, sim_worker, now)
                    hardware.set_sim_power(sms_network.sim_power_needed(sim_worker, now))
                app.service_mqtt(now)
                stopped.wait(0.005)
        finally:
            app.stop()
            if internet is not None and internet.ident is not None:
                internet.close()
            if sms_network is not None:
                sms_network.close()
            if sim_worker is not None and sim_worker.ident is not None:
                sim_worker.close()
            if wifi.ident is not None:
                wifi.close()
            detector.close()
            # Thoát khối with: HardwareIO hạ PWR_EN_SIM SAU khi PPP/SIM worker đã dừng.


if __name__ == "__main__":
    main()