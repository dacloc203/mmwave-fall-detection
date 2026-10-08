"""
DSP real-time: nhận từng frame I/Q (64 sweep x 3 range bin), giữ bộ đệm 64 cột Doppler, cứ mỗi STRIDE frame mới
trả về 1 ảnh 224x224 cho model. Dùng CHUNG hàm với lúc train (ai/src/signal_processing.py) nên ảnh giống hệt
ảnh trong data/processed (đã kiểm chứng bằng replay.py --verify).
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np

# signal_processing.py nằm cạnh file này khi triển khai trên Pi; trên PC lấy từ ai/src
_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parent.parent / "ai" / "src"):
    if (_p / "signal_processing.py").exists():
        sys.path.insert(0, str(_p))
        break
import signal_processing as sp


class OnlineSpectrogram:
    """push(frame) -> ảnh [0,1] float32 224x224 khi đủ WINDOW_SIZE frame và đến bước trượt, ngược lại None."""

    def __init__(self, window_size: int = sp.WINDOW_SIZE, stride: int = sp.STRIDE, n_sweeps: int = 64):
        self.window_size, self.stride = window_size, stride
        self.hamming = np.hamming(n_sweeps)
        self.columns = deque(maxlen=window_size)
        self.n_frames = 0

    def push(self, frame: np.ndarray):
        """frame: complex (n_sweeps, n_bins) của 1 frame radar."""
        self.columns.append(sp.doppler_column(frame, self.hamming))
        self.n_frames += 1
        if len(self.columns) < self.window_size or (self.n_frames - self.window_size) % self.stride:
            return None
        return sp.window_to_image(np.stack(self.columns, axis=1))
