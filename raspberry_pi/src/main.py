"""
Vòng lặp chính: nguồn frame I/Q -> DSP online -> MobileNetV2 -> luật báo động.
Nguồn frame là bất kỳ iterable nào trả về frame complex (n_sweeps, n_bins): hiện có FileSource (phát lại .h5, sources.py),
sau này thay bằng xm125 (radar thật) mà không đổi phần còn lại.

  python main.py person_2/fall_standing_forward_001 --realtime       # đúng nhịp 10 Hz như radar thật
  python main.py person_2/fall_standing_forward_001 --multiprocess   # 3 process (core 0/1/2), xem workers.py
  python main.py --radar --port /dev/ttyUSB0 --multiprocess         # radar XM125 thật, chạy liên tục đến khi Ctrl+C
  python main.py --radar --port COM7 --multiprocess --record thu1   # ghi vào recordings/thu1/: thu1.npy (frame thô), thu1.csv (P(fall)), thu1.png
  python main.py thu1 --multiprocess                                # phát lại bản ghi recordings/thu1/thu1.npy
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import csv
import functools
import logging
import multiprocessing as mp
import os
import queue
import re
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "src"

from .alert.manager import FallAlarm
from .alert.alarm_rules import AlarmConfig
from .sensor.dsp import FRAME_RATE
from .model.spectrogram import STRIDE, WINDOW_SIZE, OnlineSpectrogram
from .sensor.sources import PI_ROOT, RECORDINGS, FileSource, Recorder, resolve_h5
from .model.runtime_policy import load_runtime_policy, validate_policy_timing, resolve_runtime_settings

DEFAULT_CKPT = PI_ROOT / "models" / "mobilenet_v2_radar_final.pt"
SENSOR_QUEUE_SIZE = 100   # tự chọn: 10 s cột Doppler (10 Hz) để chịu được lúc model nạp hoặc suy luận chậm


def save_plot(npy_path, png_path, threshold, checkpoint):
    """Vẽ <tên>.png cho bản ghi; matplotlib là tùy chọn (thiếu thì bỏ qua, bản ghi vẫn đủ .npy/.csv)."""
    if not npy_path.exists():
        return
    try:
        if threshold is None:
            import torch
            threshold = torch.load(checkpoint, map_location="cpu", weights_only=False).get("threshold", 0.5)
        from .tools.plot_recording import plot_recording
        plot_recording(npy_path, png_path, threshold)
    except ImportError as exc:
        print(f"[plot] bỏ qua vẽ hình ({exc}); vẽ sau bằng: python -m src.tools.plot_recording {npy_path.stem}", flush=True)


def print_row(row):
    k, end_sec, prob, fired, ms_dsp, ms_model = row
    print(f"window {k}  end t={end_sec:5.1f}s  P(fall)={prob:.3f}  dsp={ms_dsp:.1f}ms  "
          f"model={ms_model:.0f}ms" + ("   >>> BÁO ĐỘNG NGÃ" if fired else ""), flush=True)


def run(source, classifier, threshold: float, consecutive: int, on_alarm=None, stride: int = STRIDE,
        cooldown_sec: float = 0.):
    """1 process: chạy hết nguồn; trả list (window, kết thúc_giây, P(fall), báo_động, ms_dsp, ms_model). Gọi on_alarm(end_sec) khi báo động."""
    dsp = OnlineSpectrogram(WINDOW_SIZE, stride)
    alarm, rows = FallAlarm(threshold, consecutive, cooldown_sec, stride / FRAME_RATE), []
    for i, frame in enumerate(source):
        t0 = time.perf_counter()
        image = dsp.push(frame)
        if image is None:
            continue
        t1 = time.perf_counter()
        prob = classifier.predict(image)
        t2 = time.perf_counter()
        end_sec = (i + 1) / FRAME_RATE
        fired = alarm.update(prob, end_sec)
        rows.append((len(rows), end_sec, prob, fired, (t1 - t0) * 1000, (t2 - t1) * 1000))
        print_row(rows[-1])
        if fired and on_alarm:
            on_alarm(end_sec)
    return rows


def run_multiprocess(source_factory, checkpoint, threshold=None, consecutive=None, drop_when_full=False,
                     watchdog_sec=None, cores=(0, 1, 2), stride=STRIDE, cooldown_sec=None, policy_path=None,
                     alert_options=None):
    """3 process nối bằng Queue (workers.py). Trả list như run(); ms_dsp = thời gian gom window + tạo ảnh (core 1)."""
    from . import workers
    ctx = mp.get_context("spawn")          # cùng hành vi trên Windows và Linux, tránh fork cùng PyTorch
    sensor_q, result_q, report_q = ctx.Queue(SENSOR_QUEUE_SIZE), ctx.Queue(), ctx.Queue()
    stop = ctx.Event()
    procs = [
        ctx.Process(target=workers.sensor_worker, args=(source_factory, sensor_q, stop, cores[0], drop_when_full, result_q), name="sensor"),
        ctx.Process(target=workers.inference_worker, args=(str(checkpoint), sensor_q, result_q, cores[1], threshold, consecutive, stride, cooldown_sec, policy_path, stop), name="inference"),
        ctx.Process(target=workers.alert_worker, args=(result_q, report_q, cores[2], watchdog_sec, alert_options, stop), name="alert"),
    ]
    rows = []
    started = []
    try:
        for p in procs:
            p.start()
            started.append(p)
        while True:
            try:
                msg = report_q.get(timeout=1.0)
            except queue.Empty:
                dead = [p.name for p in procs if p.exitcode not in (None, 0)]
                if dead:
                    raise RuntimeError(f"process {dead} đã dừng bất thường")
                if not procs[2].is_alive():
                    raise RuntimeError('alert process exited without a completion report')
                continue
            if msg[0] == "done":
                break
            if msg[0] == "window":
                rows.append(msg[1:])
                print_row(rows[-1])
            elif msg[0] == "gap":
                print(f"[main] MẤT {msg[1]} cột, window bắt đầu lại", flush=True)
            elif msg[0] == "fault":
                print(f"[main] WATCHDOG: không có window nào trong {msg[1]:.0f}s", flush=True)
            elif msg[0] == "error":
                raise RuntimeError(msg[1])
    except KeyboardInterrupt:
        print("[main] Ctrl+C: dừng các process", flush=True)
    finally:
        stop.set()
        for p in started:
            p.join(timeout=20)
            if p.is_alive():
                p.terminate()
                p.join(timeout=2)
        for q in (sensor_q, result_q, report_q):
            q.close()
            q.join_thread()
    return rows


def add_alert_arguments(parser):
    """Shared options for the real pipeline and the explicit IoT demo."""
    parser.add_argument('--gpio', action='store_true', help='enable BCM23 relay and BCM16 cancel button')
    parser.add_argument('--leds', action='store_true', help='enable BCM24/25 LEDs; requires --gpio')
    parser.add_argument('--active-low', action='store_true', help='active-low relay; requires --gpio')
    parser.add_argument('--mqtt', action='store_true', help='enable MQTT/bridge communication')
    parser.add_argument('--broker', default=os.environ.get('MQTT_HOST', '15.134.228.181'))
    parser.add_argument('--mqtt-port', type=int, default=1883)
    parser.add_argument('--device-id', default=os.environ.get('DEVICE_ID', 'pi-01'))
    parser.add_argument('--heartbeat-sec', type=float, default=5., help='application heartbeat interval (>= 1s)')
    parser.add_argument('--mqtt-ack-timeout', type=float, default=10., help='seconds without broker PUBACK before SIM fallback')
    parser.add_argument('--sim', action='store_true', help='enable real A7680C SMS/call fallback when MQTT is unconfirmed')
    parser.add_argument('--sim-phone', default=os.environ.get('SIM_PHONE', ''))
    parser.add_argument('--sim-port', default='/dev/serial0')
    parser.add_argument('--sim-baud', type=int, default=os.environ.get('SIM_BAUD', '115200'))


def make_alert_options(args, parser):
    if (args.leds or args.active_low) and not args.gpio:
        parser.error('--leds/--active-low require --gpio')
    if args.sim and not re.fullmatch(r'\+[1-9][0-9]{7,14}', args.sim_phone):
        parser.error('--sim requires --sim-phone in international format, e.g. +84...')
    if args.sim_baud <= 0 or not 1 <= args.mqtt_port <= 65535:
        parser.error('SIM baud must be positive; MQTT port must be 1..65535')
    if not (1 <= args.heartbeat_sec < float('inf')) or not (0 < args.mqtt_ack_timeout <= 180):
        parser.error('heartbeat must be finite and >= 1s; MQTT ack timeout must be 0..180s (exclusive of zero)')
    return dict(gpio=args.gpio, leds=args.leds, active_low=args.active_low,
                mqtt=args.mqtt, broker=args.broker, mqtt_port=args.mqtt_port,
                device_id=args.device_id, sim_phone=args.sim_phone if args.sim else '',
                sim_port=args.sim_port, sim_baud=args.sim_baud,
                heartbeat_sec=args.heartbeat_sec, ack_timeout=args.mqtt_ack_timeout)


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s: %(message)s')
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", help="đường dẫn .h5 hoặc person_N/trial_id (bỏ trống nếu dùng --radar)")
    parser.add_argument("--radar", action="store_true", help="nguồn là radar XM125 thật (xm125.py) thay vì phát lại .h5")
    parser.add_argument("--port", default=None, help="cổng UART của radar (mặc định theo xm125.py)")
    parser.add_argument("--mock", action="store_true", help="với --radar: dùng radar giả của exptool (thử không cần phần cứng)")
    parser.add_argument("--record", default=None, help="TÊN bản ghi: tạo thư mục recordings/<tên>/ chứa <tên>.npy (frame thô), <tên>.csv (P(fall) từng window), <tên>.png")
    parser.add_argument("--checkpoint", default=str(DEFAULT_CKPT))
    parser.add_argument("--realtime", action="store_true", help="phát đúng nhịp 10 Hz")
    parser.add_argument("--multiprocess", action="store_true", help="3 process (core 0 thu+FFT, core 1 model, core 2 báo động)")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--consecutive", type=int, default=None)
    parser.add_argument("--cooldown", type=float, default=None, help="khoảng chờ sau cảnh báo, theo giây; mặc định đọc policy đi kèm model")
    parser.add_argument("--policy", default=None, help="JSON policy gắn với checkpoint; mặc định tìm file .policy.json cùng tên model")
    parser.add_argument("--stride", type=int, default=STRIDE, help="bước trượt window (số frame, 10 Hz): 5 = 0.5 s, nhịp triển khai; N tính theo số window")
    add_alert_arguments(parser)
    args = parser.parse_args()
    alert_options = make_alert_options(args, parser)
    if (args.gpio or args.mqtt or args.sim) and not args.multiprocess:
        parser.error('--gpio/--mqtt/--sim require --multiprocess (core 2)')
    policy = load_runtime_policy(args.checkpoint, args.policy)
    if Path(args.checkpoint).resolve() == DEFAULT_CKPT.resolve() and policy is None:
        parser.error("model final mặc định cần file .policy.json đi kèm; sao chép cả model và policy")
    validate_policy_timing(policy, args.stride, WINDOW_SIZE, FRAME_RATE)
    try:
        AlarmConfig(.5 if args.threshold is None else args.threshold,
                    2 if args.consecutive is None else args.consecutive,
                    cooldown_sec=0. if args.cooldown is None else args.cooldown)
    except ValueError as exc:
        parser.error(str(exc))
    if args.radar:
        from .sensor.xm125 import DEFAULT_PORT, Xm125Source
        if args.sim and Path(args.port or DEFAULT_PORT).resolve() == Path(args.sim_port).resolve():
            parser.error('radar and SIM cannot own the same serial port')
        factory, drop = functools.partial(Xm125Source, args.port or DEFAULT_PORT, args.mock), True
    elif args.target:
        factory, drop = functools.partial(FileSource, resolve_h5(args.target), args.realtime), args.realtime
    else:
        parser.error("cần target (.h5) hoặc --radar")
    if args.record:
        name = args.record
        if Path(name).name != name or name in (".", ".."):
            parser.error("--record chỉ nhận TÊN (không chứa dấu gạch chéo), bản ghi nằm ở recordings/<tên>/")
        folder = RECORDINGS / name
        if folder.exists() and any(folder.iterdir()):
            parser.error(f"đã có bản ghi '{name}' ({folder}); chọn tên khác để không ghi đè")
        folder.mkdir(parents=True, exist_ok=True)
        factory = functools.partial(Recorder, factory, folder / f"{name}.npy")
    if args.multiprocess:
        rows = run_multiprocess(factory, args.checkpoint, args.threshold, args.consecutive, drop_when_full=drop,
                               stride=args.stride, cooldown_sec=args.cooldown, policy_path=args.policy,
                               alert_options=alert_options)
    else:
        from .model.inference import FallClassifier
        clf = FallClassifier(args.checkpoint)
        settings = resolve_runtime_settings(args.checkpoint, clf.threshold, clf.consecutive,
                                             stride_frames=args.stride, window_frames=WINDOW_SIZE,
                                             frame_rate_hz=FRAME_RATE, threshold=args.threshold, consecutive=args.consecutive,
                                             cooldown_sec=args.cooldown, policy_path=args.policy)
        print(f"[policy] {settings}, stride={args.stride / FRAME_RATE:g}s", flush=True)
        source = factory()
        try:
            rows = run(source, clf, settings['threshold'], settings['consecutive'], stride=args.stride,
                       cooldown_sec=settings['cooldown_sec'])
        finally:
            if hasattr(source, "close"):
                source.close()
    if args.record:
        with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["window", "end_sec", "prob", "fired", "ms_img", "ms_model"])
            writer.writerows(rows)
        plot_threshold = args.threshold if args.threshold is not None else (policy['threshold'] if policy else None)
        save_plot(folder / f"{name}.npy", folder / f"{name}.png", plot_threshold, args.checkpoint)


if __name__ == "__main__":
    main()
