"""
Bước 2 - Lọc window chứa cú ngã (window đã được cắt sẵn ở image_preprocessing.py).

CHỈ áp dụng cho trial nhãn fall: máy đề xuất window chứa trọn cú ngã, người duyệt lại qua ảnh duyệt và sửa bằng
window_overrides.csv. Trial non-fall: MỌI window đều được chọn (selected = 1, reason = all_nonfall) vì nhãn non-fall
đúng cho cả trial, không cần tìm động tác. Lý do (chốt 2026-10-06): gán nhãn fall cho window không có cú ngã làm model
không học được; còn non-fall thì window nào cũng đúng, và real-time sẽ gặp mọi window.

Cách tìm động tác = Power Burst Curve (PBC) của nhóm Amin (Villanova):
  Wu, Zhang, Tao, Amin, IET Radar Sonar Navig. 2015; Amin và cộng sự, IEEE Signal Process. Mag. 2016;
  công thức và ngưỡng theo Guendel (hướng dẫn: Amin), luận văn ThS Villanova 2019, arXiv:2001.01556, mục 3.2.
  1. PBC(n) = tổng công suất (tuyến tính) của spectrogram tại frame n, bỏ dải Doppler thấp quanh 0 Hz
     (Guendel bỏ |f| < 20 Hz ở radar 25 GHz ~ 0.12 m/s; ở đây bỏ |v| <= 0.11 m/s = 1 bin vận tốc),
     làm mượt trung bình trượt w = 5 mẫu (như Guendel; dùng cửa sổ đối xứng để không trễ biên).
  2. Ngưỡng = PBC_min + 3% x (PBC_max - PBC_min) của trial (Guendel: "found empirically"),
     tức PBC chuẩn hóa min-max về [0, 1] vượt 0.03 = "đang có động tác".
  3. Trial fall có bíp động tác (action_cue_sec):
     - đỉnh = điểm cao nhất trong 5 s sau bíp (quy trình thu: bíp ở 4.5 s, trial 12 s);
     - động tác = đoạn liên tục quanh đỉnh vượt ngưỡng: bắt đầu/kết thúc = lúc vượt lên/trở về dưới ngưỡng;
     - tìm các window chứa trọn [bắt đầu, kết thúc]; nếu động tác dài hơn mọi window có thể chứa
       (vd nhặt đồ 2 pha, hoặc dính với cử động trước bíp) -> chọn window chồng lấp nhiều nhất
       và in "DUYỆT TAY" để người duyệt quyết định (ghi vào window_overrides.csv).
     - giữ tối đa 3 window/trial fall (đổi bằng --max-fall-windows 2); ưu tiên chồng lấp sự kiện nhiều nhất,
       rồi đỉnh PBC gần tâm window nhất, rồi start_frame nhỏ nhất để phá hòa. Không bù thêm window cho đủ số.
       Giới hạn áp dụng SAU override tay, chỉ giữ trong các window người duyệt đã chọn.
       Đây là quy tắc lấy mẫu của project, không phải tham số của bài PBC. Dùng 0 để so sánh không giới hạn.
  So sánh: --rule sigma = ngưỡng trung vị + 3 x 1.4826 x MAD của đoạn trước bíp (tự đề xuất, không có nguồn
  cùng lĩnh vực; giữ lại để báo cáo so sánh).
Chọn thủ công: data/processed/person_<id>/window_overrides.csv (trial_id,window_ids,note; khóa theo person_<id> của thư mục chứa file), vd "0;1;2";
để trống = bỏ cả trial (chỉ có tác dụng với trial fall; override của trial non-fall bị bỏ qua và cảnh báo).

Vào : data/processed/trials.csv + windows.csv (từ image_preprocessing.py), <trial>_FULLTRIAL.npy
Ra  : windows.csv ghi thêm cột: selected (1 = dùng train/val/test; non-fall: mọi window), reason, đỉnh động tác (event_time_sec),
      bắt đầu/kết thúc (event_start_sec/event_end_sec), ngưỡng (threshold), độ cao đỉnh (peak_score)
      + outputs/figures/window_selection/<trial>.png : ảnh duyệt (spectrogram, PBC + ngưỡng, window chọn)
Không ghi ảnh nên chạy lại vài giây mỗi khi đổi override / cách chọn.

Chạy:  python window_selection.py            (--rule sigma để so sánh)
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding='utf-8')

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from signal_processing import FRAME_RATE, WINDOW_SIZE, velocity_axis
from image_preprocessing import WINDOWS_FILENAME, WINDOW_FIELDS as BASE_FIELDS

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROCESSED = PROJECT_DIR / "data" / "processed"
DEFAULT_FIG_DIR = PROJECT_DIR / "outputs" / "figures" / "window_selection"

# Tìm động tác (PBC - Guendel 2019, mục 3.2)
DC_HALF_WIDTH = 1             # bỏ bin 0 m/s và 2 bin kề (±0.11 m/s); Guendel bỏ |f| < 20 Hz (~0.12 m/s ở 25 GHz)
SMOOTH_FRAMES = 5             # trung bình trượt w = 5 mẫu (Guendel, pt. 3.5)
PBC_THRESHOLD = 0.03          # ngưỡng = min + 3% (max - min) (Guendel, "found empirically")
CUE_SEARCH_SEC = 5.0          # tìm đỉnh trong 5 s sau bíp (quy trình thu 12 s, bíp ở 4.5 s)
MAX_FALL_WINDOWS = 3         # giới hạn lấy mẫu của project; cần đánh giá bằng LOSO

# Quy tắc so sánh (--rule sigma, tự đề xuất)
N_SIGMA = 3.0                 # ngưỡng μ + 3σ
MAD_TO_SIGMA = 1.4826         # σ = 1.4826 x MAD với phân phối chuẩn (Leys và cộng sự, 2013)
BASELINE_START_SEC = 1.0      # đoạn tham chiếu = [1 s, bíp)

SELECTION_FIELDS = ["selected", "reason", "event_time_sec", "event_start_sec", "event_end_sec",
                    "threshold", "peak_score"]
WINDOW_FIELDS = BASE_FIELDS + SELECTION_FIELDS


# ---------------------------------------------------------------
# Tìm động tác và chọn window
# ---------------------------------------------------------------
def power_burst_curve(doppler_columns: np.ndarray) -> np.ndarray:
    """PBC: tổng công suất tuyến tính ngoài dải Doppler thấp theo frame, làm mượt w = 5 mẫu."""
    center = doppler_columns.shape[1] // 2
    moving = np.r_[0:center - DC_HALF_WIDTH, center + DC_HALF_WIDTH + 1:doppler_columns.shape[1]]
    power = doppler_columns[:, moving].sum(axis=1)
    half = SMOOTH_FRAMES // 2
    return np.convolve(np.pad(power, half, mode="edge"), np.ones(SMOOTH_FRAMES) / SMOOTH_FRAMES, mode="valid")


def detection_curve(pbc, cue_frame, rule):
    """Đường dùng để phát hiện + ngưỡng của nó.

    pbc  : PBC chuẩn hóa min-max về [0, 1], ngưỡng 0.03 (= min + 3% (max - min)).
    sigma: PBC theo dB, ngưỡng trung vị + 3 x 1.4826 x MAD của đoạn [1 s, bíp)."""
    if rule == "pbc":
        return (pbc - pbc.min()) / max(pbc.max() - pbc.min(), 1e-12), PBC_THRESHOLD
    curve = 10 * np.log10(pbc + 1e-12)
    rest = curve[int(BASELINE_START_SEC * FRAME_RATE):cue_frame]
    mu = float(np.median(rest))
    return curve, mu + N_SIGMA * MAD_TO_SIGMA * float(np.median(np.abs(rest - mu)))


def select_event_windows(curve, threshold, starts, cue_frame):
    """Trial có bíp động tác -> (window chọn, lý do, thông tin sự kiện).

    Đỉnh = điểm cao nhất trong CUE_SEARCH_SEC sau bíp. Nếu đỉnh <= ngưỡng: không có động tác.
    Ngược lại động tác = đoạn liên tục quanh đỉnh vượt ngưỡng [bắt đầu, kết thúc];
    chọn mọi window chứa trọn đoạn đó, không có thì chọn window chồng lấp nhiều nhất."""
    search_end = min(len(curve), cue_frame + int(CUE_SEARCH_SEC * FRAME_RATE))
    peak = cue_frame + int(np.argmax(curve[cue_frame:search_end]))
    info = {"peak": peak, "onset": None, "offset": None, "threshold": threshold, "peak_score": curve[peak]}
    if curve[peak] <= threshold:
        return [], {k: "no_event" for k in range(len(starts))}, info

    onset, offset = peak, peak
    while onset > 0 and curve[onset - 1] > threshold:
        onset -= 1
    while offset < len(curve) - 1 and curve[offset + 1] > threshold:
        offset += 1
    info.update(onset=onset, offset=offset)

    selected, reasons = [], {}
    for k, start in enumerate(starts):
        if start <= onset and offset < start + WINDOW_SIZE:
            selected.append(k)
            reasons[k] = "contains_event"
        elif start <= offset and onset < start + WINDOW_SIZE:
            reasons[k] = "partial_event"
        else:
            reasons[k] = "no_event"
    if not selected:
        overlap = [min(offset + 1, start + WINDOW_SIZE) - max(onset, start) for start in starts]
        selected = [k for k in range(len(starts)) if overlap[k] == max(overlap)]
        for k in selected:
            reasons[k] = "max_overlap_event"
    return selected, reasons, info


def limit_fall_windows(selected, starts, info, max_windows=MAX_FALL_WINDOWS):
    """Giữ tập con tốt nhất; 0 = không giới hạn. Không thay đổi ứng viên PBC/override.

    Ưu tiên độ phủ sự kiện, rồi khoảng cách đỉnh-tâm. Khi PBC không tìm được sự kiện
    (override tay), giữ thứ tự thời gian; không suy ra sự kiện từ đỉnh dưới ngưỡng.
    """
    if max_windows not in (0, 2, 3):
        raise ValueError("max_windows phải là 0 (không giới hạn), 2 hoặc 3")
    selected = sorted(set(selected), key=lambda k: (starts[k], k))
    if max_windows == 0 or len(selected) <= max_windows:
        return selected

    def rank(k):
        start = starts[k]
        if info["onset"] is None:
            return (0, 0, start, k)
        overlap = max(0, min(info["offset"] + 1, start + WINDOW_SIZE) - max(info["onset"], start))
        # Tâm đoạn frame [start, start + WINDOW_SIZE), so cùng đơn vị với peak.
        distance = abs(start + (WINDOW_SIZE - 1) / 2 - info["peak"])
        return (-overlap, distance, start, k)

    return sorted(sorted(selected, key=rank)[:max_windows], key=lambda k: (starts[k], k))


def save_review_figure(doppler_columns, curve, rule, starts, selected, info, search_range, trial_id, label,
                       out_path):
    t_end = doppler_columns.shape[0] / FRAME_RATE
    v = velocity_axis()
    spec_db = 10 * np.log10(doppler_columns.T + 1e-12)
    fig, axes = plt.subplots(3, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1.2, 1.6]})
    axes[0].imshow(spec_db, aspect="auto", origin="lower", cmap="viridis", extent=[0, t_end, v[0], v[-1]],
                   vmin=np.percentile(spec_db, 1), vmax=np.percentile(spec_db, 99))
    axes[0].set_ylabel("Velocity (m/s)")
    axes[0].set_title(f"{trial_id} ({label}) - selected windows: {selected}")
    axes[1].plot(np.arange(len(curve)) / FRAME_RATE, curve, color="tab:orange")
    if info["threshold"] is not None:
        axes[1].axhline(info["threshold"], color="gray", ls=":", lw=1)
    if info["onset"] is not None:
        for ax in axes:
            ax.axvspan(info["onset"] / FRAME_RATE, (info["offset"] + 1) / FRAME_RATE, color="red", alpha=0.12, lw=0)
    axes[1].set_ylabel("PBC (min-max)" if rule == "pbc" else "PBC (dB)")
    if search_range is not None:
        for ax in axes:
            ax.axvspan(0, search_range[0] / FRAME_RATE, color="black", alpha=0.12, lw=0)
            ax.axvspan(search_range[1] / FRAME_RATE, t_end, color="black", alpha=0.12, lw=0)
    for ax in axes:
        ax.axvline(info["peak"] / FRAME_RATE, color="red", ls="--", lw=1)
    for k, start in enumerate(starts):
        axes[2].barh(k, WINDOW_SIZE / FRAME_RATE, left=start / FRAME_RATE, height=0.7,
                     color="tab:green" if k in selected else "lightgray")
    axes[2].set_ylabel("Window")
    axes[2].set_yticks(range(len(starts)))
    axes[2].invert_yaxis()
    axes[2].set_xlabel("Time (s)")
    fig.tight_layout()
    temporary = None
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Ghi file mới trước, tránh mở ảnh đích bằng w+b và làm mất ảnh cũ khi lưu lỗi.
        with NamedTemporaryFile(dir=out_path.parent, suffix=".png", delete=False) as handle:
            temporary = Path(handle.name)
        fig.savefig(str(temporary), format="png", dpi=100)
        temporary.replace(out_path)
    finally:
        plt.close(fig)
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# ---------------------------------------------------------------
# Xử lý 1 trial
# ---------------------------------------------------------------
def process_trial(trial: dict, window_rows: list[dict], processed_dir: Path, overrides: dict,
                  fig_dir: Path | None, rule: str = "pbc", max_fall_windows: int = MAX_FALL_WINDOWS):
    """Ghi cột chọn vào window_rows (các window của trial, đã cắt ở bước 1).

    Non-fall: chọn mọi window, không tìm động tác. Fall: PBC tìm cú ngã (hoặc override tay)."""
    trial_id = trial["trial_id"]
    key = (trial["person_id"], trial_id)          # trial_id chỉ duy nhất trong từng person
    window_rows.sort(key=lambda r: int(r["window_id"]))
    starts = [int(r["start_frame"]) for r in window_rows]
    empty_info = {"peak": None, "onset": None, "offset": None, "threshold": None, "peak_score": None}

    if trial.get("label") != "fall":
        info = dict(empty_info, auto_reasons={k: "all_nonfall" for k in range(len(starts))})
        selected, reasons = list(range(len(starts))), info["auto_reasons"]
        doppler_columns = curve = search_range = None
    else:
        doppler_columns = np.load(processed_dir / trial["fulltrial_npy"])
        pbc = power_burst_curve(doppler_columns)
        cue = trial.get("action_cue_sec") or ""
        if not cue:                               # trial fall không có bíp động tác: không tự tìm được
            reasons = {k: "no_cue" for k in range(len(starts))}
            info = dict(empty_info, peak=0, auto_reasons=reasons)
            selected, curve, search_range = [], (pbc - pbc.min()) / max(pbc.max() - pbc.min(), 1e-12), None
        else:
            cue_frame = int(round(float(cue) * FRAME_RATE))
            search_range = (cue_frame, min(len(pbc), cue_frame + int(CUE_SEARCH_SEC * FRAME_RATE)))
            curve, threshold = detection_curve(pbc, cue_frame, rule)
            selected, reasons, info = select_event_windows(curve, threshold, starts, cue_frame)
            info["auto_reasons"] = reasons.copy()
        if key in overrides:
            selected = overrides[key]
            invalid = set(selected) - set(range(len(starts)))
            if invalid:
                raise ValueError(f"person_{key[0]}/{trial_id}: override chứa window_id không tồn tại {sorted(invalid)}; "
                                 "quy đổi window_overrides.csv theo start_frame khi đổi stride")
            reasons = {k: "manual_keep" if k in selected else "manual_drop" for k in range(len(starts))}

        candidates = sorted(set(selected))
        selected = limit_fall_windows(candidates, starts, info, max_fall_windows)
        info["limited_windows"] = sorted(set(candidates) - set(selected))
        for k in info["limited_windows"]:
            reasons[k] = "manual_window_limit" if key in overrides else "fall_window_limit"

    def fmt(value, scale=1.0):
        return "" if value is None else round(float(value) * scale, 3)

    for k, r in enumerate(window_rows):
        r.update(selected=int(k in selected), reason=reasons.get(k, ""),
                 event_time_sec=fmt(info["peak"], 1 / FRAME_RATE),
                 event_start_sec=fmt(info["onset"], 1 / FRAME_RATE),
                 event_end_sec=fmt(None if info["offset"] is None else info["offset"] + 1, 1 / FRAME_RATE),
                 threshold=fmt(info["threshold"]), peak_score=fmt(info["peak_score"]))
    if fig_dir is not None and doppler_columns is not None:
        out_path = fig_dir / f"person_{trial['person_id']}" / f"{trial_id}.png"
        try:
            save_review_figure(doppler_columns, curve, rule, starts, selected, info, search_range,
                               trial_id, trial.get("label", ""), out_path)
        except OSError as exc:
            info["figure_error"] = f"{out_path}: {exc}"
            print(f"[CẢNH BÁO] Không lưu được ảnh duyệt {info['figure_error']}; vẫn giữ kết quả chọn window", flush=True)
    return info, selected


def read_csv_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return [row for row in csv.DictReader(f) if row.get("trial_id")]


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="Bước 2: lọc window chứa cú ngã (non-fall: chọn mọi window)")
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED, help="Thư mục dataset (đầu ra bước 1)")
    parser.add_argument("--fig-dir", type=Path, default=DEFAULT_FIG_DIR, help="Thư mục ảnh duyệt")
    parser.add_argument("--no-figures", action="store_true", help="Không lưu ảnh duyệt")
    parser.add_argument("--rule", choices=("pbc", "sigma"), default="pbc",
                        help="pbc = min + 3%% (max - min) (Guendel/Amin); sigma = μ + 3σ trước bíp (so sánh)")
    parser.add_argument("--max-fall-windows", type=int, choices=(0, 2, 3), default=MAX_FALL_WINDOWS,
                        help="Tối đa window/trial fall, kể cả override tay (mặc định 3; 0 = không giới hạn để so sánh)")
    args = parser.parse_args()

    processed_dir = args.processed.resolve()
    trials = read_csv_rows(processed_dir / "trials.csv")
    windows = read_csv_rows(processed_dir / WINDOWS_FILENAME)
    if not trials or not windows:
        raise FileNotFoundError(f"Thiếu trials.csv / {WINDOWS_FILENAME} trong {processed_dir}"
                                " - chạy image_preprocessing.py trước")
    windows_by_trial = {}
    for r in windows:
        windows_by_trial.setdefault((r["person_id"], r["trial_id"]), []).append(r)
    fig_dir = None if args.no_figures else args.fig_dir.resolve()
    if fig_dir is not None:
        fig_dir.mkdir(parents=True, exist_ok=True)

    overrides = {}
    for person_id in sorted({t["person_id"] for t in trials}):
        for r in read_csv_rows(processed_dir / f"person_{person_id}" / "window_overrides.csv"):
            key = (person_id, r["trial_id"].strip())
            if key in overrides:
                print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: trùng trial '{key[1]}', dùng dòng cuối")
            overrides[key] = [int(x) for x in (r.get("window_ids") or "").split(";") if x.strip()]
    unknown = sorted(set(overrides) - {(t["person_id"], t["trial_id"]) for t in trials})
    for person_id, trial_id in unknown:
        print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: không có trial '{trial_id}' (gõ sai tên hoặc trial đã bị exclude)")
    nonfall_keys = {(t["person_id"], t["trial_id"]) for t in trials if t.get("label") != "fall"}
    for person_id, trial_id in sorted(set(overrides) & nonfall_keys):
        print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: '{trial_id}' là non-fall -> override bị bỏ qua (non-fall chọn mọi window)")
        del overrides[(person_id, trial_id)]
    print(f"{len(trials)} trial | {len(overrides) - len(unknown)} trial chọn window thủ công | quy tắc: {args.rule}"
          f" | tối đa window/fall: {args.max_fall_windows or 'không giới hạn'}")

    all_rows, to_review, figure_failures, limited_trials = [], [], [], []
    for i, trial in enumerate(trials, 1):
        rows = windows_by_trial.get((trial["person_id"], trial["trial_id"]), [])
        info, selected = process_trial(trial, rows, processed_dir, overrides, fig_dir, args.rule,
                                       args.max_fall_windows)
        if info.get("limited_windows"):
            limited_trials.append(f"p{trial['person_id']}/{trial['trial_id']}")
        if "figure_error" in info:
            figure_failures.append(info["figure_error"])
        all_rows += rows
        if info["onset"] is not None:
            on, off = info["onset"] / FRAME_RATE, (info["offset"] + 1) / FRAME_RATE
            event = f"động tác {on:4.1f}-{off:4.1f}s"
        elif info["peak_score"] is not None:
            event = "không vượt ngưỡng"
        elif trial.get("label") != "fall":
            event = "non-fall: mọi window"
        else:
            event = "fall không có bíp"
        auto = set(info["auto_reasons"].values())
        needs_review = trial.get("label") == "fall" and (trial["person_id"], trial["trial_id"]) not in overrides and ("max_overlap_event" in auto or auto <= {"no_event", "no_cue"})
        if needs_review:
            to_review.append(f"p{trial['person_id']}/{trial['trial_id']}")
        flag = "  <-- DUYỆT TAY" if needs_review else ""
        if info.get("limited_windows"):
            flag += f"  [giới hạn: bỏ {info['limited_windows']}]"
        print(f"  [{i:3d}/{len(trials)}] p{trial['person_id']} {trial['trial_id']:32s} {event:22s} | chọn {selected}{flag}", flush=True)

    write_csv(processed_dir / WINDOWS_FILENAME, all_rows, WINDOW_FIELDS)

    fall_counts = Counter(sum(int(r["selected"]) for r in windows_by_trial.get(
        (t["person_id"], t["trial_id"]), [])) for t in trials if t.get("label") == "fall")
    selection_manifest = {
        "rule": args.rule, "max_fall_windows": args.max_fall_windows,
        "ranking": "event_overlap_desc,peak_center_distance_asc,start_frame_asc",
        "limit_after_manual_overrides": True,
        "selected_windows": {label: sum(int(r["selected"]) for r in all_rows if r["label"] == label)
                             for label in ("fall", "non-fall")},
        "fall_trial_window_counts": dict(sorted(fall_counts.items())),
        "limited_trials": limited_trials, "review_trials": to_review,
    }
    (processed_dir / "window_selection.json").write_text(
        json.dumps(selection_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nHoàn tất: {len(all_rows)} window từ {len(trials)} trial -> {WINDOWS_FILENAME}")
    for label in ("fall", "non-fall"):
        rows = [r for r in all_rows if r["label"] == label and r["selected"]]
        print(f"  Window được chọn ({label}): {len(rows)} từ {len({(r['person_id'], r['trial_id']) for r in rows})} trial")
    print(f"  Chọn tay: {len(overrides) - len(unknown)} trial | cần duyệt tay: {len(to_review)} trial {to_review}")
    print(f"  Phân bố số window/trial fall: {dict(sorted(fall_counts.items()))}")
    print(f"  Áp dụng giới hạn: {len(limited_trials)} trial | cấu hình: window_selection.json")
    print(f"  Dataset: {processed_dir.as_posix()}")
    if fig_dir is not None:
        print(f"  Ảnh duyệt: {fig_dir.as_posix()}")
    if figure_failures:
        print(f"  CẢNH BÁO: {len(figure_failures)} ảnh duyệt chưa cập nhật; windows.csv đã ghi xong:")
        for error in figure_failures:
            print(f"    {error}")


if __name__ == "__main__":
    main()
