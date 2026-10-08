"""
DSP real-time ĐỘC LẬP (không import gì từ thư mục ai/). Các hàm bên dưới được SAO CHÉP từ ai/src/signal_processing.py;
hai bản phải cho kết quả giống hệt -> sau khi sửa một trong hai, chạy `python replay.py --all` (trên PC, cần ai/data/processed).

Tách 2 bước để chạy ở 2 core khác nhau (hoặc ghép lại trong 1 process):
  ColumnExtractor  frame I/Q (64 sweep x 3 range bin) -> 1 cột Doppler đã đổi dB (64 số)   [core 0]
  WindowImager     gom 64 cột, cứ mỗi STRIDE cột mới -> ảnh 224x224 cho model             [core 1]
  OnlineSpectrogram = ghép hai bước trên cho chế độ đơn process (main.run, replay.py).
Chuỗi xử lý mỗi frame: DC removal -> Hamming + FFT theo sweep -> năng lượng -> cộng range bin -> dB.
Mỗi window: 64 cột -> cắt percentile 1-99% -> min-max [0, 1] -> lật trục vận tốc -> resize 224 bicubic.
"""
from collections import deque

import cv2
import numpy as np

# Thông số radar (khớp xm125.py và data_acquisition.py lúc thu)
FRAME_RATE = 10.0           # Hz
N_FFT = 64                  # = sweeps_per_frame
SWEEP_RATE = 2800.0         # Hz

# Cắt window và tạo ảnh
WINDOW_SIZE = 64            # frame / window = 6.4 s
STRIDE = 10                 # bước trượt = 1 s
RESIZE_TO = 224             # khớp input MobileNetV2
CLIP_PERCENTILES = (1.0, 99.0)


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


def to_db(power: np.ndarray) -> np.ndarray:
    """Năng lượng -> dB, từng phần tử độc lập nên dB từng cột rồi xếp lại == dB cả window."""
    return 10 * np.log10(power + 1e-12)


def normalize_window(spec_db: np.ndarray) -> np.ndarray:
    """Cắt percentile 1-99% rồi min-max về [0, 1] cho từng window."""
    vmin, vmax = np.percentile(spec_db, CLIP_PERCENTILES[0]), np.percentile(spec_db, CLIP_PERCENTILES[1])
    return np.clip((np.clip(spec_db, vmin, vmax) - vmin) / max(vmax - vmin, 1e-9), 0.0, 1.0)


def window_to_image(spec_db: np.ndarray) -> np.ndarray:
    """dB (N_FFT x WINDOW_SIZE) -> ảnh [0, 1] float32 224x224 (vận tốc dương ở trên)."""
    image = normalize_window(spec_db)
    return np.clip(cv2.resize(np.flipud(image).astype(np.float32), (RESIZE_TO, RESIZE_TO),
                              interpolation=cv2.INTER_CUBIC), 0.0, 1.0)


class ColumnExtractor:
    """column(frame) -> cột Doppler dB (N_FFT,). frame: complex (n_sweeps, n_bins) của 1 frame radar."""

    def __init__(self, n_sweeps: int = N_FFT):
        self.hamming = np.hamming(n_sweeps)

    def column(self, frame: np.ndarray) -> np.ndarray:
        return to_db(doppler_column(frame, self.hamming))


class WindowImager:
    """push(cột dB) -> ảnh [0,1] float32 224x224 khi đủ WINDOW_SIZE cột và đến bước trượt, ngược lại None."""

    def __init__(self, window_size: int = WINDOW_SIZE, stride: int = STRIDE):
        self.window_size, self.stride = window_size, stride
        self.columns = deque(maxlen=window_size)
        self.n_columns = 0

    def reset(self):
        """Bỏ bộ đệm (khi mất cột: window phải gồm các cột liên tiếp)."""
        self.columns.clear()
        self.n_columns = 0

    def push(self, column: np.ndarray):
        self.columns.append(column)
        self.n_columns += 1
        if len(self.columns) < self.window_size or (self.n_columns - self.window_size) % self.stride:
            return None
        return window_to_image(np.stack(self.columns, axis=1))


class OnlineSpectrogram:
    """push(frame) -> ảnh hoặc None (ColumnExtractor + WindowImager trong cùng process)."""

    def __init__(self, window_size: int = WINDOW_SIZE, stride: int = STRIDE, n_sweeps: int = N_FFT):
        self.extractor = ColumnExtractor(n_sweeps)
        self.imager = WindowImager(window_size, stride)

    def push(self, frame: np.ndarray):
        return self.imager.push(self.extractor.column(frame))
