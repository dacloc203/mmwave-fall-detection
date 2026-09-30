"""
Huấn luyện MobileNetV2 phát hiện ngã (fall / non-fall) trên spectrogram micro-Doppler.

Hai cấu hình:
  baseline    : MobileNetV2 pretrained (ImageNet), fine-tune 4 block cuối, không tăng cường dữ liệu
  specaug_sm  : như trên + SpecAugment chính sách SM (Park và cộng sự, Interspeech 2019)

Đánh giá: 5-fold cross-validation theo trial (StratifiedGroupKFold, phân tầng theo loại hoạt động),
20% trial train làm validation để dừng sớm; kết quả gồm chỉ số theo window (window được chọn của trial
test) và dự đoán trên mọi window của trial test (để mô phỏng real-time trong notebook review_model.ipynb).

Dữ liệu vào : ai/data/processed/windows.csv (tạo bởi ai/src/image_preprocessing.py + window_selection.py)
Kết quả ra  : ai/outputs/logs/<out-name>/<cấu hình>_{fold_metrics,histories,stream_probs}.csv + summary.json
Model cuối  : ai/outputs/checkpoints/mobilenet_v2_<cấu hình>.pt

Chạy (trong thư mục ai/notebooks):
  python train_model.py                          # cross-validation cả 2 cấu hình (~1.5-2 giờ CPU)
  python train_model.py --experiments specaug_sm # chỉ 1 cấu hình
  python train_model.py --final specaug_sm       # huấn luyện model cuối trên toàn bộ dữ liệu
Notebook review_model.ipynb import file này để dùng lại dataset / SpecAugment / hàm đánh giá, không huấn luyện lại.
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import copy
import json
import time
from pathlib import Path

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

# Thông số window (khớp ai/src/image_preprocessing.py): 64 frame x 10 Hz = 6.4 s, bước 10 frame = 1 s
WINDOW_SEC = 6.4
STRIDE_SEC = 1.0

CONFIG = {
    "n_splits": 5,          # số fold
    "seed": 42,
    "epochs": 40,           # số epoch tối đa
    "patience": 8,          # dừng sớm khi val loss không giảm sau 8 epoch
    "batch_size": 32,
    "lr": 1e-4,
    "weight_decay": 1e-4,
    "unfreeze_last": 4,     # số block cuối của MobileNetV2 được fine-tune
    "val_fraction": 0.2,    # tỉ lệ trial train dùng làm validation
}
EXPERIMENTS = {"baseline": False, "specaug_sm": True}   # tên cấu hình -> có dùng SpecAugment không
RESULT_KEYS = ("fold_metrics", "histories", "stream_probs")


# ---------------------------------------------------------------
# Dữ liệu
# ---------------------------------------------------------------
def load_metadata(processed_dir: Path = PROCESSED_DIR):
    """Đọc data/processed/windows.csv (tạo bởi ai/src/window_selection.py). Trả về (all_windows, selected, trials).

    all_windows: mọi window (mô phỏng real-time); selected: window được chọn, selected == 1 (train/đánh giá);
    trials: 1 dòng/trial với nhãn, loại hoạt động và thời điểm động tác.
    """
    all_windows = pd.read_csv(processed_dir / "windows.csv")
    all_windows["label_id"] = (all_windows["label"] == "fall").astype(int)
    all_windows["npy_file"] = all_windows["npy_path"].map(lambda p: str(processed_dir / p))
    selected = all_windows[all_windows["selected"] == 1].reset_index(drop=True)
    trials = all_windows.groupby("trial_id", as_index=False).agg(
        label=("label", "first"), label_id=("label_id", "first"), n_windows=("window_id", "size"),
        event_time_sec=("event_time_sec", "first"))
    trials["activity_type"] = trials["trial_id"].str.rsplit("_", n=1).str[0]
    return all_windows, selected, trials


def selected_predictions(stream_probs: pd.DataFrame, selected: pd.DataFrame) -> pd.DataFrame:
    """Dự đoán trên các window được chọn (lọc từ stream_probs) - dùng cho chỉ số theo window."""
    return stream_probs.merge(selected[["trial_id", "window_id"]], on=["trial_id", "window_id"])


# SpecAugment (Park và cộng sự, 2019), chính sách SM (Bảng 1): W=40, F=15, mF=2, T=70, p=0.2, mT=2
# trên spectrogram 80 kênh. Quy đổi sang spectrogram micro-Doppler 64 bin vận tốc x 64 frame:
#   F = 15/80 * 64 = 12 bin;  độ rộng mặt nạ thời gian <= min(T, p * tau) = min(70, 0.2 * 64) = 12 frame.
# Không dùng time warping (W=40 quá lớn so với window 64 frame). Vùng che = giá trị trung bình ảnh.
NATIVE_SIZE = 64                                   # ảnh .npy 224 px được resize từ 64 x 64
SPECAUG_SM = {"F": round(15 / 80 * 64), "mF": 2, "T": 70, "p": 0.2, "mT": 2}


def spec_augment(image: np.ndarray, rng, policy: dict = SPECAUG_SM) -> np.ndarray:
    """Che tần số + che thời gian theo định nghĩa SpecAugment (tính theo đơn vị bin/frame gốc)."""
    out = image.copy()
    fill = image.mean()
    nu = tau = NATIVE_SIZE
    sr, sc = image.shape[0] / nu, image.shape[1] / tau
    for _ in range(policy["mF"]):
        f = rng.integers(0, policy["F"] + 1)                    # f ~ U[0, F]
        f0 = rng.integers(0, nu - f)                            # f0 ~ U[0, nu - f)
        out[int(f0 * sr):int((f0 + f) * sr), :] = fill
    max_t = min(policy["T"], int(policy["p"] * tau))
    for _ in range(policy["mT"]):
        t = rng.integers(0, max_t + 1)                          # t ~ U[0, min(T, p*tau)]
        t0 = rng.integers(0, tau - t)                           # t0 ~ U[0, tau - t)
        out[:, int(t0 * sc):int((t0 + t) * sc)] = fill
    return out


IMAGENET_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
IMAGENET_STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


class SpectrogramDataset(Dataset):
    """Ảnh .npy xám [0,1] 224x224 -> 3 kênh, chuẩn hóa ImageNet. specaugment=True chỉ dùng cho tập train."""

    def __init__(self, frame: pd.DataFrame, specaugment: bool = False):
        self.frame = frame.reset_index(drop=True)
        self.specaugment = specaugment
        self.rng = np.random.default_rng(np.random.randint(2 ** 31))

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, index):
        row = self.frame.iloc[index]
        image = np.load(row["npy_file"]).astype(np.float32)
        if self.specaugment:
            image = spec_augment(image, self.rng)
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


# ---------------------------------------------------------------
# Model và huấn luyện
# ---------------------------------------------------------------
def build_model(unfreeze_last: int = CONFIG["unfreeze_last"]) -> nn.Module:
    model = mobilenet_v2(weights=MobileNet_V2_Weights.DEFAULT)
    for p in model.features.parameters():
        p.requires_grad = False
    for block in model.features[-unfreeze_last:]:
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


def train_one_fold(train_df, val_df, specaugment: bool, log_prefix: str = ""):
    """Huấn luyện với dừng sớm theo val loss; in log từng epoch. Trả về (model tốt nhất, lịch sử, epoch tốt nhất)."""
    train_loader = DataLoader(SpectrogramDataset(train_df, specaugment), batch_size=CONFIG["batch_size"], shuffle=True)
    val_loader = DataLoader(SpectrogramDataset(val_df), batch_size=CONFIG["batch_size"])
    model = build_model()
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


def cross_validate(name: str, specaugment: bool) -> dict:
    """5-fold CV theo trial cho 1 cấu hình; trả về dict các bảng kết quả (RESULT_KEYS)."""
    torch.manual_seed(CONFIG["seed"])
    np.random.seed(CONFIG["seed"])
    all_windows, selected, trials = load_metadata()
    results = {key: [] for key in RESULT_KEYS}
    for fold, (train_trials, test_trials) in enumerate(make_folds(trials, CONFIG["n_splits"], CONFIG["seed"])):
        fit_trials, val_trials = split_train_val(train_trials, trials, CONFIG["val_fraction"], CONFIG["seed"] + fold)
        fit_df = selected[selected["trial_id"].isin(fit_trials)]
        val_df = selected[selected["trial_id"].isin(val_trials)]
        test_df = selected[selected["trial_id"].isin(test_trials)]
        print(f"\n[{name}] fold {fold}: train {len(fit_df)} / val {len(val_df)} / test {len(test_df)} window "
              f"({len(fit_trials)} / {len(val_trials)} / {len(test_trials)} trial)", flush=True)
        start = time.time()
        model, history, best_epoch = train_one_fold(fit_df, val_df, specaugment, log_prefix=f"  [{name} f{fold}] ")

        stream_df = all_windows[all_windows["trial_id"].isin(test_trials)]
        stream = stream_df[["trial_id", "window_id", "label_id"]].assign(prob=predict(model, stream_df), fold=fold)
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


def load_results(name: str, out_name: str = "cv_specaug") -> dict:
    """Đọc kết quả CV đã lưu của 1 cấu hình."""
    return {key: pd.read_csv(LOGS_DIR / out_name / f"{name}_{key}.csv") for key in RESULT_KEYS}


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


def realtime_eval(stream_probs: pd.DataFrame, trials: pd.DataFrame, threshold: float = 0.5, consecutive: int = 2):
    """Trial fall: phát hiện nếu có báo động ở window kết thúc sau thời điểm ngã; báo động trước đó = báo sai sớm.
    Trial non-fall: mọi báo động là báo nhầm."""
    rows = []
    for t in trials.itertuples():
        probs = stream_probs[stream_probs["trial_id"] == t.trial_id].sort_values("window_id")["prob"].to_numpy()
        window_end = np.arange(len(probs)) * STRIDE_SEC + WINDOW_SEC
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
def train_final(name: str, threshold: float = 0.5, consecutive: int = 2) -> Path:
    torch.manual_seed(CONFIG["seed"])
    np.random.seed(CONFIG["seed"])
    _, selected, trials = load_metadata()
    fit_trials, val_trials = split_train_val(trials["trial_id"].tolist(), trials, CONFIG["val_fraction"], CONFIG["seed"])
    model, _, best_epoch = train_one_fold(selected[selected["trial_id"].isin(fit_trials)],
                                          selected[selected["trial_id"].isin(val_trials)],
                                          EXPERIMENTS[name], log_prefix=f"  [final {name}] ")
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    path = CHECKPOINT_DIR / f"mobilenet_v2_{name}.pt"
    torch.save({"model_state_dict": model.state_dict(), "config": CONFIG, "experiment": name,
                "best_epoch": best_epoch, "threshold": threshold, "consecutive": consecutive,
                "input": "224x224 xám -> 3 kênh, chuẩn hóa ImageNet; spectrogram min-max từng window"}, path)
    return path


def main():
    parser = argparse.ArgumentParser(description="Huấn luyện MobileNetV2 phát hiện ngã (cross-validation theo trial)")
    parser.add_argument("--experiments", nargs="+", default=list(EXPERIMENTS), choices=list(EXPERIMENTS))
    parser.add_argument("--epochs", type=int, default=CONFIG["epochs"])
    parser.add_argument("--patience", type=int, default=CONFIG["patience"])
    parser.add_argument("--out-name", default="cv_specaug", help="Thư mục kết quả trong outputs/logs/")
    parser.add_argument("--final", choices=list(EXPERIMENTS), default=None,
                        help="Huấn luyện model cuối trên toàn bộ dữ liệu cho cấu hình này (bỏ qua cross-validation)")
    args = parser.parse_args()
    CONFIG.update(epochs=args.epochs, patience=args.patience)
    print(f"Thiết bị: {DEVICE} | dữ liệu: {PROCESSED_DIR} | cấu hình: {CONFIG}", flush=True)

    if args.final:
        print(f"Đã lưu model cuối: {train_final(args.final)}")
        return

    out_dir = LOGS_DIR / args.out_name
    out_dir.mkdir(parents=True, exist_ok=True)
    _, _, trials = load_metadata()
    summary = {}
    for name in args.experiments:
        print(f"\n=== {name} (SpecAugment: {EXPERIMENTS[name]}) ===", flush=True)
        results = cross_validate(name, EXPERIMENTS[name])
        for key, frame in results.items():
            frame.to_csv(out_dir / f"{name}_{key}.csv", index=False)
        fm = results["fold_metrics"]
        summary[name] = {**{m: f"{fm[m].mean():.3f} ± {fm[m].std():.3f}" for m in ("accuracy", "precision", "recall", "f1")},
                         **realtime_summary(realtime_eval(results["stream_probs"], trials))}
        print(json.dumps(summary[name], indent=2, ensure_ascii=False, default=float), flush=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=float),
                                          encoding="utf-8")
    print(f"\nĐã lưu kết quả: {out_dir}")


if __name__ == "__main__":
    main()
