"""
Ảnh spectrogram TRUNG BÌNH theo lớp, căn theo thời điểm bắt đầu sự kiện (PBC), để nhìn khác biệt ngã / không ngã.
Chỉ đọc dữ liệu; ghi ảnh vào outputs/figures/class_average/. Không huấn luyện, không đổi pipeline.

  python class_average.py

Cách làm (mỗi trial): lấy đoạn [onset - 1 s, onset + 5 s] của spectrogram dB (onset = đầu sự kiện theo PBC, cùng quy tắc với window_selection) -> cắt phân vị 1-99% -> min-max về [0, 1] (giống bước chuẩn hóa của model) -> trung bình các trial cùng lớp.
Bỏ trial 'review' (PBC cần duyệt tay) và trial không có sự kiện. Trial walking bỏ khỏi hình (đi liên tục, không có "thời điểm bắt đầu").

Con số kèm theo (không cần mặt nạ): tỉ lệ năng lượng của đoạn sự kiện nằm ở |v| > V_CUT. V_CUT = 1.0 m/s là mốc TỰ CHỌN để so sánh các lớp
với nhau (không có nguồn), chỉ có nghĩa so sánh tương đối.
"""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import sys
from pathlib import Path

AI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DIR / "src"))
from signal_processing import FRAME_RATE, to_db, velocity_axis  # noqa: E402
from window_selection import PBC_THRESHOLD, CUE_SEARCH_SEC, power_burst_curve  # noqa: E402

PROCESSED = AI_DIR / "data" / "processed"
VEL = velocity_axis()                       # 64 bin, âm = tiến lại gần radar


def find_event(power: np.ndarray, cue_sec) -> dict | None:
    """Đoạn sự kiện [onset, offset] (chỉ số frame) theo PBC, cùng quy tắc window_selection.select_event_windows.
    Có bíp: đỉnh trong CUE_SEARCH_SEC sau bíp. Không bíp (walking): đỉnh PBC toàn trial. Không vượt ngưỡng -> None."""
    pbc = power_burst_curve(power)
    curve = (pbc - pbc.min()) / max(pbc.max() - pbc.min(), 1e-12)
    if cue_sec is None or pd.isna(cue_sec):
        lo, hi = 0, len(curve)
    else:
        lo = int(round(float(cue_sec) * FRAME_RATE))
        hi = min(len(curve), lo + int(CUE_SEARCH_SEC * FRAME_RATE))
    peak = lo + int(np.argmax(curve[lo:hi]))
    if curve[peak] <= PBC_THRESHOLD:
        return None
    onset = offset = peak
    while onset > 0 and curve[onset - 1] > PBC_THRESHOLD:
        onset -= 1
    while offset < len(curve) - 1 and curve[offset + 1] > PBC_THRESHOLD:
        offset += 1
    return {"peak": peak, "onset": onset, "offset": offset}


def _name_parts(trial_name: str) -> dict:
    p = trial_name.split("_")
    if p[0] == "fall":
        return {"group": f"fall_{p[1]}", "direction": p[2]}
    return {"group": "_".join(p[1:-1]), "direction": ""}

PRE_SEC, POST_SEC = 1.0, 5.0
V_CUT = 1.0
OUT_DIR = AI_DIR / "outputs" / "figures" / "class_average"
CLASSES = [("fall", "Ngã (mọi loại)"), ("standing_up", "Đứng lên"), ("sitting_down", "Ngồi xuống"),
           ("lying_down", "Nằm xuống"), ("picking_up", "Nhặt đồ")]


def load_segments():
    trials = pd.read_csv(PROCESSED / "trials.csv")
    windows = pd.read_csv(PROCESSED / "windows.csv")
    review = {(r.person_id, r.trial_id) for r in windows.itertuples() if r.reason == "max_overlap_event"}
    pre, post = int(PRE_SEC * FRAME_RATE), int(POST_SEC * FRAME_RATE)
    rows, segs = [], []
    for t in trials.itertuples():
        if (t.person_id, t.trial_id) in review or pd.isna(t.action_cue_sec):      # không bíp = walking
            continue
        power = np.load(PROCESSED / t.fulltrial_npy)
        ev = find_event(power, t.action_cue_sec)
        if ev is None or ev["onset"] - pre < 0 or ev["onset"] + post > len(power):
            continue
        db = to_db(power[ev["onset"] - pre: ev["onset"] + post]).T              # (64 vận tốc, T)
        lo, hi = np.percentile(db, [1, 99])
        segs.append(np.clip((db - lo) / max(hi - lo, 1e-9), 0, 1))
        ev_power = power[ev["onset"]: ev["offset"] + 1].mean(axis=0)            # (64,) năng lượng TB trong sự kiện
        keep = np.setdiff1d(np.arange(64), [31, 32, 33])
        rows.append({"person": t.person_id, "trial": t.trial_id,
                     "cls": "fall" if t.label == "fall" else _name_parts(t.trial_id)["group"],
                     "share_fast": float(ev_power[keep][np.abs(VEL[keep]) > V_CUT].sum() / ev_power[keep].sum()),
                     "len_s": (ev["offset"] - ev["onset"] + 1) / FRAME_RATE})
    return pd.DataFrame(rows), np.stack(segs)


def main():
    meta, segs = load_segments()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    extent = [-PRE_SEC, POST_SEC, VEL[0], VEL[-1]]
    fig, axes = plt.subplots(1, len(CLASSES), figsize=(3.2 * len(CLASSES), 3.4), sharey=True)
    for ax, (key, name) in zip(axes, CLASSES):
        idx = np.flatnonzero(meta["cls"] == key)
        ax.imshow(segs[idx].mean(axis=0), aspect="auto", origin="lower", cmap="viridis", extent=extent, vmin=0, vmax=0.7)
        ax.axvline(0, color="white", ls="--", lw=0.8)
        ax.set_title(f"{name} (n={len(idx)})", fontsize=9)
        ax.set_xlabel("Thời gian so với đầu sự kiện (s)")
    axes[0].set_ylabel("Vận tốc (m/s)  [âm = lại gần radar]")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "class_average.png", dpi=130)
    plt.close(fig)

    table = (meta[meta["cls"].isin([k for k, _ in CLASSES])].groupby("cls")
             .agg(n=("trial", "size"), share_fast_median=("share_fast", "median"), len_median_s=("len_s", "median"))
             .round(3).reindex([k for k, _ in CLASSES]))
    table.to_csv(OUT_DIR / "class_average_table.csv")
    print(table.to_string())
    print("ảnh:", OUT_DIR / "class_average.png")


if __name__ == "__main__":
    main()
