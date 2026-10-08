"""
Vòng lặp chính: nguồn frame I/Q -> DSP online -> MobileNetV2 -> luật báo động.
Nguồn frame là bất kỳ iterable nào trả về frame complex (n_sweeps, n_bins): hiện có FileSource (phát lại .h5),
sau này thay bằng sensor_xm125 (radar thật) mà không đổi phần còn lại.

  python main.py person_2/fall_standing_forward_001            # phát nhanh
  python main.py person_2/fall_standing_forward_001 --realtime # đúng nhịp 10 Hz như radar thật
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import time
from pathlib import Path

from dsp_online import OnlineSpectrogram, sp
from inference import FallAlarm, FallClassifier

REPO = Path(__file__).resolve().parent.parent.parent
DEFAULT_CKPT = REPO / "ai" / "outputs" / "checkpoints" / "mobilenet_v2_radar.pt"


def resolve_h5(target: str) -> Path:
    path = Path(target)
    return path if path.suffix == ".h5" else REPO / "ai" / "data" / "raw" / f"{target}.h5"


class FileSource:
    """Phát lại .h5 từng frame; realtime=True chờ 1/FRAME_RATE giây mỗi frame như radar thật."""

    def __init__(self, h5_path: Path, realtime: bool = False):
        self.frames, self.realtime = sp.load_iq_frames(str(h5_path)), realtime

    def __iter__(self):
        start = time.perf_counter()
        for i, frame in enumerate(self.frames):
            if self.realtime:
                time.sleep(max(0.0, start + i / sp.FRAME_RATE - time.perf_counter()))
            yield frame


def run(source, classifier, threshold: float, consecutive: int, on_alarm=None):
    """Chạy hết nguồn; trả list (window, kết thúc_giây, P(fall), báo_động, ms_dsp, ms_model). Gọi on_alarm(end_sec) khi báo động."""
    dsp, alarm, rows = OnlineSpectrogram(), FallAlarm(threshold, consecutive), []
    for i, frame in enumerate(source):
        t0 = time.perf_counter()
        image = dsp.push(frame)
        if image is None:
            continue
        t1 = time.perf_counter()
        prob = classifier.predict(image)
        t2 = time.perf_counter()
        fired = alarm.update(prob)
        end_sec = (i + 1) / sp.FRAME_RATE
        rows.append((len(rows), end_sec, prob, fired, (t1 - t0) * 1000, (t2 - t1) * 1000))
        print(f"window {rows[-1][0]}  kết thúc t={end_sec:5.1f}s  P(fall)={prob:.3f}  dsp={rows[-1][4]:.1f}ms  "
              f"model={rows[-1][5]:.0f}ms" + ("   >>> BÁO ĐỘNG NGÃ" if fired else ""), flush=True)
        if fired and on_alarm:
            on_alarm(end_sec)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", help="đường dẫn .h5 hoặc person_N/trial_id")
    parser.add_argument("--checkpoint", default=str(DEFAULT_CKPT))
    parser.add_argument("--realtime", action="store_true", help="phát đúng nhịp 10 Hz")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--consecutive", type=int, default=None)
    args = parser.parse_args()
    clf = FallClassifier(args.checkpoint)
    run(FileSource(resolve_h5(args.target), args.realtime), clf,
        clf.threshold if args.threshold is None else args.threshold,
        args.consecutive or clf.consecutive)


if __name__ == "__main__":
    main()
