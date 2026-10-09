"""
DSP real-time ĐỘC LẬP (không import gì từ thư mục ai/). Các hàm bên dưới được SAO CHÉP từ ai/src/signal_processing.py;
hai bản phải cho kết quả giống hệt -> sau khi sửa một trong hai, chạy `python replay.py --all` (trên PC, cần ai/data/processed).

Bước 1 (core 0): frame I/Q (64 sweep x 3 range bin) -> 1 cột Doppler đã đổi dB (64 số) = ColumnExtractor.
Chuỗi xử lý: DC removal -> Hamming + FFT theo sweep -> năng lượng -> cộng range bin -> dB.
Bước 2 (core 1, tạo ảnh cho model) nằm ở spectrogram.py.
"""
import numpy as np

# Thông số radar (khớp xm125.py và data_acquisition.py lúc thu)
FRAME_RATE = 10.0           # Hz
N_FFT = 64                  # = sweeps_per_frame
SWEEP_RATE = 2800.0         # Hz
WAVELENGTH = 3e8 / 60.5e9   # m, radar A121 60.5 GHz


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
    """1 frame I/Q -> 1 cột Doppler (N_FFT,)."""
    return aggregate_range(fft_per_frame(remove_dc(frame), window, N_FFT))


def velocity_axis() -> np.ndarray:
    """Vận tốc (m/s) của từng bin Doppler sau fftshift (~ -3.47..+3.36, bước 0.108); âm = tiến lại gần radar."""
    return np.fft.fftshift(np.fft.fftfreq(N_FFT, d=1.0 / SWEEP_RATE)) * WAVELENGTH / 2.0


def to_db(power: np.ndarray) -> np.ndarray:
    """Năng lượng -> dB, từng phần tử độc lập nên dB từng cột rồi xếp lại == dB cả window."""
    return 10 * np.log10(power + 1e-12)


class ColumnExtractor:
    """column(frame) -> cột Doppler dB (N_FFT,). frame: complex (n_sweeps, n_bins) của 1 frame radar."""

    def __init__(self, n_sweeps: int = N_FFT):
        self.hamming = np.hamming(n_sweeps)

    def column(self, frame: np.ndarray) -> np.ndarray:
        return to_db(doppler_column(frame, self.hamming))
