"""Thời lượng thu và bước cắt dùng chung cho preprocessing/session report."""
import math


FALL_RECORD_SEC = 12.0
LONG_NONFALL_DURATIONS_SEC = (30, 60)
NONFALL_DURATIONS_SEC = (12, *LONG_NONFALL_DURATIONS_SEC)
LONG_NONFALL_STRIDE_SEC = 3.2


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
    """Nhận diện bản ghi non-fall 30/60 s, có dung sai khi suy ra từ số frame."""
    if trial.get("label") != "non-fall":
        return False
    duration = trial_duration_sec(trial, n_frames, frame_rate)
    return any(math.isclose(duration, option, abs_tol=0.5) for option in LONG_NONFALL_DURATIONS_SEC)


def trial_stride_frames(trial: dict, n_frames: int, frame_rate: float, default_stride: int) -> int:
    """Dùng bước 3.2 s cho non-fall 30/60 s, bước mặc định cho các trial còn lại."""
    if is_long_nonfall(trial, n_frames, frame_rate):
        return int(round(LONG_NONFALL_STRIDE_SEC * frame_rate))
    return default_stride
