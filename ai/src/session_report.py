"""
Kiểm tra chất lượng một đợt thu: fall/trial cũ 12 s, non-fall mới liên tục 30 s.

Thời điểm động tác dùng CÙNG tiêu chí với window_selection.py (Power Burst Curve, ngưỡng min + 3% (max - min)),
nên "số window chứa động tác" và cờ "cần duyệt tay" ở đây khớp với bước chọn window.

Với mỗi trial:
  - frame: số frame, rớt frame
  - onset/peak/end: bắt đầu / đỉnh / kết thúc động tác (PBC), độ trễ phản xạ sau bíp
  - pre_cue_ratio: PBC lớn nhất trước bíp (0.5 s .. bíp) / PBC tại đỉnh động tác -> cao = không đứng yên
  - peak_db: độ nổi của động tác (dB vượt nền nhiễu của từng bin vận tốc)
  - dominant_slice: lát khoảng cách có công suất chuyển động lớn nhất quanh đỉnh (đa dạng vị trí?)
  - neg_fraction: tỉ lệ công suất ở vận tốc âm quanh đỉnh (âm = tiến lại gần radar; đa dạng hướng?)
  - windows_with_event: số window 6.4 s chứa trọn động tác (bước 1 s cho trial cũ/fall)
Non-fall 30 s: bước 3 s; phân tích liên tục, không tìm một sự kiện theo bíp.
Walking/ADL liên tục: tỉ lệ thời gian thấy chuyển động, tỉ lệ công suất theo lát khoảng cách.
Kèm cờ cảnh báo và ảnh tổng hợp mỗi loại hoạt động (outputs/figures/session_report/<person>/).
Các ngưỡng cờ (PRE_CUE_RATIO_WARN, MIN_PEAK_DB, SEEN_DB, MIN_SEEN_FRACTION) là tự chọn, chỉ để
nhắc người thu xem lại ảnh, không ảnh hưởng dữ liệu train.

Chạy:  python session_report.py --person 1
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding='utf-8')

import argparse
import json
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from signal_processing import (load_iq_frames, remove_dc, fft_per_frame, velocity_axis,
                               N_FFT, FRAME_RATE, WINDOW_SIZE, STRIDE)
from window_selection import power_burst_curve, detection_curve, select_event_windows, DC_HALF_WIDTH
from recording_policy import is_long_nonfall, trial_duration_sec, trial_stride_frames

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_ROOT = PROJECT_DIR / "data" / "raw"
FIG_ROOT = PROJECT_DIR / "outputs" / "figures" / "session_report"

VELOCITIES = velocity_axis()
MOVING_BINS = [i for i in range(N_FFT) if abs(i - N_FFT // 2) > DC_HALF_WIDTH]   # như PBC: bỏ ±0.11 m/s
AROUND_PEAK = int(1.5 * FRAME_RATE)     # đo vị trí/hướng trong ±1.5 s quanh đỉnh (tự chọn)

# Ngưỡng cờ cảnh báo (tự chọn, chỉ để nhắc xem lại ảnh)
PRE_CUE_RATIO_WARN = 0.5     # cử động trước bíp > 50% đỉnh động tác -> không đứng yên
MIN_PEAK_DB = 15.0           # động tác quá mờ
SEEN_DB = 10.0               # walking: frame "thấy người" khi có bin vượt nền nhiễu > 10 dB
MIN_SEEN_FRACTION = 0.6      # walking mất dấu nhiều


def load_trial(h5_path: Path):
    """Trả về (công suất từng lát (T,F,B), công suất cộng 3 lát (T,F), khoảng cách các lát (m))."""
    iq = load_iq_frames(str(h5_path))
    window = np.hamming(iq.shape[1])
    power = np.stack([fft_per_frame(remove_dc(frame), window, N_FFT) for frame in iq])   # (T, F, B)
    with h5py.File(h5_path, "r") as f:
        meta = json.loads(f["sessions/session_0/group_0/entry_0/metadata"][()])
        sub = json.loads(f["sessions/session_0/session_config"][()])["groups"][0]["1"]["subsweeps"][0]
    step_m = meta["base_step_length_m"]
    ranges = [round((sub["start_point"] + i * sub["step_length"]) * step_m, 2) for i in range(sub["num_points"])]
    return power, power.sum(axis=2), ranges


def excess_db(power_2d: np.ndarray) -> np.ndarray:
    """dB vượt nền nhiễu (trung vị theo thời gian) của từng bin vận tốc, (T, F)."""
    db = 10 * np.log10(power_2d + 1e-12)
    return np.clip(db - np.median(db, axis=0, keepdims=True), 0, None)


def analyse_event_trial(power, summed, ranges, cue_sec, stride=STRIDE):
    n = len(summed)
    cue = int(round(cue_sec * FRAME_RATE))
    starts = list(range(0, n - WINDOW_SIZE + 1, stride))
    curve, threshold = detection_curve(power_burst_curve(summed), cue, "pbc")
    _, reasons, info = select_event_windows(curve, threshold, starts, cue)
    peak = info["peak"]
    has_event = info["onset"] is not None
    onset = info["onset"] if has_event else np.nan
    end = info["offset"] + 1 if has_event else np.nan

    lo, hi = max(0, peak - AROUND_PEAK), min(n, peak + AROUND_PEAK)
    moving_power = power[lo:hi][:, MOVING_BINS, :]                       # (t, F', B)
    slice_power = moving_power.sum(axis=(0, 1))
    velocity_power = moving_power.sum(axis=(0, 2))
    pre = curve[int(0.5 * FRAME_RATE):cue]                              # bỏ 0.5 s đầu (bíp bắt đầu)
    return {
        "onset_s": onset / FRAME_RATE, "peak_s": peak / FRAME_RATE, "end_s": end / FRAME_RATE,
        "reaction_s": onset / FRAME_RATE - cue_sec, "duration_s": (end - onset) / FRAME_RATE,
        "pre_cue_ratio": pre.max() / (curve[peak] + 1e-9) if len(pre) else np.nan,
        "peak_db": excess_db(summed)[lo:hi][:, MOVING_BINS].max(),
        "dominant_slice_m": ranges[int(np.argmax(slice_power))],
        "neg_fraction": velocity_power[VELOCITIES[MOVING_BINS] < 0].sum() / (velocity_power.sum() + 1e-9),
        "windows_with_event": sum(r == "contains_event" for r in reasons.values()),
        "needs_review": "contains_event" not in reasons.values(),
        "n_windows": len(starts),
    }


def analyse_continuous_trial(power, summed, ranges, stride=STRIDE):
    seen = excess_db(summed)[:, MOVING_BINS].max(axis=1) > SEEN_DB
    slice_power = power[:, MOVING_BINS, :].sum(axis=(0, 1))
    share = slice_power / (slice_power.sum() + 1e-9)
    return {
        "seen_fraction": seen[int(0.5 * FRAME_RATE):].mean(),
        "peak_db": np.percentile(excess_db(summed)[:, MOVING_BINS].max(axis=1), 90),
        "dominant_slice_m": ranges[int(np.argmax(share))],
        "slice_share": "/".join(f"{s:.2f}" for s in share),
        "n_windows": len(range(0, len(summed) - WINDOW_SIZE + 1, stride)),
    }


def flags_for(row: dict) -> str:
    flags = []
    if row["frame_count"] < row["expected_frame_count"] * 0.95:
        flags.append("rớt frame")
    if row.get("continuous"):
        # ADL hỗn hợp có thể nghỉ/ngồi yên; ngưỡng này chỉ có ý nghĩa với walking.
        if row.get("activity_type") == "nonfall_walking" and row["seen_fraction"] < MIN_SEEN_FRACTION:
            flags.append("walking mất dấu nhiều")
        return ", ".join(flags)
    if row["pre_cue_ratio"] > PRE_CUE_RATIO_WARN:
        flags.append("cử động trước bíp")
    if row["peak_db"] < MIN_PEAK_DB:
        flags.append("động tác mờ")
    if row["needs_review"]:
        flags.append("không window nào chứa trọn động tác (cần duyệt tay)")
    if row["end_s"] >= row["record_duration_sec"] - 0.3:
        flags.append("chưa xong khi hết giờ")
    return ", ".join(flags)


def contact_sheet(trials: list, activity_type: str, out_path: Path):
    cols = 5
    rows = int(np.ceil(len(trials) / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(3.2 * cols, 2.1 * rows), squeeze=False)
    for ax in axes.ravel():
        ax.axis("off")
    for ax, (trial_id, summed, cue, peak, flag) in zip(axes.ravel(), trials):
        ax.axis("on")
        ax.imshow(excess_db(summed).T, aspect="auto", origin="lower", cmap="viridis", vmin=0, vmax=30,
                  extent=[0, len(summed) / FRAME_RATE, VELOCITIES[0], VELOCITIES[-1]])
        if cue is not None:
            ax.axvline(cue, color="white", ls=":", lw=0.8)
        if peak is not None:
            ax.axvline(peak, color="#eb6834", ls="--", lw=0.8)
        ax.set_title(trial_id.rsplit("_", 1)[1] + (f" ⚠ {flag}" if flag else ""), fontsize=7,
                     color="#d03b3b" if flag else "#0b0b0b")
        duration = len(summed) / FRAME_RATE
        ax.set_xticks([0, 4, 8, 12] if duration < 13 else np.arange(0, duration + 0.01, 5))
        ax.set_yticks([-2, 0, 2])
        ax.tick_params(labelsize=6)
    fig.suptitle(f"{activity_type}  (chấm trắng = bíp, gạch cam = đỉnh động tác; thang 0-30 dB)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=85)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Báo cáo chất lượng một đợt thu")
    parser.add_argument("--person", required=True)
    args = parser.parse_args()

    person_dir = RAW_ROOT / f"person_{args.person}"
    fig_dir = FIG_ROOT / f"person_{args.person}"
    fig_dir.mkdir(parents=True, exist_ok=True)
    meta = pd.read_csv(person_dir / "metadata.csv").dropna(subset=["trial_id"])   # bỏ dòng rỗng
    meta["activity_type"] = meta["trial_id"].str.rsplit("_", n=1).str[0]

    rows, sheets = [], {}
    for r in meta.itertuples():
        h5_path = person_dir / r.h5_filename
        if not h5_path.is_file():
            print(f"[BỎ QUA] {r.trial_id}: không có {h5_path.name}")
            continue
        power, summed, ranges = load_trial(h5_path)
        metadata = r._asdict()
        stride = trial_stride_frames(metadata, len(summed), FRAME_RATE, STRIDE)
        duration = trial_duration_sec(metadata, len(summed), FRAME_RATE)
        base = {"trial_id": r.trial_id, "activity_type": r.activity_type, "label": r.label,
                "frame_count": r.frame_count, "expected_frame_count": r.expected_frame_count,
                "record_duration_sec": duration, "stride_sec": stride / FRAME_RATE,
                "ranges_m": "/".join(map(str, ranges)),
                "distance_m": getattr(r, "distance_m", ""), "facing": getattr(r, "facing", "")}
        cue = r.action_cue_sec if not pd.isna(r.action_cue_sec) else None
        if is_long_nonfall(metadata, len(summed), FRAME_RATE):
            cue = None
        if cue is None:
            row = {**base, "continuous": True, **analyse_continuous_trial(power, summed, ranges, stride)}
            peak = None
        else:
            row = {**base, "continuous": False, **analyse_event_trial(power, summed, ranges, cue, stride)}
            peak = row["peak_s"]
        row["flags"] = flags_for(row)
        rows.append(row)
        sheets.setdefault(r.activity_type, []).append((r.trial_id, summed, cue, peak, row["flags"]))

    df = pd.DataFrame(rows)
    df.to_csv(fig_dir / "session_report.csv", index=False, encoding="utf-8-sig")
    for activity_type, trials in sheets.items():
        contact_sheet(trials, activity_type, fig_dir / f"{activity_type}.png")

    pd.set_option("display.width", 250)
    events = df[~df["continuous"]]
    if len(events):
        print("== Hoạt động có sự kiện: trung vị (min-max) theo loại ==")
        cols = ["reaction_s", "duration_s", "peak_s", "end_s", "pre_cue_ratio", "peak_db", "neg_fraction",
                "windows_with_event"]
        summary = events.groupby("activity_type")[cols].agg(["median", "min", "max"]).round(2)
        for col in cols:
            print(f"\n-- {col}")
            print(summary[col].to_string())
        print("\n== Lát khoảng cách mạnh nhất lúc động tác (số trial) ==")
        print(pd.crosstab(events["activity_type"], events["dominant_slice_m"]).to_string())
    walks = df[df["continuous"]]
    if len(walks):
        print("\n== Hoạt động liên tục ==")
        print(walks[["trial_id", "seen_fraction", "peak_db", "dominant_slice_m", "slice_share"]].round(2).to_string(index=False))
    flagged = df[df["flags"] != ""]
    print(f"\n== Trial có cảnh báo: {len(flagged)}/{len(df)} ==")
    if len(flagged):
        print(flagged[["trial_id", "flags"]].to_string(index=False))
    print(f"\nĐã lưu: {fig_dir.as_posix()}")


if __name__ == "__main__":
    main()
