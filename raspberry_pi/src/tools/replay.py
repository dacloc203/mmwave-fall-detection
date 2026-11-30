"""
Kiểm tra dsp.py + spectrogram.py so với ảnh .npy lúc train (CHỈ chạy trên PC: cần ai/data/processed; không cần model):
  python -m src.tools.replay person_2/fall_standing_forward_001
  python -m src.tools.replay --all
Stride đọc từ start_frame của dataset, không đổi stride 0.5 s mặc định trên Pi.
Chạy suy luận: dùng main.py.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
from pathlib import Path
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.tools"

import numpy as np
import pandas as pd

from ..model.spectrogram import OnlineSpectrogram
from ..sensor.sources import DEV_RAW, load_iq_frames, resolve_h5

PROCESSED = DEV_RAW.parent / "processed"   # ảnh .npy lúc train (chỉ có trên PC)


def verify(target: str, processed: Path = PROCESSED, windows: pd.DataFrame = None) -> tuple:
    """So ảnh online với .npy lúc train cho từng window. Trả (số window, sai lệch lớn nhất)."""
    if windows is None:
        windows = pd.read_csv(processed / "windows.csv")
    person, trial = target.split("/", 1)
    rows = windows[(windows["person_id"].astype(str) == person.removeprefix("person_")) &
                   (windows["trial_id"] == trial)].sort_values("start_frame")
    if len(rows) < 2:
        raise ValueError(f"{target}: cần ít nhất 2 window để xác định stride")
    steps = np.diff(rows["start_frame"].to_numpy())
    if len(set(steps)) != 1 or steps[0] <= 0 or rows.iloc[0]["start_frame"] != 0:
        raise ValueError(f"{target}: lưới start_frame không đều hoặc không bắt đầu tại frame 0")
    dsp, k, worst = OnlineSpectrogram(stride=int(steps[0])), 0, 0.0
    for frame in load_iq_frames(str(resolve_h5(target))):
        image = dsp.push(frame)
        if image is not None:
            if k >= len(rows):
                raise ValueError(f"{target}: DSP tạo nhiều window hơn windows.csv")
            ref = np.load(processed / rows.iloc[k]["npy_path"])
            worst, k = max(worst, float(np.abs(ref - image).max())), k + 1
    if k != len(rows):
        raise ValueError(f"{target}: DSP tạo {k} window, windows.csv có {len(rows)}")
    return k, worst


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--processed", type=Path, default=PROCESSED,
                        help="Thư mục dataset cần so ảnh (đọc stride từ windows.csv)")
    args = parser.parse_args()
    w = pd.read_csv(args.processed / "windows.csv")
    if args.all:
        targets = sorted({f"person_{p}/{t}" for p, t in zip(w["person_id"], w["trial_id"])})
    else:
        if not args.target:
            parser.error("cần target person_N/trial_id hoặc --all")
        targets = [args.target]
    worst_all, n_win = 0.0, 0
    for t in targets:
        n, worst = verify(t, args.processed, w)
        n_win, worst_all = n_win + n, max(worst_all, worst)
        if worst > 0:
            print(f"LỆCH: {t} sai lệch {worst:.2e}")
    print(f"{len(targets)} trial, {n_win} window, sai lệch lớn nhất = {worst_all:.2e}")


if __name__ == "__main__":
    main()
