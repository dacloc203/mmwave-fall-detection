"""
Thư viện DSP dùng chung: train (image_preprocessing.py) và chạy real-time trên Raspberry Pi phải gọi
CÙNG các hàm này để ảnh đầu vào model giống hệt nhau.

Chuỗi xử lý:
  1 frame I/Q (64 sweep x 3 range bin) -> DC removal -> Hamming + FFT theo sweep -> năng lượng
  -> cộng 3 range bin -> 1 cột Doppler (64 bin vận tốc)
  64 cột liên tiếp (6.4 s) -> dB (to_db, từng phần tử) -> cắt percentile 1-99% -> min-max [0, 1] -> 224x224 (đầu vào MobileNetV2)
"""
import cv2
import h5py
import numpy as np

# Thông số radar (khớp cấu hình trong data_acquisition.py)
FRAME_RATE = 10.0           # Hz
N_FFT = 64                  # = sweeps_per_frame
SWEEP_RATE = 2800.0         # Hz, tần số lấy mẫu theo sweep trong 1 frame
WAVELENGTH = 3e8 / 60.5e9   # radar A121, 60.5 GHz

# Cắt window và tạo ảnh
WINDOW_SIZE = 64            # frame / window = 6.4 s
STRIDE = 10                 # dataset offline: bước trượt = 1 s (6 window/trial 12 s); Pi dùng 0.5 s riêng
RESIZE_TO = 224             # kích thước ảnh cuối, khớp input MobileNetV2
CLIP_PERCENTILES = (1.0, 99.0)


# ---------------------------------------------------------------
# Đọc file .h5
# ---------------------------------------------------------------
def load_iq_frames(h5_path: str) -> np.ndarray:
    """Đọc structured array (real, imag) int16 -> complex, shape (n_frames, n_sweeps, n_bins)."""
    with h5py.File(h5_path, "r") as f:
        raw = f["sessions"]["session_0"]["group_0"]["entry_0"]["result"]["frame"][()]
    return raw["real"].astype(np.float32) + 1j * raw["imag"].astype(np.float32)


# ---------------------------------------------------------------
# DSP từng frame
# ---------------------------------------------------------------
def remove_dc(frame: np.ndarray) -> np.ndarray:
    """Trừ trung bình theo trục sweep trong từng frame (loại vật tĩnh). frame: (n_sweeps, n_bins)."""
    return frame - frame.mean(axis=0, keepdims=True)


def fft_per_frame(frame: np.ndarray, window: np.ndarray, n_fft: int) -> np.ndarray:
    """Hamming + FFT theo trục sweep cho từng range bin -> năng lượng |X|^2, shape (n_fft, n_bins)."""
    spectrum = np.fft.fftshift(np.fft.fft(frame * window[:, None], n=n_fft, axis=0), axes=0)
    return np.abs(spectrum) ** 2


def aggregate_range(spectrum_per_bin: np.ndarray) -> np.ndarray:
    """Cộng năng lượng theo range bin: (n_fft, n_bins) -> (n_fft,)."""
    return spectrum_per_bin.sum(axis=1)


def doppler_column(frame: np.ndarray, window: np.ndarray) -> np.ndarray:
    """1 frame I/Q -> 1 cột Doppler (N_FFT,). Real-time trên Pi gọi hàm này cho mỗi frame mới."""
    return aggregate_range(fft_per_frame(remove_dc(frame), window, N_FFT))


def compute_doppler_columns(iq_frames: np.ndarray) -> np.ndarray:
    """(n_frames, n_sweeps, n_bins) -> (n_frames, N_FFT): năng lượng Doppler từng frame."""
    window = np.hamming(iq_frames.shape[1])
    return np.array([doppler_column(frame, window) for frame in iq_frames])


# ---------------------------------------------------------------
# Window -> ảnh đầu vào model
# ---------------------------------------------------------------
def build_spectrogram(doppler_columns: np.ndarray, window_size: int = WINDOW_SIZE, stride: int = STRIDE):
    """Cửa sổ trượt qua chuỗi cột Doppler -> list ảnh năng lượng (n_fft, window_size)."""
    return [np.stack(doppler_columns[start:start + window_size], axis=1)
            for start in range(0, len(doppler_columns) - window_size + 1, stride)]


def to_db(power: np.ndarray) -> np.ndarray:
    """Năng lượng -> dB, từng phần tử độc lập: dB từng cột rồi xếp lại == dB cả window (Pi dùng từng cột, train dùng cả ma trận)."""
    return 10 * np.log10(power + 1e-12)


def normalize_window(spec_db: np.ndarray) -> np.ndarray:
    """Cắt percentile 1-99% rồi min-max về [0, 1] cho từng window."""
    vmin, vmax = np.percentile(spec_db, CLIP_PERCENTILES[0]), np.percentile(spec_db, CLIP_PERCENTILES[1])
    return np.clip((np.clip(spec_db, vmin, vmax) - vmin) / max(vmax - vmin, 1e-9), 0.0, 1.0)


def window_to_image(spec_db: np.ndarray) -> np.ndarray:
    """dB (N_FFT x WINDOW_SIZE, qua to_db) -> ảnh [0, 1] float32 224x224 (vận tốc dương ở trên)."""
    image = normalize_window(spec_db)
    return np.clip(cv2.resize(np.flipud(image).astype(np.float32), (RESIZE_TO, RESIZE_TO),
                              interpolation=cv2.INTER_CUBIC), 0.0, 1.0)


def velocity_axis() -> np.ndarray:
    """Vận tốc (m/s) của từng bin Doppler sau fftshift; âm = tiến lại gần radar."""
    return np.fft.fftshift(np.fft.fftfreq(N_FFT, d=1.0 / SWEEP_RATE)) * WAVELENGTH / 2.0
