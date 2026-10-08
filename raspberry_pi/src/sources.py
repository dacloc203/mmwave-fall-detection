"""Nguồn frame I/Q: iterable trả về frame complex (n_sweeps, n_bins). Hiện có FileSource (phát lại .h5); radar thật: xm125.py."""
import time
from pathlib import Path

import numpy as np

from dsp import FRAME_RATE

PI_ROOT = Path(__file__).resolve().parent.parent          # thư mục raspberry_pi/
DEV_RAW = PI_ROOT.parent / "ai" / "data" / "raw"          # CHỈ là chỗ chứa dữ liệu khi phát triển trên PC (không import code)


def resolve_h5(target: str) -> Path:
    """Đường dẫn .h5, hoặc 'person_N/trial_id' (tìm trong ai/data/raw khi làm trên PC)."""
    path = Path(target)
    return path if path.suffix == ".h5" else DEV_RAW / f"{target}.h5"


def load_iq_frames(h5_path: str) -> np.ndarray:
    """Đọc file .h5 của Acconeer (structured int16 real/imag) -> complex64, shape (n_frames, n_sweeps, n_bins)."""
    import h5py   # chỉ cần khi phát lại file; chạy radar thật không cần
    with h5py.File(h5_path, "r") as f:
        raw = f["sessions"]["session_0"]["group_0"]["entry_0"]["result"]["frame"][()]
    return raw["real"].astype(np.float32) + 1j * raw["imag"].astype(np.float32)


class FileSource:
    """Phát lại .h5 từng frame; realtime=True chờ 1/FRAME_RATE giây mỗi frame như radar thật."""

    def __init__(self, h5_path: Path, realtime: bool = False):
        self.frames, self.realtime = load_iq_frames(str(h5_path)), realtime

    def __iter__(self):
        start = time.perf_counter()
        for i, frame in enumerate(self.frames):
            if self.realtime:
                time.sleep(max(0.0, start + i / FRAME_RATE - time.perf_counter()))
            yield frame
