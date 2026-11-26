"""Trạng thái hệ thống: phối hợp MQTT và relay, không chứa giao thức UART."""
import logging
import queue

LOG = logging.getLogger("pi-fall.controller")


class Controller:
    def __init__(self, hardware, mqtt_app, simulation_mode):
        self.hardware = hardware
        self.mqtt = mqtt_app
        self.system_on = True
        self.radar_connected = simulation_mode
        self.alarm_on = False
        self.fall_sequence = 0

    def process_commands(self):
        self.mqtt.process_alert_states()
        for _ in range(8):
            try:
                command = self.mqtt.commands.get_nowait()
            except queue.Empty:
                break
            if command == "silence":
                self.silence()  # dismiss từ app không phát ACK lặp.
            elif command in ("on", "off"):
                powered = command == "on"
                if self.system_on != powered:
                    self.system_on = powered
                    if not powered:
                        self.alarm_on = False
                    self.mqtt.dirty.set()
                    LOG.info("Hệ thống %s", "BẬT" if powered else "TẮT")

    def set_radar_connected(self, connected):
        if self.radar_connected != connected:
            self.radar_connected = connected
            self.mqtt.dirty.set()

    def trigger_fall(self):
        if not self.system_on:
            return
        self.alarm_on = True
        self.fall_sequence += 1
        self.mqtt.queue_fall()
        LOG.info("Phát hiện/mô phỏng té ngã: bật còi.")

    def silence(self, acknowledge=False):
        had_alarm = self.alarm_on
        self.alarm_on = False
        LOG.info("Tắt còi; giữ trạng thái bật/tắt hệ thống.")
        if acknowledge:
            self.mqtt.request_hardware_ack(had_alarm)

    def update_outputs(self):
        self.hardware.update(self.system_on, self.alarm_on)

    def service_mqtt(self, now):
        self.mqtt.service(now, self.system_on, self.radar_connected)

    def stop(self):
        self.alarm_on = False
        self.hardware.off()  # Tắt relay TRƯỚC khi chờ kết nối mạng/worker.
        self.mqtt.stop()
