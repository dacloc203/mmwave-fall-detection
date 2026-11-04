"""
Điểm vào của 3 process (mỗi process ghim 1 core trên Pi):
  sensor_worker     core 0: nguồn frame -> ColumnExtractor -> cột dB      --sensor_q-->
  inference_worker  core 1: WindowImager -> MobileNetV2 -> P(fall)         --result_q-->
  alert_worker      core 2: AlertManager (luật báo động, watchdog, 2 thread actuator/network)  --report_q--> main
Các hàm ở mức module và nhận tham số picklable để chạy được với `spawn` (Windows) lẫn Linux.
"""
import os
import queue
import time

from dsp import FRAME_RATE, ColumnExtractor
from spectrogram import WINDOW_SIZE, WindowImager

SENTINEL = None


def pin_to_core(core, name=""):
    """Ghim process vào 1 core và in ra để kiểm tra. Windows không có sched_setaffinity -> bỏ qua; máy ít core hơn yêu cầu -> bỏ qua.
    Gọi ĐẦU worker: thread tạo sau (PyTorch, Queue, thread của AlertManager) kế thừa affinity."""
    if core is None or not hasattr(os, "sched_setaffinity") or core >= (os.cpu_count() or 1):
        print(f"[core] {name}: pid={os.getpid()} KHÔNG ghim core", flush=True)
        return
    os.sched_setaffinity(0, {core})
    print(f"[core] {name}: pid={os.getpid()} -> core {sorted(os.sched_getaffinity(0))}", flush=True)


def sensor_worker(source_factory, sensor_q, stop_event, core=None, drop_when_full=False):
    """source_factory() -> iterable frame (chạy trong process này). drop_when_full=True cho radar thật:
    không bao giờ chặn việc thu; tin mang số thứ tự nên core 1 phát hiện được cột bị mất."""
    pin_to_core(core, "sensor")
    extractor, dropped, source = ColumnExtractor(), 0, None
    try:
        source = source_factory()
        for i, frame in enumerate(source):
            if stop_event.is_set():
                break
            # nguồn radar thật đếm frame bị mất (thuộc tính `missed`) -> số thứ tự nhảy cóc để core 1 phát hiện
            msg = (i + getattr(source, "missed", 0), extractor.column(frame))
            if drop_when_full:
                try:
                    sensor_q.put_nowait(msg)
                except queue.Full:
                    dropped += 1
            else:
                sensor_q.put(msg)
    except KeyboardInterrupt:
        pass
    finally:
        if hasattr(source, "close"):
            source.close()
        if dropped:
            print(f"[sensor] bỏ {dropped} cột vì hàng đợi đầy", flush=True)
        sensor_q.put(SENTINEL)


def inference_worker(checkpoint, sensor_q, result_q, core=None, threshold=None, consecutive=None, stride=None):
    pin_to_core(core, "inference")
    import torch
    torch.set_num_threads(1)               # process này chỉ có 1 core, tránh PyTorch mở thêm thread tranh chấp
    from inference import FallClassifier   # nạp trong process để core 0/2 không phải import torch
    imager, last_seq, k = (WindowImager() if stride is None else WindowImager(stride=stride)), -1, 0
    try:
        clf = FallClassifier(checkpoint)
        result_q.put(("ready", clf.threshold if threshold is None else threshold,
                      clf.consecutive if consecutive is None else consecutive))
        while (msg := sensor_q.get()) is not SENTINEL:
            seq, column = msg
            if seq != last_seq + 1:        # mất cột -> window phải gồm các cột liên tiếp, bắt đầu lại
                imager.reset()
                result_q.put(("gap", seq - last_seq - 1))
            last_seq = seq
            t0 = time.perf_counter()
            image = imager.push(column)
            if image is None:
                continue
            t1 = time.perf_counter()
            prob = clf.predict(image)
            t2 = time.perf_counter()
            result_q.put(("window", k, (seq + 1) / FRAME_RATE, prob, (t1 - t0) * 1000, (t2 - t1) * 1000))
            k += 1
    except KeyboardInterrupt:
        pass
    finally:
        result_q.put(("done",))


def alert_worker(result_q, report_q, core=None, watchdog_sec=None):
    pin_to_core(core, "alert")
    from actuators import ConsoleActuators
    from alert_manager import WATCHDOG_SEC, AlertManager
    from connectivity import ConsoleUplink
    manager = AlertManager(ConsoleActuators(), ConsoleUplink(),
                           WATCHDOG_SEC if watchdog_sec is None else watchdog_sec,
                           warmup_sec=WINDOW_SIZE / FRAME_RATE)
    try:
        manager.run(result_q, report_q)
    except KeyboardInterrupt:
        report_q.put(("done",))
