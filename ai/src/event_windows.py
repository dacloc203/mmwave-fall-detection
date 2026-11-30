"""Ước lượng đoạn động tác PBC và chọn cửa sổ theo vị trí đoạn đó."""

import numpy as np

from signal_processing import FRAME_RATE, WINDOW_SIZE

# Tìm động tác (PBC - Guendel 2019, mục 3.2)
DC_HALF_WIDTH = 1             # bỏ bin 0 m/s và 2 bin kề (±0.11 m/s); Guendel bỏ |f| < 20 Hz (~0.12 m/s ở 25 GHz)
SMOOTH_FRAMES = 5             # trung bình trượt w = 5 mẫu (Guendel, pt. 3.5)
PBC_THRESHOLD = 0.03          # ngưỡng = min + 3% (max - min) (Guendel, "found empirically")
CUE_SEARCH_SEC = 5.0          # tìm đỉnh trong 5 s sau bíp (quy trình thu 12 s, bíp ở 4.5 s)
MAX_FALL_WINDOWS = 3         # giới hạn lấy mẫu của project; cần đánh giá bằng LOSO
FALL_WINDOW_LIMITS = (0, 2, 3, 4)
PRE_CUE_RATIO_WARN = 0.5
PRE_CUE_IGNORE_SEC = 0.5      # bỏ đoạn đầu lúc bíp bắt đầu ghi

# Quy tắc so sánh (--rule sigma, tự đề xuất)
N_SIGMA = 3.0                 # ngưỡng μ + 3σ
MAD_TO_SIGMA = 1.4826         # σ = 1.4826 x MAD với phân phối chuẩn (Leys và cộng sự, 2013)
BASELINE_START_SEC = 1.0      # đoạn tham chiếu = [1 s, bíp)


def power_burst_curve(doppler_columns: np.ndarray) -> np.ndarray:
    """PBC: tổng công suất tuyến tính ngoài dải Doppler thấp theo frame, làm mượt w = 5 mẫu."""
    center = doppler_columns.shape[1] // 2
    moving = np.r_[0:center - DC_HALF_WIDTH, center + DC_HALF_WIDTH + 1:doppler_columns.shape[1]]
    power = doppler_columns[:, moving].sum(axis=1)
    half = SMOOTH_FRAMES // 2
    return np.convolve(np.pad(power, half, mode="edge"), np.ones(SMOOTH_FRAMES) / SMOOTH_FRAMES, mode="valid")


def detection_curve(pbc, cue_frame, rule):
    """Đường dùng để phát hiện + ngưỡng của nó.

    pbc  : PBC chuẩn hóa min-max về [0, 1], ngưỡng 0.03 (= min + 3% (max - min)).
    sigma: PBC theo dB, ngưỡng trung vị + 3 x 1.4826 x MAD của đoạn [1 s, bíp)."""
    if rule == "pbc":
        return (pbc - pbc.min()) / max(pbc.max() - pbc.min(), 1e-12), PBC_THRESHOLD
    curve = 10 * np.log10(pbc + 1e-12)
    rest = curve[int(BASELINE_START_SEC * FRAME_RATE):cue_frame]
    mu = float(np.median(rest))
    return curve, mu + N_SIGMA * MAD_TO_SIGMA * float(np.median(np.abs(rest - mu)))


def pre_cue_ratio(curve, peak, cue_frame, start_frame=0):
    """So đỉnh PBC chuẩn hóa trước bíp trong đoạn xét với đỉnh sự kiện."""
    start = max(start_frame, int(PRE_CUE_IGNORE_SEC * FRAME_RATE))
    pre_cue = curve[start:cue_frame]
    return float(pre_cue.max() / (curve[peak] + 1e-9)) if len(pre_cue) else 0.0


def select_event_windows(curve, threshold, starts, cue_frame):
    """Trial có bíp động tác -> (window chọn, lý do, thông tin sự kiện).

    Đỉnh = điểm cao nhất trong CUE_SEARCH_SEC sau bíp. Nếu đỉnh <= ngưỡng: không có động tác.
    Ngược lại động tác = đoạn liên tục quanh đỉnh vượt ngưỡng [bắt đầu, kết thúc];
    chọn mọi window chứa trọn đoạn đó, không có thì chọn window chồng lấp nhiều nhất."""
    search_end = min(len(curve), cue_frame + int(CUE_SEARCH_SEC * FRAME_RATE))
    peak = cue_frame + int(np.argmax(curve[cue_frame:search_end]))
    info = {"peak": peak, "onset": None, "offset": None, "threshold": threshold, "peak_score": curve[peak]}
    if curve[peak] <= threshold:
        return [], {k: "no_event" for k in range(len(starts))}, info

    onset, offset = peak, peak
    while onset > 0 and curve[onset - 1] > threshold:
        onset -= 1
    while offset < len(curve) - 1 and curve[offset + 1] > threshold:
        offset += 1
    info.update(onset=onset, offset=offset)

    selected, reasons = [], {}
    for k, start in enumerate(starts):
        if start <= onset and offset < start + WINDOW_SIZE:
            selected.append(k)
            reasons[k] = "contains_event"
        elif start <= offset and onset < start + WINDOW_SIZE:
            reasons[k] = "partial_event"
        else:
            reasons[k] = "no_event"
    if not selected:
        overlap = [min(offset + 1, start + WINDOW_SIZE) - max(onset, start) for start in starts]
        selected = [k for k in range(len(starts)) if overlap[k] == max(overlap)]
        for k in selected:
            reasons[k] = "max_overlap_event"
    return selected, reasons, info


def limit_fall_windows(selected, starts, info, max_windows=MAX_FALL_WINDOWS):
    """Giữ tập con tốt nhất; 0 = không giới hạn. Không thay đổi ứng viên PBC/override.

    Ưu tiên độ phủ sự kiện, rồi khoảng cách đỉnh-tâm. Khi PBC không tìm được sự kiện
    (override tay), giữ thứ tự thời gian; không suy ra sự kiện từ đỉnh dưới ngưỡng.
    """
    if max_windows not in FALL_WINDOW_LIMITS:
        raise ValueError("max_windows phải là 0 (không giới hạn), 2, 3 hoặc 4")
    selected = sorted(set(selected), key=lambda k: (starts[k], k))
    if max_windows == 0 or len(selected) <= max_windows:
        return selected

    def rank(k):
        start = starts[k]
        if info["onset"] is None:
            return (0, 0, start, k)
        overlap = max(0, min(info["offset"] + 1, start + WINDOW_SIZE) - max(info["onset"], start))
        # Tâm đoạn frame [start, start + WINDOW_SIZE), so cùng đơn vị với peak.
        distance = abs(start + (WINDOW_SIZE - 1) / 2 - info["peak"])
        return (-overlap, distance, start, k)

    return sorted(sorted(selected, key=rank)[:max_windows], key=lambda k: (starts[k], k))
