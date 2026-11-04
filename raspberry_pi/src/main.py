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
import multiprocessing as mp
import queue
import time
from pathlib import Path

from alert_manager import FallAlarm
from dsp import FRAME_RATE
from spectrogram import STRIDE, WINDOW_SIZE, OnlineSpectrogram
from sources import PI_ROOT, RECORDINGS, FileSource, Recorder, resolve_h5

DEFAULT_CKPT = PI_ROOT / "models" / "mobilenet_v2_radar.pt"
SENSOR_QUEUE_SIZE = 100   # tự chọn: 10 s cột Doppler (10 Hz) để chịu được lúc model nạp hoặc suy luận chậm


def save_plot(npy_path, png_path, threshold, checkpoint):
    """Vẽ <tên>.png cho bản ghi; matplotlib là tùy chọn (thiếu thì bỏ qua, bản ghi vẫn đủ .npy/.csv)."""
    if not npy_path.exists():
        return
    try:
        if threshold is None:
            import torch
            threshold = torch.load(checkpoint, map_location="cpu", weights_only=False).get("threshold", 0.5)
        from plot_recording import plot_recording
        plot_recording(npy_path, png_path, threshold)
    except ImportError as exc:
        print(f"[plot] bỏ qua vẽ hình ({exc}); vẽ sau bằng: python plot_recording.py {npy_path.stem}", flush=True)


def print_row(row):
    k, end_sec, prob, fired, ms_dsp, ms_model = row
    print(f"window {k}  end t={end_sec:5.1f}s  P(fall)={prob:.3f}  dsp={ms_dsp:.1f}ms  "
          f"model={ms_model:.0f}ms" + ("   >>> BÁO ĐỘNG NGÃ" if fired else ""), flush=True)


def run(source, classifier, threshold: float, consecutive: int, on_alarm=None, stride: int = STRIDE):
    """1 process: chạy hết nguồn; trả list (window, kết thúc_giây, P(fall), báo_động, ms_dsp, ms_model). Gọi on_alarm(end_sec) khi báo động."""
    dsp, alarm, rows = OnlineSpectrogram(WINDOW_SIZE, stride), FallAlarm(threshold, consecutive), []
    for i, frame in enumerate(source):
        t0 = time.perf_counter()
        image = dsp.push(frame)
        if image is None:
            continue
        t1 = time.perf_counter()
        prob = classifier.predict(image)
        t2 = time.perf_counter()
        fired = alarm.update(prob)
        end_sec = (i + 1) / FRAME_RATE
        rows.append((len(rows), end_sec, prob, fired, (t1 - t0) * 1000, (t2 - t1) * 1000))
        print_row(rows[-1])
        if fired and on_alarm:
            on_alarm(end_sec)
    return rows


def run_multiprocess(source_factory, checkpoint, threshold=None, consecutive=None, drop_when_full=False,
                     watchdog_sec=None, cores=(0, 1, 2), stride=STRIDE):
    """3 process nối bằng Queue (workers.py). Trả list như run(); ms_dsp = thời gian gom window + tạo ảnh (core 1)."""
    import workers
    ctx = mp.get_context("spawn")          # cùng hành vi trên Windows và Linux, tránh fork cùng PyTorch
    sensor_q, result_q, report_q = ctx.Queue(SENSOR_QUEUE_SIZE), ctx.Queue(), ctx.Queue()
    stop = ctx.Event()
    procs = [
        ctx.Process(target=workers.sensor_worker, args=(source_factory, sensor_q, stop, cores[0], drop_when_full), name="sensor"),
        ctx.Process(target=workers.inference_worker, args=(str(checkpoint), sensor_q, result_q, cores[1], threshold, consecutive, stride), name="inference"),
        ctx.Process(target=workers.alert_worker, args=(result_q, report_q, cores[2], watchdog_sec), name="alert"),
    ]
    rows = []
    for p in procs:
        p.start()
    try:
        while True:
            try:
                msg = report_q.get(timeout=1.0)
            except queue.Empty:
                dead = [p.name for p in procs if p.exitcode not in (None, 0)]
                if dead:
                    raise RuntimeError(f"process {dead} đã dừng bất thường")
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
    except KeyboardInterrupt:
        print("[main] Ctrl+C: dừng các process", flush=True)
    finally:
        stop.set()
        for p in procs:
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()
    return rows


def main():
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
    parser.add_argument("--stride", type=int, default=STRIDE, help="bước trượt window (số frame, 10 Hz): 5 = 0.5 s (mặc định, khớp dataset); N của luật báo động tính theo số window")
    args = parser.parse_args()
    if args.radar:
        from xm125 import DEFAULT_PORT, Xm125Source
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
        rows = run_multiprocess(factory, args.checkpoint, args.threshold, args.consecutive, drop_when_full=drop, stride=args.stride)
    else:
        from inference import FallClassifier
        clf = FallClassifier(args.checkpoint)
        source = factory()
        try:
            rows = run(source, clf, clf.threshold if args.threshold is None else args.threshold,
                       args.consecutive or clf.consecutive, stride=args.stride)
        finally:
            if hasattr(source, "close"):
                source.close()
    if args.record:
        with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["window", "end_sec", "prob", "fired", "ms_img", "ms_model"])
            writer.writerows(rows)
        save_plot(folder / f"{name}.npy", folder / f"{name}.png", args.threshold, args.checkpoint)


if __name__ == "__main__":
    main()
