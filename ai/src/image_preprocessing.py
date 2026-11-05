"""
Bước 1 - Tạo spectrogram từ dữ liệu thô (.h5) và cắt MỌI window (chưa lọc).

Với mỗi trial trong data/raw/person_<id>/metadata.csv (quy trình thu 12 s, có bíp báo động tác):
  DSP (signal_processing.py): DC removal -> FFT theo sweep -> năng lượng -> cộng 3 range bin
  -> ma trận năng lượng Doppler (n_frames x 64 bin vận tốc).
  Mặc định cắt window 64 frame (6.4 s), bước 10 frame (1 s) -> 6 window/trial.
  start_frame = window_id x stride; --stride-sec 0.5 để cắt lưới 0.5 s vào thư mục riêng.
  Mỗi window: dB -> cắt percentile 1-99% -> min-max về [0, 1] -> resize 224x224 -> .npy (train) + .png (xem).

Bỏ qua: trial trong data/processed/person_<id>/exclude.csv (trial_id,reason; ghi tay) và person thu theo
quy trình cũ (metadata không có cột action_cue_sec). data/raw/ chỉ chứa dữ liệu thu (.h5 + metadata.csv).

Đầu ra (data/processed/):
  - person_<id>/<trial>/<trial>_FULLTRIAL.npy/.png : năng lượng Doppler toàn trial (n_frames x 64) + ảnh xem
  - person_<id>/<trial>/<trial>_spec_00kk.npy/.png : mọi window (mặc định 6/trial)
  - trials.csv  : 1 dòng/trial: nhãn, thời điểm bíp, đường dẫn FULLTRIAL
  - windows.csv : 1 dòng/window, CHƯA có cột selected (bước 2 ghi thêm)

Bước tiếp theo: window_selection.py (lọc window chứa động tác, ghi cột selected vào windows.csv).
Chạy:  python image_preprocessing.py            (mọi person)
       python image_preprocessing.py --persons 1
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding='utf-8')

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from signal_processing import (
    load_iq_frames, compute_doppler_columns, build_spectrogram, window_to_image, to_db, velocity_axis,
    FRAME_RATE, WINDOW_SIZE, STRIDE,
)

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_ROOT = PROJECT_DIR / "data" / "raw"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "data" / "processed"
TRIALS_FILENAME = "trials.csv"
METADATA_KEYS = ["trial_id", "person_id", "label", "posture", "direction", "activity", "action_cue_sec"]
TRIAL_FIELDS = METADATA_KEYS + ["n_frames", "fulltrial_npy", "fulltrial_png", "distance_m", "facing"]
WINDOWS_FILENAME = "windows.csv"
WINDOW_FIELDS = ["trial_id", "person_id", "window_id", "start_frame", "npy_path", "png_path", "label", "posture",
                 "direction", "activity", "action_cue_sec"]


def save_full_trial_image(doppler_columns: np.ndarray, out_path: Path, trial_id: str):
    full_spec_db = 10 * np.log10(doppler_columns.T + 1e-12)
    v = velocity_axis()
    plt.figure(figsize=(10, 4))
    plt.imshow(full_spec_db, aspect="auto", origin="lower", cmap="viridis",
               extent=[0, doppler_columns.shape[0] / FRAME_RATE, v[0], v[-1]],
               vmin=np.percentile(full_spec_db, 1), vmax=np.percentile(full_spec_db, 99))
    plt.colorbar(label="Energy (dB)")
    plt.title(f"Full-trial spectrogram: {trial_id}")
    plt.xlabel("Time (s)")
    plt.ylabel("Velocity (m/s)")
    plt.tight_layout()
    plt.savefig(str(out_path), dpi=150)
    plt.close()


def save_window(spec: np.ndarray, name: str, out_dir: Path):
    """spec: năng lượng (N_FFT x WINDOW_SIZE), đổi sang dB bằng to_db -> ảnh chuẩn hóa 224x224 (signal_processing.window_to_image), lưu .npy + .png."""
    resized = window_to_image(to_db(spec))
    npy_path, png_path = out_dir / f"{name}.npy", out_dir / f"{name}.png"
    np.save(str(npy_path), resized)
    cv2.imwrite(str(png_path), cv2.applyColorMap((resized * 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS))
    return npy_path, png_path


def read_csv_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return [row for row in csv.DictReader(f) if row.get("trial_id")]


def process_person(person_dir: Path, out_dir: Path, stride: int = STRIDE) -> tuple[list[dict], list[dict]]:
    rows = read_csv_rows(person_dir / "metadata.csv")
    if not rows:
        print(f"[BỎ QUA] {person_dir.name}: không có metadata.csv")
        return [], []
    if "action_cue_sec" not in rows[0]:
        print(f"[BỎ QUA] {person_dir.name}: thu theo quy trình cũ (không có cột action_cue_sec)")
        return [], []
    excluded = {r["trial_id"].strip() for r in read_csv_rows(out_dir / person_dir.name / "exclude.csv")}
    rows = [r for r in rows if r["trial_id"] not in excluded and r.get("h5_filename")]
    print(f"\n{person_dir.name}: {len(rows)} trial (loại {len(excluded)} theo exclude.csv)")

    trials, windows = [], []
    for i, row in enumerate(rows, 1):
        trial_id = row["trial_id"]
        h5_path = person_dir / row["h5_filename"]
        if not h5_path.is_file():
            print(f"  [BỎ QUA] Không tìm thấy {h5_path.as_posix()}")
            continue
        trial_dir = out_dir / person_dir.name / trial_id
        trial_dir.mkdir(parents=True, exist_ok=True)
        doppler_columns = compute_doppler_columns(load_iq_frames(str(h5_path)))
        npy_path = trial_dir / f"{trial_id}_FULLTRIAL.npy"
        png_path = trial_dir / f"{trial_id}_FULLTRIAL.png"
        np.save(npy_path, doppler_columns)
        save_full_trial_image(doppler_columns, png_path, trial_id)
        trial = {**{k: row.get(k, "") for k in METADATA_KEYS},
                 "n_frames": len(doppler_columns),
                 "fulltrial_npy": npy_path.relative_to(out_dir).as_posix(),
                 "fulltrial_png": png_path.relative_to(out_dir).as_posix(),
                 "distance_m": row.get("distance_m", ""), "facing": row.get("facing", "")}
        trials.append(trial)

        specs = build_spectrogram(doppler_columns, stride=stride)
        for idx, spec in enumerate(specs):
            win_npy, win_png = save_window(spec, f"{trial_id}_spec_{idx:04d}", trial_dir)
            windows.append({**{k: trial[k] for k in WINDOW_FIELDS if k in trial}, "window_id": idx, "start_frame": idx * stride,
                            "npy_path": win_npy.relative_to(out_dir).as_posix(),
                            "png_path": win_png.relative_to(out_dir).as_posix()})
        print(f"  [{i:3d}/{len(rows)}] {trial_id:32s} {len(doppler_columns)} frame | {len(specs)} window",
              flush=True)
    return trials, windows


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="Bước 1: spectrogram toàn trial từ dữ liệu thô")
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT, help="Thư mục chứa person_<id>")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_DIR, help="Thư mục dataset đầu ra")
    parser.add_argument("--persons", nargs="+", default=None, help="Chỉ xử lý các person_id này (mặc định: tất cả)")
    parser.add_argument("--stride-sec", type=float, choices=(0.5, 1.0), default=STRIDE / FRAME_RATE,
                        help="Bước trượt theo giây (mặc định 1); dùng thư mục --out riêng cho mỗi bước trượt")
    args = parser.parse_args()

    out_dir = args.out.resolve()
    stride = int(round(args.stride_sec * FRAME_RATE))
    manifest_path = out_dir / "dataset.json"
    if manifest_path.is_file():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if previous["stride_frames"] != stride:
            parser.error(f"{out_dir} đã chứa dataset stride khác; chọn thư mục --out riêng")
    elif (out_dir / WINDOWS_FILENAME).is_file():
        old_windows = read_csv_rows(out_dir / WINDOWS_FILENAME)
        old_steps = [int(b["start_frame"]) - int(a["start_frame"]) for a, b in zip(old_windows, old_windows[1:])
                     if (a["person_id"], a["trial_id"]) == (b["person_id"], b["trial_id"])]
        if old_steps and set(old_steps) != {stride}:
            parser.error(f"{out_dir} đã chứa dataset stride khác; chọn thư mục --out riêng")
    out_dir.mkdir(parents=True, exist_ok=True)
    person_dirs = sorted(d for d in args.data_root.resolve().glob("person_*") if d.is_dir())
    if args.persons:
        person_dirs = [d for d in person_dirs if d.name.replace("person_", "") in args.persons]
    if not person_dirs:
        raise FileNotFoundError(f"Không tìm thấy person_* phù hợp trong {args.data_root}")

    trials, windows = [], []
    for person_dir in person_dirs:
        person_trials, person_windows = process_person(person_dir, out_dir, stride)
        trials += person_trials
        windows += person_windows
    write_csv(out_dir / TRIALS_FILENAME, trials, TRIAL_FIELDS)
    write_csv(out_dir / WINDOWS_FILENAME, windows, WINDOW_FIELDS)
    manifest_path.write_text(json.dumps({"frame_rate_hz": FRAME_RATE, "window_frames": WINDOW_SIZE,
                                        "window_sec": WINDOW_SIZE / FRAME_RATE, "stride_frames": stride,
                                        "stride_sec": args.stride_sec,
                                        "persons": sorted({t["person_id"] for t in trials}),
                                        "n_trials": len(trials), "n_windows": len(windows)},
                                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nHoàn tất: {len(trials)} trial "
          f"({sum(t['label'] == 'fall' for t in trials)} fall / {sum(t['label'] == 'non-fall' for t in trials)} non-fall)"
          f", {len(windows)} window (chưa lọc)")
    print(f"  Danh sách: {(out_dir / TRIALS_FILENAME).as_posix()}, {(out_dir / WINDOWS_FILENAME).as_posix()}")
    print("  Bước tiếp theo: python window_selection.py")


if __name__ == "__main__":
    main()
