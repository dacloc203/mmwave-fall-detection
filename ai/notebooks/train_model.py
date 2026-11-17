"""
Huấn luyện MobileNetV2 phát hiện ngã (fall / non-fall) trên spectrogram micro-Doppler.

Hai cấu hình (cùng cách chọn window: fall = chỉ window chứa cú ngã, non-fall = mọi window; xem window_selection.py):
  baseline    : MobileNetV2 pretrained (ImageNet), mặc định fine-tune 1 module cuối + classifier, không tăng cường dữ liệu
  radar_specaug : như trên + RadarSpecAugment (She, Lou, Ye, IEEE Sensors Letters 2021): time shift + frequency disturbance + frequency shift

Đánh giá: 5-fold cross-validation theo trial (StratifiedGroupKFold, phân tầng theo loại hoạt động),
20% trial train làm validation để dừng sớm; kết quả gồm chỉ số theo window (window được chọn của trial
test) và dự đoán trên mọi window của trial test (để mô phỏng real-time trong notebook review_model.ipynb).

Dữ liệu vào : ai/data/processed/windows.csv (tạo bởi ai/src/image_preprocessing.py + window_selection.py)
Kết quả ra  : ai/outputs/logs/<out-name>/<cấu hình>[_s<seed>]_{fold_metrics,histories,stream_probs,val_stream_probs}.csv + split.csv + summary[_s<seed>].json
              (không truyền --seeds: chạy 1 lần, không có hậu tố _s<seed>)
Model từng fold: ai/outputs/checkpoints/<out-name>/<cấu hình>[_s<seed>]_fold<k>.pt (review_model.ipynb nạp lại để Grad-CAM, không huấn luyện lại)
Model cuối  : ai/outputs/checkpoints/mobilenet_v2_<tên cấu hình bỏ "_specaug">.pt (radar_specaug -> mobilenet_v2_radar.pt)

Chạy (trong thư mục ai/notebooks):
  python train_model.py --split loso --split-file ../outputs/logs/loso_p5_u5/split.csv --unfreeze-last 19 --out-name loso_p5_full --seeds 0
  python train_model.py --split cv --unfreeze-last 5 --out-name cv_p5_u5 --seeds 0
  # Cả hai cấu hình baseline/RadarSpecAugment; đã có kết quả thì bỏ qua. --overwrite mới huấn luyện lại.
  python train_model.py --final radar_specaug    # huấn luyện model cuối trên toàn bộ dữ liệu
Notebook review_model.ipynb import file này để dùng lại dataset / augmentation / hàm đánh giá, không huấn luyện lại.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import copy
from hashlib import sha256
import json
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedGroupKFold
from torch.utils.data import DataLoader, Dataset
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2

AI_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = AI_DIR / "data" / "processed"
LOGS_DIR = AI_DIR / "outputs" / "logs"
CHECKPOINT_DIR = AI_DIR / "outputs" / "checkpoints"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

# Dataset mặc định: cửa sổ 6.4 s, bước 1 s. Bộ khác đọc thời gian từ start_frame trong windows.csv.
WINDOW_SEC = 6.4
FRAME_RATE = 10.0
STRIDE_SEC = 1.0

CONFIG = {
    "n_splits": 5,          # số fold
    "seed": 42,
    "epochs": 40,           # số epoch tối đa
    "patience": 8,          # dừng sớm khi val loss không giảm sau 8 epoch
    "batch_size": 32,
    "lr": 1e-4,
    "weight_decay": 1e-4,
    "unfreeze_last": 1,     # số module cuối trong features được fine-tune; 0 = chỉ train classifier
    "val_fraction": 0.2,    # tỉ lệ trial train dùng làm validation
}
EXPERIMENTS = {"baseline": None, "radar_specaug": "radar_specaug"}   # cấu hình -> augmentation (AUGMENTATIONS)
DEFAULT_EXPERIMENTS = ["baseline", "radar_specaug"]
RESULT_KEYS = ("fold_metrics", "histories", "stream_probs", "val_stream_probs")   # val_stream_probs: để chọn ngưỡng sau huấn luyện


# ---------------------------------------------------------------
# Dữ liệu
# ---------------------------------------------------------------
def load_metadata(processed_dir: Path = None):
    """Đọc data/processed/windows.csv (tạo bởi ai/src/window_selection.py). Trả về (all_windows, selected, trials).

    all_windows: mọi window (mô phỏng real-time); selected: window được chọn, selected == 1 (train/đánh giá);
    trials: 1 dòng/trial với nhãn, loại hoạt động và thời điểm động tác.
    """
    processed_dir = processed_dir or PROCESSED_DIR
    all_windows = pd.read_csv(processed_dir / "windows.csv")
    # trial_id gốc (vd fall_standing_forward_001) chỉ duy nhất trong từng person -> giữ ở trial_name,
    # còn trial_id (khóa chung cho chia fold, gộp bảng, real-time) = p<person_id>_<trial_name>
    all_windows["trial_name"] = all_windows["trial_id"]
    all_windows["trial_id"] = "p" + all_windows["person_id"].astype(str) + "_" + all_windows["trial_name"]
    all_windows["label_id"] = (all_windows["label"] == "fall").astype(int)
    all_windows["npy_file"] = all_windows["npy_path"].map(lambda p: str(processed_dir / p))
    all_windows["stride_sec"] = all_windows.groupby("trial_id")["start_frame"].transform(
        lambda starts: starts.sort_values().diff().dropna().min() / FRAME_RATE).fillna(STRIDE_SEC)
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


NATIVE_SIZE = 64                                   # ảnh .npy 224 px được resize từ 64 x 64


IMAGENET_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
IMAGENET_STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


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


def fall_time_shift_bounds(row) -> tuple[int, int] | None:
    """Khoảng dịch hợp lệ trên lưới thời gian gốc; non-fall không cần giới hạn theo PBC.

    Fall thiếu mốc hoặc đã bị cắt khoảng PBC: bỏ riêng time shift, vẫn dùng hai phép vận tốc.
    Mốc PBC là ước lượng, nên vẫn cần duyệt ảnh augmentation khi đánh giá dữ liệu.
    """
    if row["label_id"] != 1:
        return None
    try:
        start = float(row.get("event_start_sec", np.nan)) * FRAME_RATE - float(row["start_frame"])
        end = float(row.get("event_end_sec", np.nan)) * FRAME_RATE - float(row["start_frame"])
    except (TypeError, ValueError, KeyError):
        return (0, 0)
    if not np.isfinite([start, end]).all() or start < -1e-6 or end > NATIVE_SIZE + 1e-6 or end <= start:
        return (0, 0)
    return (int(np.ceil(-start - 1e-6)), int(np.floor(NATIVE_SIZE - end + 1e-6)))


class SpectrogramDataset(Dataset):
    """Ảnh .npy xám [0,1] 224x224 -> 3 kênh, chuẩn hóa ImageNet. augmentation (tên trong AUGMENTATIONS) chỉ dùng cho tập train."""

    def __init__(self, frame: pd.DataFrame, augmentation: str = None):
        self.frame = frame.reset_index(drop=True)
        self.augment = AUGMENTATIONS[augmentation] if augmentation else None
        self.rng = np.random.default_rng(np.random.randint(2 ** 31))

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, index):
        row = self.frame.iloc[index]
        image = np.load(row["npy_file"]).astype(np.float32)
        if self.augment:
            image = self.augment(image, self.rng, time_bounds=fall_time_shift_bounds(row))
        x = torch.from_numpy(np.ascontiguousarray(image)).unsqueeze(0).repeat(3, 1, 1)
        return (x - IMAGENET_MEAN) / IMAGENET_STD, torch.tensor(row["label_id"], dtype=torch.long)


def make_folds(trials: pd.DataFrame, n_splits: int, seed: int):
    """Chia fold trên trial, phân tầng theo loại hoạt động -> [(train_trials, test_trials), ...]."""
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    return [(trials["trial_id"].iloc[a].tolist(), trials["trial_id"].iloc[b].tolist())
            for a, b in splitter.split(trials, trials["activity_type"], groups=trials["trial_id"])]


def split_train_val(train_trials: list, trials: pd.DataFrame, fraction: float, seed: int):
    """Tách một phần trial train làm validation (phân tầng theo nhãn)."""
    rng = np.random.default_rng(seed)
    subset = trials[trials["trial_id"].isin(train_trials)]
    val = []
    for _, group in subset.groupby("label"):
        ids = group["trial_id"].to_numpy()
        val += rng.choice(ids, size=max(1, int(round(len(ids) * fraction))), replace=False).tolist()
    return [t for t in train_trials if t not in val], val


def build_split(trials: pd.DataFrame, selected: pd.DataFrame, mode: str = "cv",
                n_splits: int = CONFIG["n_splits"], seed: int = CONFIG["seed"],
                val_fraction: float = CONFIG["val_fraction"]) -> pd.DataFrame:
    """Bảng chia dữ liệu: 1 dòng / (fold, trial) với cột role = train | val | test.

    mode "cv"  : n_splits-fold theo trial (make_folds), val = 20% trial train (split_train_val).
    mode "loso": leave-one-person-out - mỗi fold test = mọi trial của 1 người, train/val từ những người còn lại.
    Đây là nguồn DUY NHẤT cho việc chia: cross_validate đọc đúng bảng này, notebook chỉ hiển thị nó.
    """
    if mode == "cv":
        folds = make_folds(trials, n_splits, seed)
    elif mode == "loso":
        folds = [(trials.loc[trials["person_id"] != p, "trial_id"].tolist(),
                  trials.loc[trials["person_id"] == p, "trial_id"].tolist())
                 for p in sorted(trials["person_id"].unique())]
    else:
        raise ValueError(f"mode phải là 'cv' hoặc 'loso', nhận {mode!r}")
    rows = []
    for fold, (train_trials, test_trials) in enumerate(folds):
        fit, val = split_train_val(train_trials, trials, val_fraction, seed + fold)
        for role, ids in (("train", fit), ("val", val), ("test", test_trials)):
            rows += [{"fold": fold, "role": role, "trial_id": t} for t in ids]
    n_selected = selected.groupby("trial_id").size().rename("n_selected_windows")
    info = trials[["trial_id", "person_id", "label", "activity_type"]].merge(n_selected, on="trial_id", how="left")
    split = pd.DataFrame(rows).merge(info, on="trial_id")
    split["n_selected_windows"] = split["n_selected_windows"].fillna(0).astype(int)
    return split


def load_saved_split(path: Path, trials: pd.DataFrame, selected: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Tái sử dụng đúng trial/role cũ, kiểm tra tính đầy đủ và tách người của LOSO."""
    saved = pd.read_csv(path)
    required = {"fold", "role", "trial_id"}
    if not required.issubset(saved.columns):
        raise ValueError(f"Split thiếu cột: {sorted(required - set(saved.columns))}")
    if saved.empty or saved[list(required)].isna().any().any():
        raise ValueError("Split rỗng hoặc chứa fold/role/trial_id bị thiếu")
    # Metadata luôn lấy từ dataset hiện tại; chỉ tái sử dụng phân chia trial.
    n_selected = selected.groupby("trial_id").size().rename("n_selected_windows")
    info = trials[["trial_id", "person_id", "label", "activity_type"]].merge(n_selected, on="trial_id", how="left")
    info["n_selected_windows"] = info["n_selected_windows"].fillna(0).astype(int)
    expected = set(trials["trial_id"])
    for fold, group in saved.groupby("fold"):
        if (set(group["trial_id"]) != expected or group["trial_id"].duplicated().any()
                or set(group["role"]) != {"train", "val", "test"}):
            raise ValueError(f"Split fold {fold} thiếu/thừa trial, lặp trial hoặc sai role")
        if mode == "loso":
            test_ids = group.loc[group["role"] == "test", "trial_id"]
            test_people = trials.loc[trials["trial_id"].isin(test_ids), "person_id"].unique()
            if len(test_people) != 1 or set(test_ids) != set(trials.loc[
                    trials["person_id"] == test_people[0], "trial_id"]):
                raise ValueError(f"Split fold {fold} không giữ riêng toàn bộ một người cho test LOSO")
    test_counts = saved.loc[saved["role"] == "test", "trial_id"].value_counts()
    if set(test_counts.index) != expected or not test_counts.eq(1).all():
        raise ValueError("Mỗi trial phải xuất hiện trong test đúng một lần qua các fold")
    return saved[["fold", "role", "trial_id"]].merge(info, on="trial_id", validate="many_to_one")


# ---------------------------------------------------------------
# Model và huấn luyện
# ---------------------------------------------------------------
def build_model(unfreeze_last: int = None) -> nn.Module:
    # Đọc CONFIG lúc gọi để nhận đúng giá trị --unfreeze-last từ CLI.
    unfreeze_last = CONFIG["unfreeze_last"] if unfreeze_last is None else unfreeze_last
    if not 0 <= unfreeze_last <= 19:
        raise ValueError("unfreeze_last phải từ 0 đến 19; 0 = chỉ train classifier")
    model = mobilenet_v2(weights=MobileNet_V2_Weights.DEFAULT)
    for p in model.features.parameters():
        p.requires_grad = False
    # [-0:] chọn toàn bộ features, nên phải xử lý riêng classifier-only.
    trainable_blocks = model.features[-unfreeze_last:] if unfreeze_last else []
    for block in trainable_blocks:
        for p in block.parameters():
            p.requires_grad = True
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
    return model.to(DEVICE)


def classification_metrics(labels, probs, threshold: float = 0.5) -> dict:
    preds = (np.asarray(probs) >= threshold).astype(int)
    return {"accuracy": accuracy_score(labels, preds),
            "precision": precision_score(labels, preds, zero_division=0),
            "recall": recall_score(labels, preds, zero_division=0),
            "f1": f1_score(labels, preds, zero_division=0)}


def run_epoch(model, loader, criterion, optimizer=None):
    training = optimizer is not None
    model.train(training)
    if training and not any(p.requires_grad for p in model.features.parameters()):
        # Classifier-only: giữ cả running mean/variance của BatchNorm trong backbone.
        model.features.eval()
    total_loss, labels, probs = 0.0, [], []
    for x, y in loader:
        x, y = x.to(DEVICE), y.to(DEVICE)
        with torch.set_grad_enabled(training):
            logits = model(x)
            loss = criterion(logits, y)
            if training:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
        total_loss += loss.item() * len(y)
        labels.extend(y.cpu().numpy())
        probs.extend(torch.softmax(logits, 1)[:, 1].detach().cpu().numpy())
    return total_loss / len(loader.dataset), np.array(labels), np.array(probs)


def train_one_fold(train_df, val_df, augmentation: str = None, log_prefix: str = ""):
    """Huấn luyện với dừng sớm theo val loss; in log từng epoch. Trả về (model tốt nhất, lịch sử, epoch tốt nhất)."""
    train_loader = DataLoader(SpectrogramDataset(train_df, augmentation), batch_size=CONFIG["batch_size"], shuffle=True)
    val_loader = DataLoader(SpectrogramDataset(val_df), batch_size=CONFIG["batch_size"])
    model = build_model()
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    training_mode = (f"Fine-tune {CONFIG['unfreeze_last']} module cuối + classifier"
                     if CONFIG["unfreeze_last"] else "Chỉ train classifier (backbone cố định)")
    print(f"{log_prefix}{training_mode} | "
          f"tham số cập nhật: {trainable:,}/{total:,}", flush=True)
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),
                                  lr=CONFIG["lr"], weight_decay=CONFIG["weight_decay"])
    best_loss, best_state, best_epoch, wait, history = np.inf, None, 0, 0, []
    for epoch in range(1, CONFIG["epochs"] + 1):
        start = time.time()
        train_loss, ty, tp = run_epoch(model, train_loader, criterion, optimizer)
        val_loss, vy, vp = run_epoch(model, val_loader, criterion)
        history.append({"epoch": epoch, "train_loss": train_loss, "val_loss": val_loss,
                        "train_f1": classification_metrics(ty, tp)["f1"], "val_f1": classification_metrics(vy, vp)["f1"]})
        improved = val_loss < best_loss
        if improved:
            best_loss, best_state, best_epoch, wait = val_loss, copy.deepcopy(model.state_dict()), epoch, 0
        else:
            wait += 1
        print(f"{log_prefix}epoch {epoch:02d} | train loss {train_loss:.3f} | val loss {val_loss:.3f} "
              f"| val F1 {history[-1]['val_f1']:.3f} | {time.time() - start:4.0f}s{' *' if improved else ''}",
              flush=True)
        if wait >= CONFIG["patience"]:
            print(f"{log_prefix}dừng sớm: val loss không giảm sau {wait} epoch", flush=True)
            break
    model.load_state_dict(best_state)
    return model, pd.DataFrame(history), best_epoch


@torch.no_grad()
def predict(model, frame: pd.DataFrame) -> np.ndarray:
    model.eval()
    loader = DataLoader(SpectrogramDataset(frame), batch_size=64)
    return np.concatenate([torch.softmax(model(x.to(DEVICE)), 1)[:, 1].cpu().numpy() for x, _ in loader])


def checkpoint_path(out_name: str, name: str, seed: int, fold: int) -> Path:
    return CHECKPOINT_DIR / out_name / f"{results_prefix(name, seed)}_fold{fold}.pt"


def load_fold_model(out_name: str, name: str, seed: int, fold: int):
    """Model fold trên CPU để notebook Grad-CAM dùng được cả trên PC CUDA, cùng thông tin checkpoint."""
    ckpt = torch.load(checkpoint_path(out_name, name, seed, fold), map_location="cpu", weights_only=True)
    # Checkpoint đã có toàn bộ trọng số; không tải lại ImageNet khi chỉ review.
    model = mobilenet_v2(weights=None)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
    model.load_state_dict(ckpt["model_state_dict"])
    return model.eval(), ckpt


def cross_validate(name: str, augmentation: str, split: pd.DataFrame = None, seed: int = None,
                   out_name: str = None) -> dict:
    """Huấn luyện + đánh giá theo bảng chia `split` (build_split) cho 1 cấu hình; trả về dict các bảng (RESULT_KEYS).

    `seed` chỉ đổi khởi tạo lớp cuối, thứ tự batch và augmentation (bảng chia giữ nguyên); None = chạy 1 lần (hạt giống 0),
    tên file không có hậu tố _s<seed>. Có `out_name` thì lưu model từng fold vào
    outputs/checkpoints/<out_name>/<cấu hình>[_s<seed>]_fold<k>.pt để review_model.ipynb dùng lại, không phải huấn luyện lại."""
    torch.manual_seed(seed or 0)
    np.random.seed(seed or 0)
    all_windows, selected, trials = load_metadata()
    results = {key: [] for key in RESULT_KEYS}
    if split is None:
        split = build_split(trials, selected)
    for fold in sorted(split["fold"].unique()):
        in_fold = split[split["fold"] == fold]
        fit_trials, val_trials, test_trials = (in_fold.loc[in_fold["role"] == r, "trial_id"].tolist()
                                               for r in ("train", "val", "test"))
        fit_df = selected[selected["trial_id"].isin(fit_trials)]
        val_df = selected[selected["trial_id"].isin(val_trials)]
        test_df = selected[selected["trial_id"].isin(test_trials)]
        print(f"\n[{name}] fold {fold}: train {len(fit_df)} / val {len(val_df)} / test {len(test_df)} window "
              f"({len(fit_trials)} / {len(val_trials)} / {len(test_trials)} trial)", flush=True)
        start = time.time()
        model, history, best_epoch = train_one_fold(fit_df, val_df, augmentation, log_prefix=f"  [{results_prefix(name, seed)} f{fold}] ")
        if out_name:
            path = checkpoint_path(out_name, name, seed, fold)
            path.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"model_state_dict": model.state_dict(), "experiment": name, "seed": seed, "fold": int(fold),
                        "best_epoch": best_epoch, "config": CONFIG, "processed": str(PROCESSED_DIR),
                        "augmentation_policy": dict(RADAR_SPECAUG) if augmentation == "radar_specaug" else None,
                        "trials": {"train": fit_trials, "val": val_trials, "test": test_trials}}, path)

        stream_df = all_windows[all_windows["trial_id"].isin(test_trials)]
        stream = stream_df[["trial_id", "window_id", "start_frame", "label_id"]].assign(prob=predict(model, stream_df), fold=fold)
        val_stream_df = all_windows[all_windows["trial_id"].isin(val_trials)]
        results["val_stream_probs"].append(val_stream_df[["trial_id", "window_id", "start_frame", "label_id"]].assign(
            prob=predict(model, val_stream_df), fold=fold))
        test_preds = selected_predictions(stream, test_df)
        metrics = classification_metrics(test_preds["label_id"].to_numpy(), test_preds["prob"].to_numpy())
        print(f"  => fold {fold}: best epoch {best_epoch} | test acc {metrics['accuracy']:.3f} "
              f"| test F1 {metrics['f1']:.3f} | {time.time() - start:.0f}s", flush=True)
        results["fold_metrics"].append(pd.DataFrame([{**metrics, "fold": fold, "best_epoch": best_epoch,
                                                      "n_train": len(fit_df), "n_test": len(test_df),
                                                      "test_trials": len(test_trials)}]))
        results["histories"].append(history.assign(fold=fold))
        results["stream_probs"].append(stream)
    return {key: pd.concat(frames, ignore_index=True) for key, frames in results.items()}


def results_prefix(name: str, seed: int = None) -> str:
    return name if seed is None else f"{name}_s{seed}"      # seed=None: chạy 1 lần, không có hậu tố


def load_results(name: str, out_name: str = "cv_specaug", seed: int = None) -> dict:
    """Đọc kết quả CV đã lưu của 1 cấu hình (và 1 seed)."""
    return {key: pd.read_csv(LOGS_DIR / out_name / f"{results_prefix(name, seed)}_{key}.csv") for key in RESULT_KEYS}


def available_seeds(name: str, out_name: str) -> list:
    """Các seed đã chạy xong cho cấu hình này (có fold_metrics); None = lần chạy 1 lần không đặt seed."""
    files = (LOGS_DIR / out_name).glob(f"{name}_s*_fold_metrics.csv")
    seeds = sorted(int(f.name[len(name) + 2:].split("_")[0]) for f in files)
    return ([None] if (LOGS_DIR / out_name / f"{name}_fold_metrics.csv").exists() else []) + seeds


# ---------------------------------------------------------------
# Mô phỏng real-time (chạy model trên mọi window của trial test)
# ---------------------------------------------------------------
def first_alarm(probs, threshold: float, consecutive: int):
    """Chỉ số window tại đó đã có `consecutive` window liên tiếp có P(fall) >= threshold."""
    run = 0
    for k, p in enumerate(probs):
        run = run + 1 if p >= threshold else 0
        if run >= consecutive:
            return k
    return None


def count_alarms(probs, threshold: float, consecutive: int) -> int:
    """Số lần báo động (mỗi chuỗi liên tiếp đủ dài tính 1 lần)."""
    alarms, run = 0, 0
    for p in probs:
        run = run + 1 if p >= threshold else 0
        alarms += run == consecutive
    return alarms


def window_end_times(stream: pd.DataFrame, stride_sec: float = STRIDE_SEC) -> np.ndarray:
    """Thời điểm cuối window theo start_frame; CSV cũ dùng bước trượt của trial trong metadata."""
    if "start_frame" in stream:
        return stream["start_frame"].to_numpy() / FRAME_RATE + WINDOW_SEC
    return stream["window_id"].to_numpy() * stride_sec + WINDOW_SEC


def realtime_eval(stream_probs: pd.DataFrame, trials: pd.DataFrame, threshold: float = 0.5, consecutive: int = 2):
    """Trial fall: phát hiện nếu có báo động ở window kết thúc sau thời điểm ngã; báo động trước đó = báo sai sớm.
    Trial non-fall: mọi báo động là báo nhầm."""
    rows = []
    for t in trials.itertuples():
        stream = stream_probs[stream_probs["trial_id"] == t.trial_id].sort_values("window_id")
        probs = stream["prob"].to_numpy()
        window_end = window_end_times(stream, getattr(t, "stride_sec", STRIDE_SEC))
        row = {"trial_id": t.trial_id, "label": t.label, "activity_type": t.activity_type}
        if t.label == "fall":
            after = window_end >= t.event_time_sec
            k = first_alarm(np.where(after, probs, 0.0), threshold, consecutive)
            row.update(detected=k is not None,
                       latency_sec=window_end[k] - t.event_time_sec if k is not None else np.nan,
                       false_alarms=count_alarms(probs[~after], threshold, consecutive))
        else:
            row.update(detected=np.nan, latency_sec=np.nan, false_alarms=count_alarms(probs, threshold, consecutive))
        rows.append(row)
    return pd.DataFrame(rows)


def realtime_summary(per_trial: pd.DataFrame) -> dict:
    falls = per_trial[per_trial["label"] == "fall"]
    nonfalls = per_trial[per_trial["label"] == "non-fall"]
    return {"fall_detected": int(falls["detected"].sum()), "n_fall_trials": len(falls),
            "fall_detection_rate": float(falls["detected"].mean()),
            "median_latency_sec": float(falls["latency_sec"].median()),
            "nonfall_trials_with_alarm": int((nonfalls["false_alarms"] > 0).sum()),
            "n_nonfall_trials": len(nonfalls),
            "falls_with_early_alarm": int((falls["false_alarms"] > 0).sum())}


# ---------------------------------------------------------------
# Model cuối (toàn bộ dữ liệu) cho Raspberry Pi
# ---------------------------------------------------------------
def train_final(name: str, threshold: float = 0.3, consecutive: int = 3) -> Path:
    torch.manual_seed(CONFIG["seed"])
    np.random.seed(CONFIG["seed"])
    _, selected, trials = load_metadata()
    fit_trials, val_trials = split_train_val(trials["trial_id"].tolist(), trials, CONFIG["val_fraction"], CONFIG["seed"])
    model, _, best_epoch = train_one_fold(selected[selected["trial_id"].isin(fit_trials)],
                                          selected[selected["trial_id"].isin(val_trials)],
                                          EXPERIMENTS[name], log_prefix=f"  [final {name}] ")
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    path = CHECKPOINT_DIR / f"mobilenet_v2_{name.replace('_specaug', '')}.pt"
    torch.save({"model_state_dict": model.state_dict(), "config": CONFIG, "experiment": name,
                "best_epoch": best_epoch, "threshold": threshold, "consecutive": consecutive,
                "augmentation_policy": dict(RADAR_SPECAUG) if EXPERIMENTS[name] == "radar_specaug" else None,
                "trials": {"train": fit_trials, "val": val_trials},
                "source_dataset": {"processed": str(PROCESSED_DIR), "metadata_sha256": {
                    filename: sha256((PROCESSED_DIR / filename).read_bytes()).hexdigest()
                    for filename in ("windows.csv", "trials.csv", "dataset.json")
                    if (PROCESSED_DIR / filename).is_file()}},
                "input": "224x224 xám -> 3 kênh, chuẩn hóa ImageNet; spectrogram min-max từng window"}, path)
    return path


def main():
    global DEVICE
    parser = argparse.ArgumentParser(description="Huấn luyện MobileNetV2 phát hiện ngã (cross-validation theo trial)")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto",
                        help="auto tự chọn CUDA nếu có; cuda yêu cầu GPU và báo lỗi nếu CUDA không khả dụng")
    parser.add_argument("--experiments", nargs="+", default=DEFAULT_EXPERIMENTS, choices=list(EXPERIMENTS))
    parser.add_argument("--epochs", type=int, default=CONFIG["epochs"])
    parser.add_argument("--patience", type=int, default=CONFIG["patience"])
    parser.add_argument("--unfreeze-last", type=int, choices=range(0, 20), default=CONFIG["unfreeze_last"],
                        help="Số module cuối trong features được fine-tune (mặc định 1: Conv 1x1 + BN + ReLU6); "
                             "0 = chỉ train classifier, backbone và thống kê BN cố định. "
                             "Dùng --out-name mới khi đổi cấu hình.")
    parser.add_argument("--out-name", default="cv_specaug",
                        help="Thư mục kết quả trong outputs/logs/ (model từng fold: outputs/checkpoints/<out-name>/)")
    parser.add_argument("--seeds", nargs="+", type=int, default=None,
                        help="Bỏ trống = chạy 1 lần, file không có hậu tố _s<seed>. Nhiều seed (vd 0 1 2): khởi tạo + thứ tự batch "
                             "+ augmentation khác nhau, bảng chia giữ nguyên, mỗi seed ghi file _s<seed> riêng")
    parser.add_argument("--overwrite", action="store_true",
                        help="Chạy lại cả (cấu hình, seed) đã có kết quả (mặc định: bỏ qua)")
    parser.add_argument("--split", choices=("cv", "loso"), default="cv",
                        help="cv = 5-fold theo trial; loso = leave-one-person-out (mỗi fold test 1 người)")
    parser.add_argument("--split-file", type=Path, default=None,
                        help="Dùng lại split.csv cũ để so sánh cùng train/val/test; phải khớp dataset và --split")
    parser.add_argument("--split-only", action="store_true",
                        help="Chỉ ghi split.csv (bảng chia train/val/test) rồi thoát, không huấn luyện")
    parser.add_argument("--final", choices=list(EXPERIMENTS), default=None,
                        help="Huấn luyện model cuối trên toàn bộ dữ liệu cho cấu hình này (bỏ qua cross-validation)")
    parser.add_argument("--processed", type=Path, default=None,
                        help="Thư mục dataset (mặc định ai/data/processed, bước trượt 1 s)")
    args = parser.parse_args()
    if args.final and args.split_file:
        parser.error("--split-file chỉ dùng cho CV/LOSO, không dùng cùng --final")
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("Đã yêu cầu --device cuda nhưng PyTorch không nhận CUDA. Kiểm tra driver NVIDIA và cài bản PyTorch CUDA.")
    if args.device != "auto":
        DEVICE = args.device
    if args.processed:
        global PROCESSED_DIR
        PROCESSED_DIR = args.processed.resolve()
    CONFIG.update(epochs=args.epochs, patience=args.patience, unfreeze_last=args.unfreeze_last)
    print(f"Thiết bị: {DEVICE} | dữ liệu: {PROCESSED_DIR} | cấu hình: {CONFIG}", flush=True)
    if args.final == "radar_specaug" or (not args.final and "radar_specaug" in args.experiments):
        print(f"RadarSpecAugment (chỉ train): {RADAR_SPECAUG}", flush=True)
    if DEVICE == "cuda":
        print(f"GPU: {torch.cuda.get_device_name(0)} | PyTorch: {torch.__version__} | CUDA: {torch.version.cuda}", flush=True)

    if args.final:
        print(f"Đã lưu model cuối: {train_final(args.final)}")
        return

    out_dir = LOGS_DIR / args.out_name
    out_dir.mkdir(parents=True, exist_ok=True)
    _, selected, trials = load_metadata()
    split = (load_saved_split(args.split_file, trials, selected, args.split) if args.split_file
             else build_split(trials, selected, args.split))
    split.to_csv(out_dir / "split.csv", index=False)
    print(f"Chế độ chia: {args.split} | bảng chia: {out_dir / 'split.csv'}", flush=True)
    if args.split_only:
        return
    for seed in args.seeds or [None]:             # vòng seed ở ngoài: xong seed đầu là đã có đủ các cấu hình để so sánh
        summary_path = out_dir / ("summary.json" if seed is None else f"summary_s{seed}.json")
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
        for name in args.experiments:
            prefix = results_prefix(name, seed)
            if (out_dir / f"{prefix}_fold_metrics.csv").exists() and not args.overwrite:
                print(f"\n=== {prefix}: đã có kết quả, bỏ qua (--overwrite để chạy lại) ===", flush=True)
                continue
            print(f"\n=== {prefix} (augmentation: {EXPERIMENTS[name]}) ===", flush=True)
            results = cross_validate(name, EXPERIMENTS[name], split, seed, args.out_name)
            for key, frame in results.items():
                frame.to_csv(out_dir / f"{prefix}_{key}.csv", index=False)
            fm = results["fold_metrics"]
            summary[name] = {**{m: f"{fm[m].mean():.3f} ± {fm[m].std():.3f}" for m in ("accuracy", "precision", "recall", "f1")},
                             **realtime_summary(realtime_eval(results["stream_probs"], trials))}
            print(json.dumps(summary[name], indent=2, ensure_ascii=False, default=float), flush=True)
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    print(f"\nĐã lưu kết quả: {out_dir} | model từng fold: {CHECKPOINT_DIR / args.out_name}")


if __name__ == "__main__":
    main()
