"""
Core 2: nhận kết quả từ core 1, quyết định báo động (FallAlarm), giữ watchdog radar, và chia việc cho 2 thread:
  thread actuator -> actuators.*   (còi, LED; KHÔNG phụ thuộc mạng, chạy ngay khi có báo động)
  thread network  -> uplink.send   (MQTT / SIM; có thể chậm hoặc lỗi, không làm trễ còi)
Tin nhận từ core 1 (tuple): ("ready", threshold, consecutive) | ("window", idx, end_sec, prob, ms_img, ms_model)
                            | ("gap", số_cột_mất) | ("done",)
Tin gửi về main qua report_q: ("window", idx, end_sec, prob, fired, ms_img, ms_model) | ("gap", n) | ("fault", s) | ("done",)
"""
import queue
import threading

WATCHDOG_SEC = 10.0   # tự chọn: ~10 chu kỳ window (1 s); quá lâu không có window nào -> coi như radar/đường xử lý lỗi


class FallAlarm:
    """Báo động khi có `consecutive` window liên tiếp P(fall) >= threshold (cùng luật với realtime_eval trong train_model.py)."""

    def __init__(self, threshold: float = 0.5, consecutive: int = 2):
        self.threshold, self.consecutive, self.run = threshold, consecutive, 0

    def update(self, prob: float) -> bool:
        """True đúng 1 lần khi chuỗi vừa đạt `consecutive` (không lặp lại cho đến khi chuỗi bị ngắt)."""
        self.run = self.run + 1 if prob >= self.threshold else 0
        return self.run == self.consecutive


class AlertManager:
    def __init__(self, actuators, uplink, watchdog_sec: float = WATCHDOG_SEC, warmup_sec: float = 6.4):
        """warmup_sec: thời gian lấp đầy window đầu tiên (WINDOW_SIZE / FRAME_RATE), cộng thêm vào hạn chờ window đầu."""
        self.actuators, self.uplink = actuators, uplink
        self.watchdog_sec, self.warmup_sec = watchdog_sec, warmup_sec
        self._act_q, self._net_q = queue.Queue(), queue.Queue()
        self._threads = [
            threading.Thread(target=self._worker, args=(self._act_q, self._handle_actuator), name="actuator"),
            threading.Thread(target=self._worker, args=(self._net_q, self.uplink.send), name="network"),
        ]

    def _handle_actuator(self, event: dict):
        if event["type"] == "fall":
            self.actuators.fall_alarm(event)
        elif event["type"] == "sensor_fault":
            self.actuators.sensor_fault(event)

    @staticmethod
    def _worker(q: queue.Queue, handler):
        while (event := q.get()) is not None:
            try:
                handler(event)
            except Exception as exc:  # một thiết bị lỗi không được làm chết thread / thread kia
                print(f"[alert] lỗi khi xử lý {event}: {exc!r}", flush=True)

    def _emit(self, event: dict):
        self._act_q.put(event)
        self._net_q.put(event)

    def run(self, in_q, report_q):
        """Vòng lặp core 2; kết thúc khi nhận ("done",)."""
        for t in self._threads:
            t.start()
        alarm, faulted, n_windows = None, False, 0
        try:
            while True:
                # chưa có "ready" (model còn đang nạp) thì chưa canh watchdog
                if alarm is None:
                    timeout = None
                else:
                    timeout = self.watchdog_sec + (self.warmup_sec if n_windows == 0 else 0.0)
                try:
                    msg = in_q.get(timeout=timeout)
                except queue.Empty:
                    if not faulted:
                        faulted = True
                        self._emit({"type": "sensor_fault", "silent_sec": self.watchdog_sec})
                        report_q.put(("fault", self.watchdog_sec))
                    continue
                faulted = False
                kind = msg[0]
                if kind == "ready":
                    alarm = FallAlarm(msg[1], msg[2])
                elif kind == "window":
                    _, idx, end_sec, prob, ms_img, ms_model = msg
                    n_windows += 1
                    fired = alarm.update(prob)
                    if fired:
                        self._emit({"type": "fall", "time_sec": end_sec, "prob": prob})
                    report_q.put(("window", idx, end_sec, prob, fired, ms_img, ms_model))
                elif kind == "gap":
                    report_q.put(msg)
                elif kind == "done":
                    break
        finally:
            for q in (self._act_q, self._net_q):
                q.put(None)
            for t in self._threads:
                t.join(timeout=5)
            report_q.put(("done",))
