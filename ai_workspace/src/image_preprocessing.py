"""
Batch preprocessing cho toàn bộ dataset thu bằng data_acquisition.py.

Cấu trúc dữ liệu (theo data_acquisition.py):
    DATA_ROOT/
      person_<id>/
        metadata.csv          (trial_id, person_id, label, posture, direction,
                    activity, record_start_iso, record_duration_sec,
                    h5_filename, frame_count, expected_frame_count, note)
        baseline.h5
        baseline_energy.json
        fall_standing_forward_001.h5
        nonfall_walking_001.h5
        ...

Với mỗi person_<id>:
  1. Tính baseline energy THẬT từ baseline.h5 bằng compute_baseline_energy()
     (đã có sẵn trong signal_processing.py, chạy đúng pipeline DSP + sliding window).
  2. Lặp qua từng row trong metadata.csv, chạy DSP cho từng file .h5,
     cắt sliding window (window_size=64, stride=10), normalize PER-WINDOW
     (không dùng percentile toàn session nữa), lưu .npy + .png.
  3. Ghi energy_report.csv: energy tuyến tính từng window so với baseline
     (mean/std) của chính person đó -- để xem ảnh + số liệu cùng lúc, quyết
     định giữ/loại.
  4. Xuất 1 ảnh full-trial (toàn bộ doppler_columns) cho mỗi file .h5.

CHẠY:
    python image_preprocessing.py

Mặc định đọc dữ liệu raw từ ./data-raw và ghi kết quả vào ./data_processed,
tính tương đối theo thư mục chứa file này. Có thể ghi đè bằng --data-root và --out.
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import csv
import argparse
from pathlib import Path
import numpy as np
import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from signal_processing import (
    load_iq_frames, causal_maf, remove_dc, fft_per_frame, aggregate_range,
    build_spectrogram, MAF_WINDOW, N_FFT, FRAME_RATE, SWEEP_RATE, WAVELENGTH,
    compute_window_energy, compute_baseline_energy,
)

# ---------------------------------------------------------------
# THAM SỐ
# ---------------------------------------------------------------
WINDOW_SIZE = 64      # số frame / spectrogram (trục thời gian)
STRIDE = 10           # khớp thiết kế 1s/spectrogram (10Hz frame rate)
RESIZE_TO = 224       # kích thước ảnh cuối, khớp input MobileNetV2

METADATA_FILENAME = "metadata.csv"
BASELINE_FILENAME = "baseline.h5"
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_ROOT = PROJECT_DIR / "data-raw"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "data_processed"


# ---------------------------------------------------------------
# DSP: chạy lại pipeline cho 1 file .h5 -> doppler_columns
# ---------------------------------------------------------------
def compute_doppler_columns(h5_path: Path) -> np.ndarray:
    print(f"  Đọc file: {h5_path.as_posix()}")
    iq_raw = load_iq_frames(str(h5_path))
    n_frames, n_sweeps, n_bins = iq_raw.shape
    print(f"  Shape raw IQ: {iq_raw.shape}, dtype: {iq_raw.dtype}")

    iq_dc_removed = np.zeros_like(iq_raw)
    for i in range(n_frames):
        iq_dc_removed[i] = remove_dc(iq_raw[i])

    iq_maf = causal_maf(iq_dc_removed, L=MAF_WINDOW)

    window = np.hamming(n_sweeps)
    doppler_columns = []
    for i in range(n_frames):
        frame = iq_maf[i]
        spectrum_per_bin = fft_per_frame(frame, window, N_FFT)
        doppler_col = aggregate_range(spectrum_per_bin)
        doppler_columns.append(doppler_col)
    doppler_columns = np.array(doppler_columns)  # (n_frames, N_FFT)
    print(f"  doppler_columns shape: {doppler_columns.shape}")
    return doppler_columns


# ---------------------------------------------------------------
# NORMALIZE PER-WINDOW (PERCENTILE CLIPPING + MIN-MAX)
# ---------------------------------------------------------------
def normalize_window_per_window(spec_db: np.ndarray, low_pct: float = 1.0, high_pct: float = 99.0) -> np.ndarray:
    """
    Thực hiện Percentile Clipping (mặc định 1%-99%) rồi Min-Max Scaling về [0.0, 1.0] cho từng window.
    - low_pct, high_pct: Ngưỡng percentile cắt nhiễu ngoại lệ (outliers).
    """
    if low_pct > 0.0 or high_pct < 100.0:
        vmin = np.percentile(spec_db, low_pct)
        vmax = np.percentile(spec_db, high_pct)
    else:
        vmin = spec_db.min()
        vmax = spec_db.max()

    # Clip các giá trị cực trị nằm ngoài khoảng [vmin, vmax]
    spec_clipped = np.clip(spec_db, vmin, vmax)

    # Min-Max Scaling về [0, 1]
    denom = (vmax - vmin) if (vmax - vmin) > 1e-9 else 1e-9
    spec_norm = (spec_clipped - vmin) / denom
    return np.clip(spec_norm, 0.0, 1.0)


def save_spectrogram(spec_norm: np.ndarray, name: str, out_dir: Path, resize_to: int):
    spec_norm_flipped = np.flipud(spec_norm)

    resized = cv2.resize(spec_norm_flipped.astype(np.float32), (resize_to, resize_to),
                          interpolation=cv2.INTER_CUBIC)
    resized = np.clip(resized, 0.0, 1.0)

    npy_path = out_dir / f"{name}.npy"
    np.save(str(npy_path), resized)

    img_uint8 = (resized * 255).astype(np.uint8)
    img_color = cv2.applyColorMap(img_uint8, cv2.COLORMAP_VIRIDIS)
    png_path = out_dir / f"{name}.png"
    cv2.imwrite(str(png_path), img_color)

    return npy_path, png_path


# ---------------------------------------------------------------
# Ảnh full-trial
# ---------------------------------------------------------------
def save_full_trial_image(doppler_columns: np.ndarray, out_path: Path, trial_id: str):
    n_frames = doppler_columns.shape[0]
    full_spec_db = 10 * np.log10(doppler_columns.T + 1e-12)  # (N_FFT, n_frames)

    vmin_val = np.percentile(full_spec_db, 2)
    vmax_val = np.percentile(full_spec_db, 98)

    freqs = np.fft.fftshift(np.fft.fftfreq(N_FFT, d=1.0 / SWEEP_RATE))
    velocities = freqs * WAVELENGTH / 2.0

    plt.figure(figsize=(10, 4))
    plt.imshow(
        full_spec_db, aspect='auto', origin='lower', cmap='viridis',
        extent=[0, n_frames / FRAME_RATE, velocities[0], velocities[-1]],
        vmin=vmin_val, vmax=vmax_val
    )
    plt.colorbar(label="Energy (dB)")
    plt.title(f"Full-trial spectrogram: {trial_id}")
    plt.xlabel("Time (s)")
    plt.ylabel("Velocity (m/s)")
    plt.tight_layout()
    plt.savefig(str(out_path), dpi=150)
    plt.close()


# ---------------------------------------------------------------
# Xử lý 1 person
# ---------------------------------------------------------------
def process_person(person_dir: Path, out_dir: Path, energy_writer, clip_low: float = 1.0, clip_high: float = 99.0):
    person_id = person_dir.name.replace("person_", "")
    metadata_path = person_dir / METADATA_FILENAME
    baseline_path = person_dir / BASELINE_FILENAME

    if not metadata_path.is_file():
        print(f"[BỎ QUA] Không thấy {METADATA_FILENAME} trong {person_dir.as_posix()}")
        return 0

    if baseline_path.is_file():
        print(f"\n[Person {person_id}] Tính baseline từ {baseline_path.as_posix()} ...")
        baseline_stats = compute_baseline_energy(str(baseline_path))
        print(f"  Baseline: mean={baseline_stats['mean']:.4f}, "
              f"std={baseline_stats['std']:.4f}, n_windows={baseline_stats['n_windows']}")
    else:
        print(f"[CẢNH BÁO] Không có {BASELINE_FILENAME} cho person_{person_id}, "
              f"bỏ qua so sánh baseline (vẫn xử lý ảnh bình thường).")
        baseline_stats = {"mean": None, "std": None, "n_windows": 0}

    with open(metadata_path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"  Đọc được {len(rows)} trial từ {metadata_path.as_posix()}")

    total_saved = 0
    for row in rows:
        total_saved += process_trial(row, person_dir, out_dir, baseline_stats, energy_writer, clip_low, clip_high)

    return total_saved


def process_trial(row: dict, person_dir: Path, out_dir: Path, baseline_stats: dict, energy_writer,
                  clip_low: float = 1.0, clip_high: float = 99.0):
    trial_id = row.get("trial_id", "unknown")
    h5_filename = row.get("h5_filename")
    if not h5_filename:
        print(f"[BỎ QUA] Row thiếu h5_filename: {row}")
        return 0
    h5_path = person_dir / h5_filename

    if not h5_path.is_file():
        print(f"[BỎ QUA] Không tìm thấy file: {h5_path.as_posix()}")
        return 0

    trial_out_dir = out_dir / person_dir.name / trial_id
    trial_out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n=== Trial {trial_id} ({h5_filename}) ===")
    doppler_columns = compute_doppler_columns(h5_path)

    full_img_path = trial_out_dir / f"{trial_id}_FULLTRIAL.png"
    save_full_trial_image(doppler_columns, full_img_path, trial_id)
    print(f"  Đã lưu ảnh full-trial: {full_img_path.as_posix()}")

    spectrograms = build_spectrogram(doppler_columns, window_size=WINDOW_SIZE, stride=STRIDE)
    print(f"  Tạo được {len(spectrograms)} spectrogram window (stride={STRIDE}).")

    if len(spectrograms) == 0:
        print(f"[CẢNH BÁO] Trial {trial_id} không đủ frame để tạo window nào.")
        return 0

    saved_count = 0
    for idx, spec in enumerate(spectrograms):
        energy_linear = compute_window_energy(spec)

        spec_db = 10 * np.log10(spec + 1e-12)
        spec_norm = normalize_window_per_window(spec_db, low_pct=clip_low, high_pct=clip_high)

        name = f"{trial_id}_spec_{idx:04d}"
        npy_path, png_path = save_spectrogram(spec_norm, name, trial_out_dir, RESIZE_TO)
        saved_count += 1

        # Lưu đường dẫn tương đối (relative path) trong CSV để máy khác dùng không bị lỗi
        rel_npy_path = npy_path.relative_to(out_dir).as_posix()
        rel_png_path = png_path.relative_to(out_dir).as_posix()

        baseline_mean = baseline_stats.get("mean")
        baseline_std = baseline_stats.get("std")
        if baseline_mean is not None:
            delta_vs_baseline = energy_linear - baseline_mean
            z_score = (energy_linear - baseline_mean) / baseline_std if baseline_std else None
        else:
            delta_vs_baseline = None
            z_score = None

        energy_writer.writerow({
            "trial_id": trial_id,
            "person_id": row.get("person_id", ""),
            "window_idx": idx,
            "npy_path": rel_npy_path,
            "png_path": rel_png_path,
            "label": row.get("label", ""),
            "posture": row.get("posture", ""),
            "direction": row.get("direction", ""),
            "activity": row.get("activity", ""),
            "energy_linear": energy_linear,
            "baseline_mean": baseline_mean,
            "baseline_std": baseline_std,
            "delta_vs_baseline": delta_vs_baseline,
            "z_score": z_score,
        })

    print(f"  Đã lưu {saved_count} spectrogram (.npy + .png) cho trial {trial_id}.")
    return saved_count


# ---------------------------------------------------------------
# MAIN: orchestration
# ---------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Batch image preprocessing cho toàn bộ dataset")
    parser.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT),
                         help=f"Thư mục gốc chứa person_<id> (mặc định: {DEFAULT_DATA_ROOT})")
    parser.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR),
                         help=f"Thư mục xuất ảnh/npy/report (mặc định: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("--clip-low", type=float, default=1.0, help="Lower percentile cho clipping (default: 1.0)")
    parser.add_argument("--clip-high", type=float, default=99.0, help="Upper percentile cho clipping (default: 99.0)")
    args = parser.parse_args()

    data_root = Path(args.data_root).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    person_dirs = sorted([d for d in data_root.glob("person_*") if d.is_dir()])
    if not person_dirs:
        raise FileNotFoundError(f"Không tìm thấy folder person_* nào trong {data_root.as_posix()}")
    print(f"Tìm thấy {len(person_dirs)} person folder: {[d.name for d in person_dirs]}")

    energy_report_path = out_dir / "energy_report.csv"
    fieldnames = [
        "trial_id", "person_id", "window_idx", "npy_path", "png_path",
        "label", "posture", "direction", "activity",
        "energy_linear", "baseline_mean", "baseline_std", "delta_vs_baseline", "z_score",
    ]

    total_saved = 0
    with open(energy_report_path, "w", encoding="utf-8", newline="") as f:
        energy_writer = csv.DictWriter(f, fieldnames=fieldnames)
        energy_writer.writeheader()

        for person_dir in person_dirs:
            total_saved += process_person(person_dir, out_dir, energy_writer,
                                          clip_low=args.clip_low, clip_high=args.clip_high)

    print(f"\nHoàn tất toàn bộ dataset.")
    print(f"  Tổng số spectrogram đã lưu: {total_saved}")
    print(f"  Energy report: {energy_report_path.as_posix()}")
    print(f"  Thư mục xuất: {out_dir.as_posix()}")


if __name__ == "__main__":
    main()
