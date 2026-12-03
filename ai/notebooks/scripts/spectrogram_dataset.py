"""Metadata, cửa sổ đã chọn và ảnh đầu vào MobileNetV2."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset

from radar_augmentation import AUGMENTATIONS, NATIVE_SIZE

DEFAULT_PROCESSED_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"
WINDOW_SEC = 6.4
FRAME_RATE = 10.0
STRIDE_SEC = 1.0

IMAGENET_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
IMAGENET_STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


def dataset_timing(processed_dir: Path) -> tuple[float, float]:
    """Đọc nhịp frame và độ dài cửa sổ, hỗ trợ dataset cũ chưa có manifest."""
    manifest = processed_dir / "dataset.json"
    if not manifest.is_file():
        return FRAME_RATE, WINDOW_SEC
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    frame_rate = float(metadata["frame_rate_hz"])
    window_sec = float(metadata["window_sec"])
    if not np.isfinite([frame_rate, window_sec]).all() or frame_rate <= 0 or window_sec <= 0:
        raise ValueError(f"Thông số thời gian trong {manifest} phải hữu hạn và dương")
    return frame_rate, window_sec


def load_metadata(processed_dir: Path = None):
    """Đọc data/processed/windows.csv (tạo bởi ai/src/window_selection.py). Trả về (all_windows, selected, trials).

    all_windows: mọi window (mô phỏng real-time); selected: window được chọn, selected == 1 (train/đánh giá);
    trials: 1 dòng/trial với nhãn, loại hoạt động và thời điểm động tác.
    """
    processed_dir = processed_dir or DEFAULT_PROCESSED_DIR
    frame_rate, _ = dataset_timing(processed_dir)
    all_windows = pd.read_csv(processed_dir / "windows.csv")
    # trial_id gốc (vd fall_standing_forward_001) chỉ duy nhất trong từng person -> giữ ở trial_name,
    # còn trial_id (khóa chung cho chia fold, gộp bảng, real-time) = p<person_id>_<trial_name>
    all_windows["trial_name"] = all_windows["trial_id"]
    all_windows["trial_id"] = "p" + all_windows["person_id"].astype(str) + "_" + all_windows["trial_name"]
    all_windows["label_id"] = (all_windows["label"] == "fall").astype(int)
    all_windows["npy_file"] = all_windows["npy_path"].map(lambda p: str(processed_dir / p))
    all_windows["stride_sec"] = all_windows.groupby("trial_id")["start_frame"].transform(
        lambda starts: starts.sort_values().diff().dropna().min() / frame_rate).fillna(STRIDE_SEC)
    selected = all_windows[all_windows["selected"] == 1].reset_index(drop=True)
    trials = all_windows.groupby("trial_id", as_index=False).agg(
        person_id=("person_id", "first"), trial_name=("trial_name", "first"), label=("label", "first"),
        label_id=("label_id", "first"), n_windows=("window_id", "size"), event_time_sec=("event_time_sec", "first"),
        stride_sec=("stride_sec", "first"))
    trials["activity_type"] = trials["trial_name"].str.rsplit("_", n=1).str[0]
    return all_windows, selected, trials


def selected_predictions(stream_probs: pd.DataFrame, selected: pd.DataFrame) -> pd.DataFrame:
    """Dự đoán trên các window được chọn (lọc từ stream_probs) - dùng cho chỉ số theo window."""
    return stream_probs.merge(selected[["trial_id", "window_id"]], on=["trial_id", "window_id"])


def fall_time_shift_bounds(row) -> tuple[int, int] | None:
    """Tính khoảng dịch giữ đoạn PBC trong ảnh. Fall thiếu mốc hợp lệ có khoảng dịch (0, 0)."""
    if row["label_id"] != 1:
        return None
    try:
        start_frame = float(row["start_frame"])
        start = float(row["event_start_sec"]) * FRAME_RATE - start_frame
        end = float(row["event_end_sec"]) * FRAME_RATE - start_frame
    except (TypeError, ValueError, KeyError):
        return (0, 0)
    if not np.isfinite([start, end]).all() or start < -1e-6 or end > NATIVE_SIZE + 1e-6 or end <= start:
        return (0, 0)
    return (int(np.ceil(-start - 1e-6)), int(np.floor(NATIVE_SIZE - end + 1e-6)))


class SpectrogramDataset(Dataset):
    """Ảnh .npy xám [0,1] 224x224 -> 3 kênh, chuẩn hóa ImageNet. augmentation (tên trong AUGMENTATIONS) chỉ dùng cho tập train."""

    def __init__(self, frame: pd.DataFrame, augmentation: str = None, sample_weights=None):
        self.frame = frame.reset_index(drop=True)
        self.augment = AUGMENTATIONS[augmentation] if augmentation else None
        self.rng = np.random.default_rng(np.random.randint(2 ** 31))
        if sample_weights is None:
            self.sample_weights = None
        else:
            weights = np.asarray(sample_weights, dtype=np.float32)
            if len(weights) != len(self.frame):
                raise ValueError(f"Số sample_weights ({len(weights)}) khác số mẫu ({len(self.frame)})")
            self.sample_weights = weights

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, index):
        row = self.frame.iloc[index]
        image = np.load(row["npy_file"]).astype(np.float32)
        if self.augment:
            image = self.augment(image, self.rng, time_bounds=fall_time_shift_bounds(row))
        x = torch.from_numpy(np.ascontiguousarray(image)).unsqueeze(0).repeat(3, 1, 1)
        x = (x - IMAGENET_MEAN) / IMAGENET_STD
        y = torch.tensor(row["label_id"], dtype=torch.long)
        if self.sample_weights is None:
            return x, y
        return x, y, torch.tensor(self.sample_weights[index], dtype=torch.float32)
