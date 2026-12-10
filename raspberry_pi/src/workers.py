"""
Điểm vào của 3 process (mỗi process ghim 1 core trên Pi):
  sensor_worker     core 0: nguồn frame -> ColumnExtractor -> cột dB      --sensor_q-->
  inference_worker  core 1: WindowImager -> MobileNetV2 -> P(fall)         --result_q-->
  alert_worker      core 2: AlertManager (luật báo động, watchdog) + thread actuator (alert/gpio.py)
                            + thread network (alert/network.py: MQTT, Wi-Fi, SIM)   --report_q--> main
  main process: bàn phím (alert/keyboard.py) --control_q--> core 2
Các hàm ở mức module và nhận tham số picklable để chạy được với `spawn` (Windows) lẫn Linux.
"""
import logging
import os
import queue
import signal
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


LOG_FORMAT = "%(asctime)s %(levelname)s [{}]: %(message)s"


def setup_logging(name):
    """Process con tạo bằng `spawn` KHÔNG thừa hưởng logging.basicConfig của main:
    thiếu dòng này thì chỉ WARNING được in, mất hết log INFO (MQTT, SIM, Wi-Fi, app...)."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT.format(name), force=True)


def describe_alert_options(options):
    """Dòng tóm tắt chế độ core 2 lúc khởi động (như code_IOT/main.py)."""
    from . import config
    options = options or {}
    parts = []
    if options.get('gpio'):
        parts.append(f"GPIO: relay BCM{config.RELAY_PIN}{' (active-low)' if options.get('active_low') else ''}, "
                     f"nút tắt còi BCM{config.BUTTON_PIN}, PWR_EN_SIM BCM{config.PWR_EN_SIM}")
    else:
        parts.append("GPIO: TẮT (console)")
    if options.get('mqtt'):
        parts.append(f"MQTT {options['broker']}:{options['mqtt_port']} device_id={options['device_id']}, "
                     f"heartbeat {options.get('heartbeat_sec', 5.):g}s")
    else:
        parts.append("MQTT: TẮT")
    if options.get('sim'):
        detail = (f"SIM_MODE=internet (PPP qua {config.SIM_PORT} khi mất Wi-Fi/WAN, theo dõi {config.WIFI_INTERFACE})"
                  if config.SIM_MODE == 'internet' else
                  f"SIM_MODE=call_sms (SMS/gọi {'BẬT' if config.SIM_ALERT_ENABLED and config.SIM_PHONE else 'CHƯA BẬT'} "
                  f"khi mất Wi-Fi/WAN + té ngã)")
        parts.append(detail)
    else:
        parts.append("SIM/Wi-Fi: TẮT")
    if options.get('pre_alarm_sec', 0.0) > 0:
        parts.append(f"pre-alarm {options['pre_alarm_sec']:g}s")
    return "; ".join(parts)


def queue_depth(q):
    """Số phần tử đang chờ trong queue; None nếu hệ điều hành không hỗ trợ (macOS)."""
    try:
        return q.qsize()
    except (NotImplementedError, OSError):
        return None


def stop_on_sigterm(stop_event):
    """SIGTERM (systemd/kill) -> dừng êm như q/Ctrl+C: đóng radar, lưu bản ghi, tắt còi, hạ PWR_EN_SIM."""
    if stop_event is not None:
        signal.signal(signal.SIGTERM, lambda *_: stop_event.set())


def sensor_worker(source_factory, sensor_q, stop_event, core=None, drop_when_full=False, result_q=None):
    """source_factory() -> iterable frame (chạy trong process này). drop_when_full=True cho radar thật:
    không bao giờ chặn việc thu; tin mang số thứ tự nên core 1 phát hiện được cột bị mất."""
    setup_logging("core0 sensor")
    pin_to_core(core, "sensor")
    stop_on_sigterm(stop_event)
    extractor, dropped, source = ColumnExtractor(), 0, None
    try:
        source = source_factory()
        received = 0
        for frame in source:
            if stop_event.is_set():
                break
            if frame is None:   # radar đang nối lại: không có frame, chỉ để kiểm tra lệnh dừng
                continue
            # nguồn radar thật đếm frame bị mất (thuộc tính `missed`) -> số thứ tự nhảy cóc để core 1 phát hiện
            t_rx = time.monotonic()
            missed = getattr(source, "missed", 0)
            column = extractor.column(frame)
            # phần tử 3: mốc hiệu năng core 0 (src/perf.py), core 1 chuyển tiếp theo cửa sổ
            msg = (received + missed, column, dict(t_rx=t_rx, ms_col=round((time.monotonic() - t_rx) * 1000, 3),
                                                  dropped=dropped, missed=missed))
            received += 1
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
    setup_logging("core1 model")
    pin_to_core(core, "inference")
    stop_on_sigterm(stop_event)
    import torch
    from .config import TORCH_THREADS
    torch.set_num_threads(TORCH_THREADS)   # process này chỉ có 1 core, tránh PyTorch mở thêm thread tranh chấp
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
            t_get = time.monotonic()
            seq, column, *meta = msg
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
            perf = dict(meta[0]) if meta else {}
            perf.update(t_get=t_get, t_out=time.monotonic(), q_depth=queue_depth(sensor_q))
            result_q.put(("window", k, (seq + 1) / FRAME_RATE, prob, (t1 - t0) * 1000, (t2 - t1) * 1000, perf))
            k += 1
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        result_q.put(("error", f"inference: {exc!r}"))
        raise
    finally:
        result_q.put(("done",))


def make_alert_manager(options=None, *, watchdog_sec=10., allow_simulated_falls=False):
    """options (main.make_alert_options): gpio, leds, active_low, mqtt, sim, broker, mqtt_port,
    device_id, heartbeat_sec, ack_timeout. Không bật gì -> console (phát lại bản ghi)."""
    from .alert.gpio import ConsoleActuators, GpioActuators
    from .alert.manager import AlertManager
    from .alert.mqtt.client import ConsoleUplink
    from .alert.network import NetworkBackend
    options = options or {}
    actuators = (GpioActuators(leds=options.get('leds', False), active_low=options.get('active_low', False),
                               fall_pin=options.get('fall_pin'))
                 if options.get('gpio') else ConsoleActuators())
    uplink = (NetworkBackend(broker=options['broker'], port=options['mqtt_port'], device_id=options['device_id'],
                             mqtt=options.get('mqtt', False), sim=options.get('sim', False),
                             heartbeat_sec=options.get('heartbeat_sec', 5.),
                             ack_timeout=options.get('ack_timeout', 10.))
              if options.get('mqtt') or options.get('sim') else ConsoleUplink())
    return AlertManager(actuators, uplink, watchdog_sec, warmup_sec=WINDOW_SIZE / FRAME_RATE,
                        allow_simulated_falls=allow_simulated_falls,
                        pre_alarm_sec=options.get('pre_alarm_sec', 0.0),
                        perf_events=options.get('perf_events', False))


def alert_worker(result_q, report_q, core=None, watchdog_sec=None, options=None, stop_event=None, control_q=None):
    setup_logging("core2 alert")
    pin_to_core(core, "alert")
    stop_on_sigterm(stop_event)
    from .alert.manager import WATCHDOG_SEC
    try:
        manager = make_alert_manager(options, watchdog_sec=WATCHDOG_SEC if watchdog_sec is None else watchdog_sec)
    except Exception as exc:  # Cấu hình SIM/GPIO sai: báo main thay vì chết im lặng.
        logging.exception("Không khởi tạo được core 2")
        report_q.put(("error", f"alert: {exc!r}"))
        report_q.put(("done",))
        return
    logging.info("Core 2 sẵn sàng. %s", describe_alert_options(options))
    try:
        manager.run(result_q, report_q, stop_event, control_q)
    except KeyboardInterrupt:
        report_q.put(("done",))
