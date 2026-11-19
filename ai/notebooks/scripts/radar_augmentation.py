"""RadarSpecAugment cho ảnh micro-Doppler."""

import cv2
import numpy as np


NATIVE_SIZE = 64                                   # ảnh .npy 224 px được resize từ 64 x 64


# RadarSpecAugment (She, Lou, Ye, IEEE Sensors Letters 2021): 3 phép trên spectrogram micro-Doppler giữ động học -
# time shift, frequency disturbance, frequency shift. Time shift bổ sung dịch thời gian nhỏ hơn bước cắt window.
# Bài gốc: mỗi mẫu train có 50% xác suất được augment, mỗi phép có 50% xác suất tác dụng. Các số R, p, n của bài gắn với
# radar 24 GHz của họ (R2 = 15, R3 = 10 bin, p = 0.3); n (số điểm mạnh nhất) bài không nêu trong phần đã đọc.
# Các số dưới đây là TỰ CHỌN: R_time = 3 cột (0.3 s), R_shift = 2 bin (0.22 m/s), R_dist = 3 bin (0.33 m/s),
# top_frac = 5% điểm sáng nhất; p_point = 0.3 như bài. Tỉ lệ R_dist/R_shift không chứng minh mức dịch là tối ưu.
RADAR_SPECAUG = {"p_sample": 0.5, "p_method": 0.5, "R_time": 3,
                 "R_shift": 2, "R_dist": 3, "p_point": 0.3, "top_frac": 0.05}
_ZERO_ROW = 31   # hàng của bin 0 m/s trong ảnh 64 x 64 (fftshift: bin 32; flipud: hàng 63 - 32 = 31), xem signal_processing


def _to_native(image: np.ndarray) -> np.ndarray:
    """Ảnh 224 (resize bicubic từ 64 x 64) -> lưới gốc 64 x 64, để dịch đúng số nguyên bin vận tốc."""
    return cv2.resize(image.astype(np.float32), (NATIVE_SIZE, NATIVE_SIZE), interpolation=cv2.INTER_AREA)


def _to_image(native: np.ndarray, size: int) -> np.ndarray:
    """Lưới 64 x 64 -> ảnh size x size, cùng phép resize bicubic với signal_processing.window_to_image."""
    return np.clip(cv2.resize(native, (size, size), interpolation=cv2.INTER_CUBIC), 0.0, 1.0)


def time_shift_native(x: np.ndarray, direction: int, bins: int) -> np.ndarray:
    """Dịch thời gian trên lưới 64 cột (0.1 s/cột); +1 = sang phải, không cuộn vòng.

    Vùng trống dùng trung vị theo thời gian của từng hàng Doppler để giữ dạng nền vận tốc.
    Đây là quy tắc đệm của project, không phải thông số do bài gốc quy định.
    """
    if direction not in (-1, 1) or not 0 <= bins < x.shape[1]:
        raise ValueError("direction phải là -1/+1; số cột dịch phải nằm trong độ rộng window")
    if bins == 0:
        return x.copy()
    out = np.broadcast_to(np.median(x, axis=1, keepdims=True), x.shape).copy()
    if direction > 0:
        out[:, bins:] = x[:, :-bins]
    else:
        out[:, :-bins] = x[:, bins:]
    return out


def time_shift(image: np.ndarray, rng, policy: dict = RADAR_SPECAUG,
               direction: int = None, bins: int = None):
    """Time shift cho ảnh 224 (xem/dùng riêng); bins tính trên lưới 64 cột, không phải pixel 224."""
    direction = int(rng.choice([-1, 1])) if direction is None else direction
    bins = int(rng.integers(0, policy["R_time"] + 1)) if bins is None else bins
    if bins == 0:
        return image.copy()
    return _to_image(time_shift_native(_to_native(image), direction, bins), image.shape[0])


def freq_shift_native(x: np.ndarray, direction: int, bins: int) -> np.ndarray:
    """Frequency shift trên lưới 64 x 64: nửa vận tốc dương (phía trên) dịch lên, nửa âm dịch xuống `bins` bin khi
    direction = +1 (nhanh hơn); ngược lại khi -1 (chậm hơn). Dấu vận tốc giữ nguyên, dải 0 m/s đứng yên.
    Vùng trống điền trung vị ảnh; điểm bị đẩy qua 0 m/s gộp vào dải 0 bằng max (bài gốc cộng dồn, max giữ ảnh trong [0, 1])."""
    if bins == 0:
        return x.copy()
    z = _ZERO_ROW
    fill = float(np.median(x))
    out = x.copy()
    pos, neg = x[:z], x[z + 1:]
    new_pos, new_neg = np.full_like(pos, fill), np.full_like(neg, fill)
    if direction > 0:
        new_pos[:len(pos) - bins] = pos[bins:]
        new_neg[bins:] = neg[:len(neg) - bins]
    else:
        new_pos[bins:] = pos[:len(pos) - bins]
        new_neg[:len(neg) - bins] = neg[bins:]
        overflow = np.maximum(pos[len(pos) - bins:].max(axis=0), neg[:bins].max(axis=0))
        out[z] = np.maximum(out[z], overflow)
    out[:z], out[z + 1:] = new_pos, new_neg
    return out


def freq_disturb_native(x: np.ndarray, rng, R: int, p: float, top_frac: float) -> np.ndarray:
    """Frequency disturbance (mục II-B của bài): lấy n điểm mạnh nhất, mỗi điểm với xác suất p được dời r bin theo trục
    vận tốc (r ~ U{0..R}, hướng ngẫu nhiên, chọn 1 lần cho cả mẫu - đọc theo nghĩa đen của bài), cộng giá trị
    của nó vào vị trí mới (điểm gốc vẫn giữ nguyên, như phương trình (2) của bài). Cột thời gian giữ nguyên."""
    out = x.copy()
    n = max(1, int(round(top_frac * x.size)))
    rows, cols = np.unravel_index(np.argpartition(x.ravel(), -n)[-n:], x.shape)
    offset = int(rng.integers(0, R + 1)) * int(rng.choice([-1, 1]))
    chosen = (rng.random(n) < p) & (rows + offset >= 0) & (rows + offset < x.shape[0])
    np.add.at(out, (rows[chosen] + offset, cols[chosen]), x[rows[chosen], cols[chosen]])
    return np.clip(out, 0.0, 1.0)


def freq_shift(image: np.ndarray, rng, policy: dict = RADAR_SPECAUG, direction: int = None, bins: int = None):
    """Frequency shift cho ảnh 224 (để xem / dùng riêng). bins ~ U{0..R_shift}, direction ~ {-1, +1} nếu không chỉ định."""
    direction = int(rng.choice([-1, 1])) if direction is None else direction
    bins = int(rng.integers(0, policy["R_shift"] + 1)) if bins is None else bins
    return _to_image(freq_shift_native(_to_native(image), direction, bins), image.shape[0])


def freq_disturb(image: np.ndarray, rng, policy: dict = RADAR_SPECAUG):
    """Frequency disturbance cho ảnh 224 (để xem / dùng riêng)."""
    x = freq_disturb_native(_to_native(image), rng, policy["R_dist"], policy["p_point"], policy["top_frac"])
    return _to_image(x, image.shape[0])


def radar_specaugment(image: np.ndarray, rng, policy: dict = RADAR_SPECAUG,
                     time_bounds: tuple[int, int] = None) -> np.ndarray:
    """Ba phép: 50% mẫu được chọn, mỗi phép có xác suất 50%.

    time_bounds giới hạn số cột dịch có dấu để không cắt khoảng sự kiện PBC của fall.
    R_time=0 (hoặc policy cũ thiếu khóa này) giữ hành vi hai phép cũ, không thêm lượt lấy RNG.
    """
    if rng.random() >= policy["p_sample"]:
        return image
    x = _to_native(image)
    applied = False
    if policy.get("R_time", 0) > 0 and rng.random() < policy["p_method"]:
        direction = int(rng.choice([-1, 1]))
        limit = policy["R_time"]
        if time_bounds is not None:
            limit = min(limit, time_bounds[1] if direction > 0 else -time_bounds[0])
        bins = int(rng.integers(0, max(0, limit) + 1))
        if bins:
            x = time_shift_native(x, direction, bins)
            applied = True
    if rng.random() < policy["p_method"]:
        x = freq_disturb_native(x, rng, policy["R_dist"], policy["p_point"], policy["top_frac"])
        applied = True
    if rng.random() < policy["p_method"]:
        x = freq_shift_native(x, int(rng.choice([-1, 1])), int(rng.integers(0, policy["R_shift"] + 1)))
        applied = True
    return _to_image(x, image.shape[0]) if applied else image


AUGMENTATIONS = {"radar_specaug": radar_specaugment}
