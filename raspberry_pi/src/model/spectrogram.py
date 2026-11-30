"""
Tạo ảnh cho model (core 1), ĐỘC LẬP với ai/ (bản SAO CHÉP từ ai/src/signal_processing.py; sửa một bên thì chạy `replay.py --all`).
  WindowImager: gom 64 cột dB (từ dsp.ColumnExtractor), cứ mỗi STRIDE cột mới -> ảnh 224x224 cho model.
Mỗi window: 64 cột -> cắt percentile 1-99% -> min-max [0, 1] -> lật trục vận tốc -> resize 224 bicubic.
OnlineSpectrogram = dsp.ColumnExtractor + WindowImager trong cùng 1 process (main.run, replay.py).
"""
from collections import deque

import cv2
import numpy as np

from ..sensor.dsp import N_FFT, ColumnExtractor

WINDOW_SIZE = 64            # frame / window = 6.4 s
STRIDE = 5                  # bước trượt = 0.5 s
RESIZE_TO = 224             # khớp input MobileNetV2
CLIP_PERCENTILES = (1.0, 99.0)


def normalize_window(spec_db: np.ndarray) -> np.ndarray:
    """Cắt percentile 1-99% rồi min-max về [0, 1] cho từng window."""
    vmin, vmax = np.percentile(spec_db, CLIP_PERCENTILES[0]), np.percentile(spec_db, CLIP_PERCENTILES[1])
    return np.clip((np.clip(spec_db, vmin, vmax) - vmin) / max(vmax - vmin, 1e-9), 0.0, 1.0)


def window_to_image(spec_db: np.ndarray) -> np.ndarray:
    """dB (N_FFT x WINDOW_SIZE) -> ảnh [0, 1] float32 224x224 (vận tốc dương ở trên)."""
    image = normalize_window(spec_db)
    return np.clip(cv2.resize(np.flipud(image).astype(np.float32), (RESIZE_TO, RESIZE_TO),
                              interpolation=cv2.INTER_CUBIC), 0.0, 1.0)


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
