"""
Kết nối ra ngoài (thread "network" của core 2). Giao diện mà AlertManager gọi:
  send(event) -> bool   gửi event (dict JSON được); True nếu gửi được
ConsoleUplink chỉ in ra màn hình để chạy thử trên PC; bản thật (MQTT, rớt mạng -> SIM 4G) viết trên Pi.
"""


class ConsoleUplink:
    def send(self, event: dict) -> bool:
        print(f"[uplink] gửi {event}", flush=True)
        return True
