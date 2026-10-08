"""
Thiết bị chấp hành (thread "actuator" của core 2): còi, LED. Giao diện mà AlertManager gọi:
  fall_alarm(event)    event = {"type": "fall", "time_sec", "prob"}
  sensor_fault(event)  event = {"type": "sensor_fault", "silent_sec"}
ConsoleActuators chỉ in ra màn hình để chạy thử trên PC; bản GPIO (buzzer, LED, nút hủy) viết trên Pi.
"""


class ConsoleActuators:
    def fall_alarm(self, event: dict):
        print(f"[actuator] CÒI + LED: phát hiện ngã t={event['time_sec']:.1f}s P={event['prob']:.3f}", flush=True)

    def sensor_fault(self, event: dict):
        print(f"[actuator] LED LỖI: radar im lặng > {event['silent_sec']:.0f}s", flush=True)
