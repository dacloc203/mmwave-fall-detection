"""Nguồn frame I/Q: iterable trả về frame complex (n_sweeps, n_bins). FileSource phát lại .h5/.npy; Recorder ghi lại frame của nguồn bất kỳ; radar thật: xm125.py."""
import time
from pathlib import Path

import numpy as np

from .dsp import FRAME_RATE

PI_ROOT = Path(__file__).resolve().parents[2]             # thư mục raspberry_pi/
RECORDINGS = PI_ROOT / "recordings"                      # mỗi bản ghi = 1 thư mục recordings/<tên>/ (main.py --record <tên>)
DEV_RAW = PI_ROOT.parent / "ai" / "data" / "raw"          # CHỈ là chỗ chứa dữ liệu khi phát triển trên PC (không import code)


def resolve_h5(target: str) -> Path:
    """Đường dẫn .h5/.npy, hoặc 'person_N/trial_id' (tìm trong ai/data/raw khi làm trên PC)."""
    path = Path(target)
    rec = RECORDINGS / target / f"{target}.npy"
    if rec.exists():
        return rec
    return path if path.suffix in (".h5", ".npy") else DEV_RAW / f"{target}.h5"


def load_iq_frames(h5_path: str) -> np.ndarray:
    """Đọc file .h5 của Acconeer (structured int16 real/imag) hoặc .npy do Recorder ghi -> complex64, shape (n_frames, n_sweeps, n_bins)."""
    if str(h5_path).endswith(".npy"):
        return np.load(h5_path)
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


class Recorder:
    """Bọc một nguồn frame: chuyển tiếp từng frame và ghi lại; lưu ra `path` (.npy) khi close() (cũng gọi được khi Ctrl+C).
    Phát lại bằng main.py <tên bản ghi> hoặc main.py <file>.npy. Chuyển tiếp `missed` của nguồn gốc để pipeline vẫn phát hiện mất frame."""

    def __init__(self, source_factory, path):
        self.source, self.path, self.frames, self._saved = source_factory(), Path(path), [], False

    @property
    def missed(self):
        return getattr(self.source, "missed", 0)

    def __iter__(self):
        for frame in self.source:
            if frame is not None:   # None = radar đang nối lại (xm125 persistent)
                self.frames.append(frame)
            yield frame

    def close(self):
        if hasattr(self.source, "close"):
            self.source.close()
        if self._saved or not self.frames:
            return
        self._saved = True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.path, np.stack(self.frames))
        print(f"[record] saved {len(self.frames)} frames -> {self.path}", flush=True)
