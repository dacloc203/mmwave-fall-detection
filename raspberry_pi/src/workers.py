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

from .sensor.dsp import FRAME_RATE, ColumnExtractor
from .model.spectrogram import WINDOW_SIZE, WindowImager

SENTINEL = None


def pin_to_core(core, name=""):
    """Ghim process vào 1 core và in ra để kiểm tra. Windows không có sched_setaffinity -> bỏ qua; máy ít core hơn yêu cầu -> bỏ qua.
    Gọi ĐẦU worker: thread tạo sau (PyTorch, Queue, thread của AlertManager) kế thừa affinity."""
    if core is None or not hasattr(os, "sched_setaffinity") or core >= (os.cpu_count() or 1):
        print(f"[core] {name}: pid={os.getpid()} KHÔNG ghim core", flush=True)
        return
    os.sched_setaffinity(0, {core})
    print(f"[core] {name}: pid={os.getpid()} -> core {sorted(os.sched_getaffinity(0))}", flush=True)


def sensor_worker(source_factory, sensor_q, stop_event, core=None, drop_when_full=False, result_q=None):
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
                while not stop_event.is_set():
                    try:
                        sensor_q.put(msg, timeout=.2)
                        break
                    except queue.Full:
                        continue
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        if result_q is not None:
            result_q.put(("error", f"sensor: {exc!r}"))
        raise
    finally:
        if hasattr(source, "close"):
            source.close()
        if dropped:
            print(f"[sensor] bỏ {dropped} cột vì hàng đợi đầy", flush=True)
        # Do not deadlock shutdown if inference already failed and the queue is full.
        while not stop_event.is_set():
            try:
                sensor_q.put(SENTINEL, timeout=.2)
                break
            except queue.Full:
                continue
        if stop_event.is_set() and hasattr(sensor_q, 'cancel_join_thread'):
            sensor_q.cancel_join_thread()


def inference_worker(checkpoint, sensor_q, result_q, core=None, threshold=None, consecutive=None, stride=None,
                     cooldown_sec=None, policy_path=None, stop_event=None):
    pin_to_core(core, "inference")
    import torch
    torch.set_num_threads(1)               # process này chỉ có 1 core, tránh PyTorch mở thêm thread tranh chấp
    from .model.inference import FallClassifier  # Only core 1 loads torch.
    from .model.runtime_policy import resolve_runtime_settings
    imager, last_seq, k = (WindowImager() if stride is None else WindowImager(stride=stride)), -1, 0
    try:
        clf = FallClassifier(checkpoint)
        settings = resolve_runtime_settings(checkpoint, clf.threshold, clf.consecutive,
                                             stride_frames=imager.stride, window_frames=imager.window_size,
                                             frame_rate_hz=FRAME_RATE, threshold=threshold, consecutive=consecutive,
                                             cooldown_sec=cooldown_sec, policy_path=policy_path)
        print(f"[policy] {settings}, stride={imager.stride / FRAME_RATE:g}s", flush=True)
        result_q.put(("ready", settings['threshold'], settings['consecutive'], settings['cooldown_sec'],
                      imager.stride / FRAME_RATE))
        while stop_event is None or not stop_event.is_set():
            try:
                msg = sensor_q.get(timeout=.2)
            except queue.Empty:
                continue
            if msg is SENTINEL:
                break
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
    except Exception as exc:
        result_q.put(("error", f"inference: {exc!r}"))
        raise
    finally:
        result_q.put(("done",))


def make_alert_manager(options=None, *, watchdog_sec=10., allow_simulated_falls=False):
    from .alert.gpio import ConsoleActuators, GpioActuators
    from .alert.manager import AlertManager
    from .alert.mqtt import ConsoleUplink, MqttUplink
    options = options or {}
    actuators = (GpioActuators(leds=options.get('leds', False), active_low=options.get('active_low', False),
                               fall_pin=27 if allow_simulated_falls else None)
                 if options.get('gpio') else ConsoleActuators())
    uplink = (MqttUplink(broker=options['broker'], port=options['mqtt_port'],
                         device_id=options['device_id'], enabled=options.get('mqtt', False),
                         sim_phone=options.get('sim_phone', ''), sim_port=options['sim_port'],
                         sim_baud=options['sim_baud'], heartbeat_sec=options.get('heartbeat_sec', 5.),
                         ack_timeout=options.get('ack_timeout', 10.))
              if options.get('mqtt') or options.get('sim_phone') else ConsoleUplink())
    return AlertManager(actuators, uplink, watchdog_sec, warmup_sec=WINDOW_SIZE / FRAME_RATE,
                        allow_simulated_falls=allow_simulated_falls)


def alert_worker(result_q, report_q, core=None, watchdog_sec=None, options=None, stop_event=None):
    pin_to_core(core, "alert")
    from .alert.manager import WATCHDOG_SEC
    manager = make_alert_manager(options, watchdog_sec=WATCHDOG_SEC if watchdog_sec is None else watchdog_sec)
    try:
        manager.run(result_q, report_q, stop_event)
    except KeyboardInterrupt:
        report_q.put(("done",))
