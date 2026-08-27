"""
Module DSP dùng chung cho toàn bộ pipeline xử lý radar (import lại ở
image_preprocessing.py và các script khác cần dùng lại logic DSP này).
"""

import h5py
import numpy as np
import matplotlib.pyplot as plt
import sys
sys.stdout.reconfigure(encoding='utf-8')

# ---------------------------------------------------------------
# 0. THAM SỐ
# ---------------------------------------------------------------
H5_PATH = "D:/Acconeer/portable_exploration_tool/data/gg.h5"   # <-- sửa đường dẫn thật của bạn

FRAME_RATE = 10.0          # Hz, theo config record
MAF_WINDOW = 5              # số frame dùng cho moving average filter (causal, trục frame)

N_FFT = 64
SWEEP_RATE = 2000.0         # Hz, fast-time sampling rate (sweep rate trong 1 frame)
WAVELENGTH = 3e8 / 60.5e9   # radar A121, 60.5 GHz

DC_EXCLUDE_WIDTH = 3        # số bin mỗi bên quanh DC (vận tốc=0) bị loại khi tính energy


# ---------------------------------------------------------------
# 1. ĐỌC FILE H5
# ---------------------------------------------------------------
def load_iq_frames(h5_path: str) -> np.ndarray:
    """
    Đọc structured array (real, imag) int16 từ session/entry_0,
    trả về complex64 array shape (n_frames, n_sweeps, n_bins).
    """
    with h5py.File(h5_path, "r") as f:
        raw = f["sessions"]["session_0"]["group_0"]["entry_0"]["result"]["frame"][()]

    real = raw["real"].astype(np.float32)
    imag = raw["imag"].astype(np.float32)
    iq = real + 1j * imag  # complex64, shape (n_frames, n_sweeps, n_bins)
    return iq

# ---------------------------------------------------------------
# 2. DSP PIPELINE
# ---------------------------------------------------------------

def remove_dc(frame: np.ndarray) -> np.ndarray:
    """Mean subtraction (DC removal) trên trục sweep, trong từng frame.
    frame: (n_sweeps, n_bins)"""
    return frame - frame.mean(axis=0, keepdims=True)

def causal_maf(iq_raw: np.ndarray, L: int = 5) -> np.ndarray:
    """Causal MAF trên trục FRAME (slow-time dài), áp TRƯỚC FFT.
    Giữ nguyên trục sweep và range bin."""
    out = np.empty_like(iq_raw)
    for i in range(iq_raw.shape[0]):
        start = max(0, i - L + 1)
        out[i] = iq_raw[start:i + 1].mean(axis=0)
    return out

def fft_per_frame(frame: np.ndarray, window: np.ndarray, n_fft: int) -> np.ndarray:
    """FFT trên trục sweep, cho TỪNG range bin, two-sided.
    frame: (n_sweeps, n_bins) đã qua DC removal.
    Trả về magnitude^2 (energy), shape (n_fft, n_bins)."""
    windowed = frame * window[:, None]  # Hamming áp lên trục sweep
    spectrum = np.fft.fft(windowed, n=n_fft, axis=0)  # (n_fft, n_bins) complex
    spectrum = np.fft.fftshift(spectrum, axes=0)
    return np.abs(spectrum) ** 2  # energy, (n_fft, n_bins)


def get_dc_exclusion_mask(n_fft: int, exclude_width: int = DC_EXCLUDE_WIDTH) -> np.ndarray:
    """Trả về mask boolean (n_fft,) -- True = giữ lại, False = loại (vùng quanh DC bin).
    DC bin (vận tốc=0) nằm giữa phổ sau fftshift, tức index n_fft//2."""
    dc_bin = n_fft // 2
    mask = np.ones(n_fft, dtype=bool)
    mask[dc_bin - exclude_width: dc_bin + exclude_width + 1] = False
    return mask


def aggregate_range(spectrum_per_bin: np.ndarray, exclude_dc: bool = True,
                     dc_exclude_width: int = DC_EXCLUDE_WIDTH) -> np.ndarray:
    """Range bin aggregation SAU FFT, trên energy/magnitude.
    spectrum_per_bin: (n_fft, n_bins) -> (n_fft,)

    exclude_dc=True (mặc định): tổng theo trục range bin như cũ, KHÔNG đụng tới
    trục Doppler/velocity -- DC bin (vận tốc=0) vẫn còn nguyên trong output.
    Việc loại DC bin áp dụng ở bước SAU, khi tính energy tổng hợp cho cả window
    (xem compute_window_energy), không áp ở đây để không làm thay đổi shape
    (n_fft,) mà build_spectrogram/ảnh cuối cùng đang dùng.
    """
    return spectrum_per_bin.sum(axis=1)


def build_spectrogram(doppler_columns: np.ndarray, window_size: int = 64, stride: int = 10):
    """Sliding window qua chuỗi frame (có overlap qua stride) -> stack thành ảnh 2D."""
    spectrograms = []
    for start in range(0, len(doppler_columns) - window_size + 1, stride):
        spec = np.stack(doppler_columns[start:start + window_size], axis=1)  # (n_fft, window_size)
        spectrograms.append(spec)
    return spectrograms


# ---------------------------------------------------------------
# 3. ENERGY THAM CHIẾU (tuyến tính, TRƯỚC log-scale, TRƯỚC normalize)
#    Dùng để hiển thị con số kèm ảnh khi xem bằng mắt -- KHÔNG dùng để tự động
#    gán nhãn (đã quyết định lọc bằng mắt thay cho ngưỡng tự động).
# ---------------------------------------------------------------
def compute_window_energy(spec: np.ndarray, exclude_dc: bool = True,
                           dc_exclude_width: int = DC_EXCLUDE_WIDTH) -> float:
    """
    spec: (N_FFT, window_size), giá trị energy TUYẾN TÍNH (chưa log, chưa normalize)
    -- chính là 1 phần tử trong list trả về bởi build_spectrogram().

    Trả về 1 số thực: trung bình energy trên các bin Doppler có vận tốc đáng kể
    (loại DC bin nếu exclude_dc=True), tính trên toàn bộ window.
    """
    n_fft = spec.shape[0]
    if exclude_dc:
        mask = get_dc_exclusion_mask(n_fft, dc_exclude_width)
        spec = spec[mask, :]
    return float(np.mean(spec))


def compute_baseline_energy(h5_path: str, exclude_dc: bool = True,
                             dc_exclude_width: int = DC_EXCLUDE_WIDTH) -> dict:
    """
    Đọc file baseline.h5, chạy qua đúng pipeline DSP (DC removal -> MAF -> FFT ->
    aggregate_range), rồi cắt sliding window (window_size=64, stride=4 -- GIỐNG
    HỆT tham số dùng khi build spectrogram cho fall/non-fall, để so sánh công bằng).

    Trả về dict {mean, std, n_windows} tính trên energy TUYẾN TÍNH của các window
    baseline -- dùng làm mốc (baseline_mean, baseline_std) khi xem window fall/
    non-fall bằng mắt (ví dụ hiển thị: energy_window = X, so với baseline
    mean=Y, std=Z).
    """
    iq_raw = load_iq_frames(h5_path)
    n_frames, n_sweeps, n_bins = iq_raw.shape

    iq_dc_removed = np.zeros_like(iq_raw)
    for i in range(n_frames):
        iq_dc_removed[i] = remove_dc(iq_raw[i])

    iq_maf = causal_maf(iq_dc_removed, L=MAF_WINDOW)

    window = np.hamming(n_sweeps)
    doppler_columns = []
    for i in range(n_frames):
        spectrum_per_bin = fft_per_frame(iq_maf[i], window, N_FFT)
        doppler_columns.append(aggregate_range(spectrum_per_bin))
    doppler_columns = np.array(doppler_columns)  # (n_frames, N_FFT)

    spectrograms = build_spectrogram(doppler_columns, window_size=64, stride=10)
    energies = [compute_window_energy(s, exclude_dc, dc_exclude_width) for s in spectrograms]

    return {
        "mean": float(np.mean(energies)),
        "std": float(np.std(energies)),
        "n_windows": len(energies),
    }


# ---------------------------------------------------------------
# MAIN (debug / xem thử 1 file .h5 cụ thể)
# ---------------------------------------------------------------
if __name__ == "__main__":
    print(f"Đọc file: {H5_PATH}")
    iq_raw = load_iq_frames(H5_PATH)
    print(f"Shape raw IQ: {iq_raw.shape}, dtype: {iq_raw.dtype}")

    n_frames, n_sweeps, n_bins = iq_raw.shape

    # Bước 1: DC removal cho toàn bộ các frame
    iq_dc_removed = np.zeros_like(iq_raw)
    for i in range(n_frames):
        iq_dc_removed[i] = remove_dc(iq_raw[i])

    # Bước 2: Causal MAF trên trục frame
    iq_maf = causal_maf(iq_dc_removed, L=MAF_WINDOW)

    # Bước 3-4: với mỗi frame -> FFT (Hamming) -> range aggregation
    window = np.hamming(n_sweeps)
    doppler_columns = []
    for i in range(n_frames):
        frame = iq_maf[i]
        spectrum_per_bin = fft_per_frame(frame, window, N_FFT)
        doppler_col = aggregate_range(spectrum_per_bin)
        doppler_columns.append(doppler_col)

    doppler_columns = np.array(doppler_columns)  # (n_frames, N_FFT)
    print(f"Đã tạo danh sách Doppler columns, shape: {doppler_columns.shape}")

    # Bước 5: Build spectrogram 64x64 (sliding window, có overlap)
    spectrograms = build_spectrogram(doppler_columns, window_size=64, stride=10)

    # Bước 6 (MỚI): tính energy tuyến tính cho từng window, in vài mẫu đầu
    window_energies = [compute_window_energy(s) for s in spectrograms]
    print(f"  Energy trung bình toàn bộ window: {np.mean(window_energies):.4f}")
    print(f"  Energy min/max trong các window: {np.min(window_energies):.4f} / {np.max(window_energies):.4f}")

    # ---------------------------------------------------------------
    # VẼ KẾT QUẢ
    # ---------------------------------------------------------------
    freqs = np.fft.fftshift(np.fft.fftfreq(N_FFT, d=1.0 / SWEEP_RATE))
    velocities = freqs * WAVELENGTH / 2.0

    full_spec_db = 10 * np.log10(doppler_columns.T + 1e-12)  # (N_FFT, n_frames)

    vmin_val = np.percentile(full_spec_db, 2)
    vmax_val = np.percentile(full_spec_db, 98)

    print(f"full_spec_db min={full_spec_db.min():.2f} dB, "
          f"max={full_spec_db.max():.2f} dB, "
          f"mean={full_spec_db.mean():.2f} dB\n"
          f"Áp dụng vmin={vmin_val:.2f} dB, vmax={vmax_val:.2f} dB")

    plt.figure(figsize=(5, 3))
    plt.imshow(
        full_spec_db, aspect='auto', origin='lower', cmap='viridis',
        extent=[0, n_frames / FRAME_RATE, velocities[0], velocities[-1]],
        vmin=vmin_val, vmax=vmax_val
    )
    plt.colorbar(label="Energy (dB)")
    plt.title("Full Doppler Spectrogram")
    plt.xlabel("Time (s)")
    plt.ylabel("Velocity (m/s)")
    ticks = np.arange(np.floor(velocities[0]*2)/2, np.ceil(velocities[-1]*2)/2 + 0.5, 0.5)
    ticks = ticks[(ticks > -2.5) & (ticks < 2.5)]
    plt.yticks(ticks)
    plt.tight_layout()
    plt.savefig("full_spectrogram_no_threshold.png", dpi=150)
    plt.show()
