"""
Vẽ 1 bản ghi: phổ micro-Doppler (trục vận tốc m/s thật) + P(fall) từng window + các lần báo động.
main.py --record tự gọi sau khi ghi (cần matplotlib, tùy chọn); vẽ lại bản ghi cũ:
  python plot_recording.py thu1 [--threshold 0.6]
Bản ghi nằm ở raspberry_pi/recordings/<tên>/<tên>.npy (+ .csv do main.py ghi) -> ghi ra <tên>.png cùng thư mục.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import csv
from pathlib import Path
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.tools"

import numpy as np

from .. import config
from ..sensor.dsp import FRAME_RATE, ColumnExtractor, velocity_axis
from ..sensor.sources import RECORDINGS
from ..model.spectrogram import WINDOW_SIZE

CHUNK_SEC = 50   # ~50 s một cặp ô (phổ + P) xếp dọc để đọc được bản ghi dài (chia đều, không để đoạn lẻ)


def plot_recording(npy_path: Path, png_path: Path, threshold: float = None):
    if threshold is None:
        threshold = config.FALL_THRESHOLD if config.FALL_THRESHOLD is not None else 0.6
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    frames = np.load(npy_path)
    extractor = ColumnExtractor()
    db = np.stack([extractor.column(f) for f in frames], axis=1)          # (64 bin vận tốc, n frame)
    t_end = len(frames) / FRAME_RATE
    v = velocity_axis()
    half = (v[1] - v[0]) / 2
    vmin, vmax = np.percentile(db, [1, 99])

    csv_path = npy_path.with_suffix(".csv")
    rows = []
    if csv_path.exists():
        with open(csv_path, newline="", encoding="utf-8") as f:
            rows = [(float(r["end_sec"]), float(r["prob"]), r["fired"] == "True") for r in csv.DictReader(f)]

    n_chunks = max(1, round(t_end / CHUNK_SEC))
    chunk = t_end / n_chunks
    fig, axes = plt.subplots(2 * n_chunks, 1, figsize=(15, 5.2 * n_chunks),
                             gridspec_kw={"height_ratios": [3, 1.3] * n_chunks})
    axes = np.atleast_1d(axes)
    for c in range(n_chunks):
        t0, t1 = c * chunk, (c + 1) * chunk
        a_spec, a_prob = axes[2 * c], axes[2 * c + 1]
        i0, i1 = int(t0 * FRAME_RATE), int(t1 * FRAME_RATE)
        a_spec.imshow(db[:, i0:i1], origin="lower", aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax,
                      extent=[t0, t1, v[0] - half, v[-1] + half])
        a_spec.set_ylabel("velocity (m/s)\n+ = away, - = toward radar")
        a_spec.set_xlim(t0, t1)
        a_spec.set_title(f"{npy_path.stem}  {t0:.0f}-{t1:.0f} s   (spectrogram of all frames, dB, clip 1-99%)")
        if rows:
            ts, ps, fired = zip(*rows)
            a_prob.step(ts, ps, where="post", color="C0")
            a_prob.axhline(threshold, ls="--", c="r", lw=1)
            for t, f in zip(ts, fired):
                if f:
                    a_prob.axvline(t, c="r", lw=2)
                    a_spec.axvline(t, c="r", lw=1, alpha=.6)
            a_prob.set_ylabel(f"P(fall)\n(dashed = {threshold:g})")
        a_prob.set_ylim(0, 1)
        a_prob.set_xlim(t0, t1)
        a_prob.set_xlabel(f"time (s); P(fall) is drawn from the window END time (window = {WINDOW_SIZE / FRAME_RATE:.1f} s); red = alarm")
        a_prob.set_xticks(np.arange(np.ceil(t0 / 2) * 2, t1 + 0.1, 2))
        a_prob.grid(alpha=.3)
    plt.tight_layout()
    plt.savefig(png_path, dpi=75)
    plt.close(fig)
    print(f"[plot] {png_path}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name", help="tên bản ghi (thư mục trong recordings/)")
    parser.add_argument("--threshold", type=float, default=None,
                        help="Ngưỡng vẽ đường đứt (mặc định theo config.FALL_THRESHOLD)")
    args = parser.parse_args()
    folder = RECORDINGS / args.name
    plot_recording(folder / f"{args.name}.npy", folder / f"{args.name}.png", args.threshold)


if __name__ == "__main__":
    main()
