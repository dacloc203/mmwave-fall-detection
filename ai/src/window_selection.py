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
     - giữ tối đa 3 window/trial fall (đổi bằng --max-fall-windows); ưu tiên chồng lấp sự kiện nhiều nhất,
       rồi đỉnh PBC gần tâm window nhất, rồi start_frame nhỏ nhất để phá hòa. Không bù thêm window cho đủ số.
       Giới hạn áp dụng SAU override tay, chỉ giữ trong các window người duyệt đã chọn.
       Đây là quy tắc lấy mẫu của project, không phải tham số của bài PBC. Dùng 0 để so sánh không giới hạn.
  --strict-fall: PBC chỉ tự chọn window chứa trọn sự kiện và có đỉnh trước bíp trong window
  không vượt 50% đỉnh sự kiện. Trial không có window đạt được đưa vào danh sách duyệt.
  So sánh: --rule sigma = ngưỡng trung vị + 3 x 1.4826 x MAD của đoạn trước bíp (tự đề xuất, không có nguồn
  cùng lĩnh vực; giữ lại để báo cáo so sánh).
Chọn thủ công: data/processed/person_<id>/window_overrides.csv (trial_id,window_ids,note; khóa theo person_<id> của thư mục chứa file), vd "0;1;2";
để trống = bỏ cả trial (chỉ có tác dụng với trial fall; override của trial non-fall bị bỏ qua và cảnh báo).
Cột tùy chọn max_fall_windows trên dòng override đặt giới hạn riêng cho trial đó. Ô trống dùng giới hạn của người thu.
Tùy chọn riêng từng người: person_<id>/window_selection_config.json với max_fall_windows, strict_fall.
Các cờ truyền trực tiếp sẽ ghi đè tùy chọn tương ứng của từng người và trial.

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
from event_windows import (
    CUE_SEARCH_SEC, FALL_WINDOW_LIMITS, MAX_FALL_WINDOWS, PRE_CUE_IGNORE_SEC, PRE_CUE_RATIO_WARN,
    detection_curve, limit_fall_windows, power_burst_curve, pre_cue_ratio, select_event_windows,
)

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROCESSED = PROJECT_DIR / "data" / "processed"
DEFAULT_FIG_DIR = PROJECT_DIR / "outputs" / "figures" / "window_selection"

SELECTION_FIELDS = ["selected", "reason", "event_time_sec", "event_start_sec", "event_end_sec",
                    "threshold", "peak_score"]
WINDOW_FIELDS = BASE_FIELDS + SELECTION_FIELDS
PERSON_CONFIG_FILENAME = "window_selection_config.json"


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
                  fig_dir: Path | None, rule: str = "pbc", max_fall_windows: int = MAX_FALL_WINDOWS,
                  strict_fall: bool = False):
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
            if strict_fall:
                for k in selected:
                    if reasons[k] == "contains_event" and pre_cue_ratio(
                        curve, info["peak"], cue_frame, starts[k]
                    ) > PRE_CUE_RATIO_WARN:
                        reasons[k] = "pre_cue_motion"
                selected = [k for k in selected if reasons[k] == "contains_event"]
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


def person_selection_options(processed_dir: Path, person_id: str, args) -> dict:
    path = processed_dir / f"person_{person_id}" / PERSON_CONFIG_FILENAME
    config = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    limit = config.get("max_fall_windows", MAX_FALL_WINDOWS)
    strict = config.get("strict_fall", False)
    if type(limit) is not int or limit not in FALL_WINDOW_LIMITS or type(strict) is not bool:
        raise ValueError(f"{path}: max_fall_windows hoặc strict_fall không hợp lệ")
    return {
        "max_fall_windows": limit if args.max_fall_windows is None else args.max_fall_windows,
        "strict_fall": strict and args.rule == "pbc" if args.strict_fall is None else args.strict_fall,
    }


def main():
    parser = argparse.ArgumentParser(description="Bước 2: lọc window chứa cú ngã (non-fall: chọn mọi window)")
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED, help="Thư mục dataset (đầu ra bước 1)")
    parser.add_argument("--fig-dir", type=Path, default=DEFAULT_FIG_DIR, help="Thư mục ảnh duyệt")
    parser.add_argument("--no-figures", action="store_true", help="Không lưu ảnh duyệt")
    parser.add_argument("--rule", choices=("pbc", "sigma"), default="pbc",
                        help="pbc = min + 3%% (max - min) (Guendel/Amin); sigma = μ + 3σ trước bíp (so sánh)")
    parser.add_argument("--max-fall-windows", type=int, choices=FALL_WINDOW_LIMITS,
                        help="Tối đa window/trial fall, kể cả override tay (mặc định 3; 0 = không giới hạn để so sánh)")
    parser.add_argument("--strict-fall", action=argparse.BooleanOptionalAction,
                        help="Chỉ tự chọn window chứa trọn cú ngã và có PBC trước bíp không vượt 50%% đỉnh cú ngã")
    args = parser.parse_args()
    if args.strict_fall and args.rule != "pbc":
        parser.error("--strict-fall yêu cầu --rule pbc")

    processed_dir = args.processed.resolve()
    trials = read_csv_rows(processed_dir / "trials.csv")
    windows = read_csv_rows(processed_dir / WINDOWS_FILENAME)
    if not trials or not windows:
        raise FileNotFoundError(f"Thiếu trials.csv / {WINDOWS_FILENAME} trong {processed_dir}"
                                " - chạy image_preprocessing.py trước")
    persons = sorted({t["person_id"] for t in trials})
    default_options = {"max_fall_windows": MAX_FALL_WINDOWS if args.max_fall_windows is None else args.max_fall_windows,
                       "strict_fall": bool(args.strict_fall)}
    person_options = {person: person_selection_options(processed_dir, person, args) for person in persons}
    different_options = {person: options for person, options in person_options.items() if options != default_options}
    windows_by_trial = {}
    for r in windows:
        windows_by_trial.setdefault((r["person_id"], r["trial_id"]), []).append(r)
    fig_dir = None if args.no_figures else args.fig_dir.resolve()
    if fig_dir is not None:
        fig_dir.mkdir(parents=True, exist_ok=True)

    overrides = {}
    override_limits = {}
    for person_id in persons:
        for r in read_csv_rows(processed_dir / f"person_{person_id}" / "window_overrides.csv"):
            key = (person_id, r["trial_id"].strip())
            if key in overrides:
                print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: trùng trial '{key[1]}', dùng dòng cuối")
            overrides[key] = [int(x) for x in (r.get("window_ids") or "").split(";") if x.strip()]
            limit = (r.get("max_fall_windows") or "").strip()
            if limit:
                if limit not in tuple(map(str, FALL_WINDOW_LIMITS)):
                    parser.error(f"person_{person_id}/{key[1]}: max_fall_windows phải là 0, 2, 3 hoặc 4")
                override_limits[key] = int(limit)
            else:
                override_limits.pop(key, None)
    unknown = sorted(set(overrides) - {(t["person_id"], t["trial_id"]) for t in trials})
    for person_id, trial_id in unknown:
        print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: không có trial '{trial_id}' (gõ sai tên hoặc trial đã bị exclude)")
    nonfall_keys = {(t["person_id"], t["trial_id"]) for t in trials if t.get("label") != "fall"}
    for person_id, trial_id in sorted(set(overrides) & nonfall_keys):
        print(f"[CẢNH BÁO] person_{person_id}/window_overrides.csv: '{trial_id}' là non-fall -> override bị bỏ qua (non-fall chọn mọi window)")
        del overrides[(person_id, trial_id)]
    active_overrides = set(overrides) - set(unknown)
    override_limits = {key: value for key, value in override_limits.items() if key in active_overrides}
    if args.max_fall_windows is not None:
        override_limits = {}
    print(f"{len(trials)} trial | {len(overrides) - len(unknown)} trial chọn window thủ công | quy tắc: {args.rule}"
          f" | tối đa window/fall mặc định: {default_options['max_fall_windows'] or 'không giới hạn'}")
    for person, options in different_options.items():
        print(f"  Person {person}: tối đa {options['max_fall_windows'] or 'không giới hạn'} window/fall"
              f" | strict-fall: {options['strict_fall']}")

    all_rows, to_review, figure_failures, limited_trials = [], [], [], []
    for i, trial in enumerate(trials, 1):
        key = (trial["person_id"], trial["trial_id"])
        rows = windows_by_trial.get(key, [])
        options = person_options[trial["person_id"]]
        info, selected = process_trial(trial, rows, processed_dir, overrides, fig_dir, args.rule,
                                       max_fall_windows=override_limits.get(key, options["max_fall_windows"]),
                                       strict_fall=options["strict_fall"])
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
        needs_review = (
            trial.get("label") == "fall"
            and (trial["person_id"], trial["trial_id"]) not in overrides
            and ((options["strict_fall"] and not selected) or "max_overlap_event" in auto or auto <= {"no_event", "no_cue"})
        )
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
        "rule": args.rule, "max_fall_windows": default_options["max_fall_windows"],
        "ranking": "event_overlap_desc,peak_center_distance_asc,start_frame_asc",
        "limit_after_manual_overrides": True,
        "selected_windows": {label: sum(int(r["selected"]) for r in all_rows if r["label"] == label)
                             for label in ("fall", "non-fall")},
        "fall_trial_window_counts": dict(sorted(fall_counts.items())),
        "limited_trials": limited_trials, "review_trials": to_review,
    }
    if different_options:
        selection_manifest["per_person"] = different_options
    if override_limits:
        selection_manifest["override_max_fall_windows"] = {
            f"p{person_id}/{trial_id}": limit for (person_id, trial_id), limit in sorted(override_limits.items())
        }
    if any(options["strict_fall"] for options in person_options.values()):
        selection_manifest["strict_fall"] = {
            "enabled_by_default": default_options["strict_fall"],
            "require_full_event": True, "max_pre_cue_ratio": PRE_CUE_RATIO_WARN,
            "ignore_initial_seconds": PRE_CUE_IGNORE_SEC,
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
