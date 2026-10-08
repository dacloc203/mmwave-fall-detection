"""
Kiểm tra dsp.py + spectrogram.py so với ảnh .npy lúc train (CHỈ chạy trên PC: cần ai/data/processed; không cần model):
  python replay.py person_2/fall_standing_forward_001        # 1 trial
  python replay.py --all                                     # mọi trial trong windows.csv
Chạy suy luận: dùng main.py.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from spectrogram import OnlineSpectrogram
from sources import DEV_RAW, load_iq_frames, resolve_h5

PROCESSED = DEV_RAW.parent / "processed"   # ảnh .npy lúc train (chỉ có trên PC)


def verify(target: str) -> tuple:
    """So ảnh online với .npy lúc train cho từng window. Trả (số window, sai lệch lớn nhất)."""
    dsp, k, worst = OnlineSpectrogram(), 0, 0.0
    for frame in load_iq_frames(str(resolve_h5(target))):
        image = dsp.push(frame)
        if image is not None:
            ref = np.load(next((PROCESSED / target).glob(f"*_spec_{k:04d}.npy")))
            worst, k = max(worst, float(np.abs(ref - image).max())), k + 1
    return k, worst


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if args.all:
        w = pd.read_csv(PROCESSED / "windows.csv")
        targets = sorted({f"person_{p}/{t}" for p, t in zip(w["person_id"], w["trial_id"])})
    else:
        targets = [args.target]
    worst_all, n_win = 0.0, 0
    for t in targets:
        n, worst = verify(t)
        n_win, worst_all = n_win + n, max(worst_all, worst)
        if worst > 0:
            print(f"LỆCH: {t} sai lệch {worst:.2e}")
    print(f"{len(targets)} trial, {n_win} window, sai lệch lớn nhất = {worst_all:.2e}")


if __name__ == "__main__":
    main()
