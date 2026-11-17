"""Thời lượng thu và bước cắt dùng chung cho preprocessing/session report."""
import math


FALL_RECORD_SEC = 12.0
NONFALL_RECORD_SEC = 30.0
NONFALL_STRIDE_SEC = 3.0


def trial_duration_sec(trial: dict, n_frames: int, frame_rate: float) -> float:
    """Ưu tiên thời lượng dự kiến trong metadata, không nhầm rớt frame với trial ngắn."""
    for key, scale in (("record_duration_sec", 1.0), ("expected_frame_count", frame_rate)):
        try:
            duration = float(trial.get(key, "")) / scale
        except (TypeError, ValueError):
            continue
        if math.isfinite(duration) and duration > 0:
            return duration
    return n_frames / frame_rate


def is_long_nonfall(trial: dict, n_frames: int, frame_rate: float) -> bool:
    """Nhận diện bản ghi non-fall 30 s; dung sai cho metadata cũ chỉ có số frame."""
    return trial.get("label") == "non-fall" and math.isclose(
        trial_duration_sec(trial, n_frames, frame_rate), NONFALL_RECORD_SEC, abs_tol=0.5)


def trial_stride_frames(trial: dict, n_frames: int, frame_rate: float, default_stride: int) -> int:
    """Trial cũ/fall giữ bước cũ; chỉ non-fall 30 s dùng bước 3 s."""
    if is_long_nonfall(trial, n_frames, frame_rate):
        return int(round(NONFALL_STRIDE_SEC * frame_rate))
    return default_stride
