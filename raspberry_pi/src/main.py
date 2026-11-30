"""
Điểm vào duy nhất của runtime trên Pi (thay code_IOT/main.py). Cấu hình ở src/config.py.

  core 0  sensor/    radar XM125 -> cột Doppler           (workers.sensor_worker)
  core 1  model/     cửa sổ 6.4 s -> MobileNetV2 -> P(fall) (workers.inference_worker)
  core 2  alert/     luật báo ngã + thread actuator (GPIO) + thread network (MQTT/Wi-Fi/SIM)
  main    bàn phím (--keyboard), ghi bản ghi recordings/, in kết quả từng cửa sổ

Chạy thật (SIMULATION_MODE=False): radar + model + relay/nút/PWR_EN_SIM + MQTT + SIM theo SIM_MODE
  python -m src.main --keyboard                 # q+Enter thoát (lưu bản ghi), s = tắt còi/ACK
  python -m src.main --keyboard --mock          # radar giả của exptool, không cần XM125
  python -m src.main --record thu6 / --no-record
  python -m src.main --console                  # không mở GPIO/MQTT/SIM (chỉ in ra màn hình)
Mô phỏng (SIMULATION_MODE=True): chỉ core 2, ngã bằng phím f; relay/MQTT/SIM vẫn THẬT.
  python -m src.main --keyboard                 # f/s/w/r/q + Enter
Phát lại (không mở GPIO/MQTT/SIM trừ khi thêm --gpio/--mqtt):
  python -m src.main thu2 --multiprocess        # bản ghi recordings/thu2/thu2.npy
  python -m src.main person_2/fall_standing_forward_001 --realtime
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import csv
from datetime import datetime
import functools
import json
import logging
import multiprocessing as mp
import queue
import signal
import threading
import time
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "src"

from . import config
from .alert.manager import FallAlarm, NETWORK_STOP_SEC
from .alert.alarm_rules import AlarmConfig
from .sensor.dsp import FRAME_RATE
from .model.spectrogram import STRIDE, WINDOW_SIZE, OnlineSpectrogram
from .sensor.sources import PI_ROOT, FileSource, Recorder, resolve_h5
from .model.runtime_policy import load_runtime_policy, validate_policy_timing, resolve_runtime_settings

FINAL_CKPT = PI_ROOT / "models" / "mobilenet_v2_radar_final.pt"   # bắt buộc đi kèm .policy.json
DEFAULT_CKPT = Path(config.MODEL_PATH) if Path(config.MODEL_PATH).is_absolute() else PI_ROOT / config.MODEL_PATH
SENSOR_QUEUE_SIZE = 100   # tự chọn: 10 s cột Doppler (10 Hz) để chịu được lúc model nạp hoặc suy luận chậm
ALERT_JOIN_SEC = NETWORK_STOP_SEC + 25   # core 2 dừng PPP/SIM trước khi hạ PWR_EN_SIM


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


def save_recording(folder, name, rows, started, threshold, checkpoint, info):
    """Ghi <tên>.csv (P(fall) từng cửa sổ), <tên>.json (tóm tắt phiên), <tên>.png.
    <tên>.npy (frame I/Q thô) do Recorder ghi trong process core 0 khi radar đóng."""
    npy_path = folder / f"{name}.npy"
    if not npy_path.exists() and not rows:
        if not any(folder.iterdir()):
            folder.rmdir()
        print(f"[record] không nhận được frame radar nào; không tạo bản ghi {name}", flush=True)
        return
    with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["window", "end_sec", "prob", "fired", "ms_img", "ms_model"])
        writer.writerows(rows)
    frames = int(np.load(npy_path, mmap_mode="r").shape[0]) if npy_path.exists() else 0
    meta = dict(info, name=name, started=started.isoformat(timespec="seconds"),
                ended=datetime.now().isoformat(timespec="seconds"), frames=frames,
                duration_sec=round(frames / FRAME_RATE, 1), windows=len(rows), fall_threshold=threshold,
                alarms=[dict(end_sec=round(r[1], 2), prob=round(r[2], 4)) for r in rows if r[3]])
    with open(folder / f"{name}.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"[record] {frames} frame ({meta['duration_sec']} s), {len(rows)} cửa sổ, "
          f"{len(meta['alarms'])} lần báo ngã -> {folder}", flush=True)
    save_plot(npy_path, folder / f"{name}.png", threshold, checkpoint)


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
                     alert_options=None, keyboard=None, print_windows=True):
    """3 process nối bằng Queue (workers.py). Trả list như run(); ms_dsp = thời gian gom window + tạo ảnh (core 1).
    keyboard: KeyboardSimulation (đọc ở main process); q dừng mọi process, lệnh khác gửi core 2 qua control_q.
    print_windows=False (chạy radar): không in từng cửa sổ (đã có trong .csv), chỉ log khi báo ngã."""
    from . import workers
    from .alert.keyboard import forward
    ctx = mp.get_context("spawn")          # cùng hành vi trên Windows và Linux, tránh fork cùng PyTorch
    sensor_q, result_q, report_q, control_q = ctx.Queue(SENSOR_QUEUE_SIZE), ctx.Queue(), ctx.Queue(), ctx.Queue()
    stop = ctx.Event()
    procs = [
        ctx.Process(target=workers.sensor_worker, args=(source_factory, sensor_q, stop, cores[0], drop_when_full, result_q), name="sensor"),
        ctx.Process(target=workers.inference_worker, args=(str(checkpoint), sensor_q, result_q, cores[1], threshold, consecutive, stride, cooldown_sec, policy_path, stop), name="inference"),
        ctx.Process(target=workers.alert_worker, args=(result_q, report_q, cores[2], watchdog_sec, alert_options, stop, control_q), name="alert"),
    ]
    post = lambda command, acknowledge=False: control_q.put((command, acknowledge))
    rows = []
    started = []
    try:
        for p in procs:
            p.start()
            started.append(p)
        while True:
            if keyboard is not None:
                action = keyboard.poll()
                if action == "quit":
                    print("[main] q: dừng các process (lưu bản ghi nếu đang ghi)", flush=True)
                    break
                forward(action, post)
            try:
                msg = report_q.get(timeout=0.1 if keyboard is not None and keyboard.enabled else 1.0)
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
                if print_windows:
                    print_row(rows[-1])
                elif rows[-1][3]:
                    _, end_sec, prob, *_ = rows[-1]
                    logging.warning("BÁO ĐỘNG NGÃ: P(fall)=%.3f tại t=%.1fs (cửa sổ %d)", prob, end_sec, rows[-1][0])
            elif msg[0] == "gap":
                print(f"[main] MẤT {msg[1]} cột, window bắt đầu lại", flush=True)
            elif msg[0] == "fault":
                print(f"[main] WATCHDOG: không có window nào trong {msg[1]:.0f}s", flush=True)
            elif msg[0] == "error":
                raise RuntimeError(msg[1])
    except KeyboardInterrupt:
        print("[main] Ctrl+C/SIGTERM: dừng các process", flush=True)
    finally:
        stop.set()

        def drain():
            # Đọc tiếp report_q trong lúc chờ: process con chỉ thoát khi queue đã xả hết,
            # và các cửa sổ vừa tính xong lúc nhấn q vẫn được ghi vào bản ghi.
            while True:
                try:
                    msg = report_q.get_nowait()
                except (queue.Empty, OSError, ValueError):
                    return
                if msg[0] == "window":
                    rows.append(msg[1:])
                elif msg[0] == "error":
                    print(f"[main] lỗi khi dừng: {msg[1]}", flush=True)

        for p in started:
            deadline = time.monotonic() + (ALERT_JOIN_SEC if p.name == "alert" else 20)
            while p.is_alive() and time.monotonic() < deadline:
                drain()
                p.join(timeout=0.2)
            if p.is_alive():
                print(f"[main] process {p.name} chưa dừng: terminate", flush=True)
                p.terminate()
                p.join(timeout=2)
        drain()
        for q in (sensor_q, result_q, report_q, control_q):
            q.close()
            q.join_thread()
    return rows


def add_alert_arguments(parser):
    """Tùy chọn core 2 dùng chung cho pipeline thật, mô phỏng và phát lại."""
    parser.add_argument('--gpio', action='store_true', help='phát lại: bật relay/nút/PWR_EN_SIM (chạy thật luôn bật)')
    parser.add_argument('--leds', action='store_true', help='bật LED trạng thái (LED_*_PIN trong config.py)')
    parser.add_argument('--active-low', action='store_true', default=config.RELAY_ACTIVE_LOW, help='relay kích mức thấp')
    parser.add_argument('--mqtt', action='store_true', help='phát lại: bật MQTT/bridge (chạy thật luôn bật)')
    parser.add_argument('--console', action='store_true', help='chạy thật nhưng KHÔNG mở GPIO/MQTT/SIM')
    parser.add_argument('--broker', default=config.BROKER)
    parser.add_argument('--mqtt-port', type=int, default=config.PORT)
    parser.add_argument('--device-id', default=config.DEVICE_ID)
    parser.add_argument('--heartbeat-sec', type=float, default=config.HEARTBEAT_SECONDS, help='heartbeat (>= 1s)')
    parser.add_argument('--mqtt-ack-timeout', type=float, default=config.MQTT_ACK_TIMEOUT,
                        help='giây chờ PUBACK của bản tin ngã trước khi log cảnh báo')


def make_alert_options(args, parser, live=False):
    """live=True (radar/mô phỏng): GPIO + MQTT + Wi-Fi/SIM theo config, trừ khi --console."""
    full = live and not args.console
    gpio = args.gpio or full
    if args.leds and not gpio:
        parser.error('--leds cần GPIO (--gpio, hoặc chạy thật không có --console)')
    if args.leds and (config.LED_RED_PIN is None or config.LED_GREEN_PIN is None):
        parser.error('--leds cần LED_RED_PIN và LED_GREEN_PIN trong src/config.py')
    if full:
        from .alert.network import validate_sim_config
        try:
            validate_sim_config()
        except ValueError as exc:
            parser.error(f'src/config.py: {exc}')
    if not 1 <= args.mqtt_port <= 65535:
        parser.error('MQTT port must be 1..65535')
    if not (1 <= args.heartbeat_sec < float('inf')) or not (0 < args.mqtt_ack_timeout <= 180):
        parser.error('heartbeat must be finite and >= 1s; MQTT ack timeout must be 0..180s (exclusive of zero)')
    return dict(gpio=gpio, leds=args.leds, active_low=args.active_low,
                mqtt=args.mqtt or full, sim=full, broker=args.broker, mqtt_port=args.mqtt_port,
                device_id=args.device_id, heartbeat_sec=args.heartbeat_sec, ack_timeout=args.mqtt_ack_timeout)


def run_simulation(options, keyboard_enabled):
    """SIMULATION_MODE: chỉ core 2 trong process này; f/s/w/r/q + Enter. Relay/MQTT/SIM THẬT."""
    from .alert.keyboard import KeyboardSimulation, forward
    from .workers import make_alert_manager
    manager = make_alert_manager(options, watchdog_sec=None, allow_simulated_falls=True)
    keyboard = KeyboardSimulation(keyboard_enabled, simulation_mode=True)
    reports = queue.Queue()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    def read_keys():
        while not stop.is_set():
            action = keyboard.poll()
            if action == "quit":
                stop.set()
            else:
                forward(action, manager.post_command)
            stop.wait(0.05)

    if keyboard_enabled:
        threading.Thread(target=read_keys, name="keyboard", daemon=True).start()
    from .workers import describe_alert_options
    logging.info("Chế độ MÔ PHỎNG (không radar/model). %s", describe_alert_options(options))
    if keyboard_enabled:
        logging.info("Phím + Enter: f=ngã, s=tắt còi/ACK, w=giả mất Wi-Fi, r=Wi-Fi thật, q=thoát. "
                     "f/w chỉ dùng trong mô phỏng.")
    try:
        manager.run(queue.Queue(), reports, stop)
    except KeyboardInterrupt:
        pass
    errors = [m[1] for m in list(reports.queue) if m[0] == 'error']
    if errors:
        raise RuntimeError('; '.join(errors))


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s [main]: %(message)s')
    parser = argparse.ArgumentParser(description="Phát hiện té ngã: radar XM125 + MobileNetV2 + IoT (cấu hình src/config.py)")
    parser.add_argument("target", nargs="?", help="phát lại: .h5/.npy, person_N/trial_id hoặc tên bản ghi; bỏ trống = radar")
    parser.add_argument("--radar", action="store_true", help="dùng radar (mặc định khi không có target; giữ cho tương thích)")
    parser.add_argument("--port", default=config.RADAR_PORT, help="cổng UART của radar")
    parser.add_argument("--mock", action="store_true", help="radar giả của exptool (thử không cần phần cứng)")
    parser.add_argument("--keyboard", action="store_true", help="đọc phím + Enter: q thoát, s tắt còi/ACK (f/w khi mô phỏng)")
    parser.add_argument("--record", default=None, metavar="TÊN", help="tên bản ghi trong recordings/ (radar: mặc định = giờ bắt đầu)")
    parser.add_argument("--no-record", action="store_true", help="radar: không ghi tín hiệu")
    parser.add_argument("--checkpoint", default=str(DEFAULT_CKPT))
    parser.add_argument("--realtime", action="store_true", help="phát lại đúng nhịp 10 Hz")
    parser.add_argument("--multiprocess", action="store_true", help="3 process (core 0 thu+FFT, core 1 model, core 2 báo động); radar luôn dùng")
    parser.add_argument("--threshold", type=float, default=config.FALL_THRESHOLD)
    parser.add_argument("--consecutive", type=int, default=config.CONFIRM_WINDOWS)
    parser.add_argument("--cooldown", type=float, default=config.COOLDOWN_SECONDS, help="khoảng chờ sau cảnh báo, giây")
    parser.add_argument("--policy", default=None, help="JSON policy gắn với checkpoint; mặc định tìm file .policy.json cùng tên model")
    parser.add_argument("--stride", type=int, default=STRIDE, help="bước trượt window (số frame, 10 Hz): 5 = 0.5 s")
    add_alert_arguments(parser)
    args = parser.parse_args()

    live_radar = args.target is None and (args.radar or args.mock or not config.SIMULATION_MODE)
    if args.target is None and not live_radar:
        # SIMULATION_MODE: không radar/model, chỉ core 2.
        run_simulation(make_alert_options(args, parser, live=True), args.keyboard)
        return
    if args.target is not None and (args.radar or args.mock):
        parser.error("chọn MỘT nguồn: target (phát lại) hoặc --radar/--mock")
    alert_options = make_alert_options(args, parser, live=live_radar)
    if (alert_options['gpio'] or alert_options['mqtt']) and not (args.multiprocess or live_radar):
        parser.error('--gpio/--mqtt khi phát lại cần --multiprocess (core 2)')
    policy = load_runtime_policy(args.checkpoint, args.policy)
    if Path(args.checkpoint).resolve() == FINAL_CKPT.resolve() and policy is None:
        parser.error("model final cần file .policy.json đi kèm; sao chép cả model và policy")
    if not Path(args.checkpoint).is_file():
        parser.error(f"không thấy model {args.checkpoint} (MODEL_PATH trong src/config.py)")
    validate_policy_timing(policy, args.stride, WINDOW_SIZE, FRAME_RATE)
    try:
        AlarmConfig(.5 if args.threshold is None else args.threshold,
                    2 if args.consecutive is None else args.consecutive,
                    cooldown_sec=0. if args.cooldown is None else args.cooldown)
    except ValueError as exc:
        parser.error(str(exc))
    if live_radar:
        from .sensor.xm125 import Xm125Source
        if alert_options['sim'] and not args.mock and Path(args.port).resolve() == Path(config.SIM_PORT).resolve():
            parser.error('radar và modem SIM không được dùng chung một cổng UART')
        factory, drop = functools.partial(Xm125Source, args.port, args.mock, persistent=True), True
        args.multiprocess = True
    else:
        factory, drop = functools.partial(FileSource, resolve_h5(args.target), args.realtime), args.realtime

    name = args.record
    if name is None and live_radar and config.RECORD_ENABLED and not args.no_record:
        name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    folder = None
    if name:
        if Path(name).name != name or name in (".", ".."):
            parser.error("--record chỉ nhận TÊN (không chứa dấu gạch chéo), bản ghi nằm ở recordings/<tên>/")
        folder = Path(config.RECORDINGS_DIR) / name
        if folder.exists() and any(folder.iterdir()):
            parser.error(f"đã có bản ghi '{name}' ({folder}); chọn tên khác để không ghi đè")
        folder.mkdir(parents=True, exist_ok=True)
        factory = functools.partial(Recorder, factory, folder / f"{name}.npy")
        print(f"[record] ghi tín hiệu radar; lưu vào {folder} khi thoát", flush=True)
    started = datetime.now()

    if live_radar:
        logging.info("Chế độ %s; model %s; ngưỡng %s, %s cửa sổ liên tiếp, cooldown %ss; bản ghi: %s.",
                     "RADAR GIẢ (--mock)" if args.mock else "RADAR THẬT " + args.port,
                     Path(args.checkpoint).name, args.threshold, args.consecutive, args.cooldown,
                     folder if folder is not None else "TẮT")
    keyboard = None
    if args.keyboard:
        from .alert.keyboard import KeyboardSimulation
        keyboard = KeyboardSimulation(True, simulation_mode=False)
        print("[main] Phím + Enter: s = tắt còi/ACK, r = Wi-Fi thật, q = thoát. f/w bị khóa khi chạy radar.", flush=True)
    if args.multiprocess:
        def terminate(*_):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, terminate)   # systemctl stop -> dừng êm như Ctrl+C
        rows = run_multiprocess(factory, args.checkpoint, args.threshold, args.consecutive, drop_when_full=drop,
                                watchdog_sec=config.WATCHDOG_SECONDS if live_radar else None,
                                stride=args.stride, cooldown_sec=args.cooldown, policy_path=args.policy,
                                alert_options=alert_options, keyboard=keyboard, print_windows=not live_radar)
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
    if folder is not None:
        threshold = args.threshold if args.threshold is not None else (policy['threshold'] if policy else None)
        save_recording(folder, name, rows, started, threshold, args.checkpoint,
                       info=dict(source="mock" if args.mock else (args.port if live_radar else str(args.target)),
                                 model=str(args.checkpoint), device_id=args.device_id,
                                 window_frames=WINDOW_SIZE, stride_frames=args.stride))


if __name__ == "__main__":
    main()
