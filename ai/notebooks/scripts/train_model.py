"""
Huấn luyện MobileNetV2 phát hiện ngã (fall / non-fall) trên spectrogram micro-Doppler.

Hai cấu hình (cùng cách chọn window: fall = chỉ window chứa cú ngã, non-fall = mọi window; xem window_selection.py):
  baseline    : MobileNetV2 pretrained (ImageNet), mặc định fine-tune 1 module cuối + classifier, không tăng cường dữ liệu
  radar_specaug : như trên + time shift tối đa 0,5 s, frequency disturbance và frequency shift từ RadarSpecAugment

Đánh giá: CV 5 fold theo trial (StratifiedGroupKFold) hoặc LOSO (mỗi fold test một người).
20% trial train làm validation để dừng sớm; kết quả gồm chỉ số theo window (window được chọn của trial
test) và dự đoán trên mọi window của trial test (để mô phỏng real-time trong notebook model_eval.ipynb).

Dữ liệu vào : ai/data/processed/windows.csv (tạo bởi ai/src/image_preprocessing.py + window_selection.py)
Kết quả ra  : ai/outputs/logs/<out-name>/<cấu hình>[_s<seed>]_{fold_metrics,histories,stream_probs,val_stream_probs}.csv + split.csv + summary[_s<seed>].json
              (không truyền --seeds: chạy 1 lần, không có hậu tố _s<seed>)
Model từng fold: ai/outputs/checkpoints/<out-name>/<cấu hình>[_s<seed>]_fold<k>.pt (model_eval.ipynb nạp lại để Grad-CAM, không huấn luyện lại)
Model cuối  : ai/outputs/checkpoints/mobilenet_v2_<tên cấu hình bỏ "_specaug">.pt (radar_specaug -> mobilenet_v2_radar.pt)

Chạy từ thư mục gốc của repository:
  python ai/notebooks/scripts/train_model.py --device cuda --split loso --unfreeze-last 19 --out-name loso_p6_full --seeds 0
  python ai/notebooks/scripts/train_model.py --split cv --unfreeze-last 5 --out-name cv_p6_u5 --seeds 0
  # --overwrite huấn luyện lại trên cùng split. Dùng --out-name mới nếu đổi split.
  python ai/notebooks/scripts/train_model.py --final radar_specaug    # huấn luyện model cuối trên toàn bộ dữ liệu
Notebook model_eval.ipynb import file này để dùng lại dataset / augmentation / hàm đánh giá, không huấn luyện lại.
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

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from torch.utils.data import DataLoader
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2

from postprocessing import evaluate_trials, event_summary, prepare_trial_streams, results_prefix, search_trial_f1
from radar_augmentation import RADAR_SPECAUG
from spectrogram_dataset import DEFAULT_PROCESSED_DIR, SpectrogramDataset, dataset_timing, selected_predictions
from spectrogram_dataset import load_metadata as read_metadata
from splits import (
    DEFAULT_N_SPLITS, DEFAULT_SEED, DEFAULT_VAL_FRACTION, build_split,
    load_saved_split, save_run_split, split_train_val,
)

AI_DIR = Path(__file__).resolve().parents[2]
PROCESSED_DIR = DEFAULT_PROCESSED_DIR
LOGS_DIR = AI_DIR / "outputs" / "logs"
CHECKPOINT_DIR = AI_DIR / "outputs" / "checkpoints"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

CONFIG = {
    "n_splits": DEFAULT_N_SPLITS,
    "seed": DEFAULT_SEED,
    "epochs": 40,           # số epoch tối đa
    "patience": 8,          # dừng sớm khi val loss không giảm sau 8 epoch
    "batch_size": 32,
    "lr": 1e-4,
    "weight_decay": 1e-4,
    "unfreeze_last": 1,     # số module cuối trong features được fine-tune; 0 = chỉ train classifier
    "val_fraction": DEFAULT_VAL_FRACTION,
}
EXPERIMENTS = {"baseline": None, "radar_specaug": "radar_specaug"}   # cấu hình -> augmentation (AUGMENTATIONS)
DEFAULT_EXPERIMENTS = ["baseline", "radar_specaug"]
RESULT_KEYS = ("fold_metrics", "histories", "stream_probs", "val_stream_probs")   # val_stream_probs: để chọn ngưỡng sau huấn luyện


def load_metadata(processed_dir: Path = None):
    """Đọc metadata của dataset đang dùng cho lần chạy này."""
    return read_metadata(processed_dir or PROCESSED_DIR)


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


def compute_sample_weights(frame: pd.DataFrame, live_weight: float) -> np.ndarray | None:
    """Trọng số mẫu cho tập train khi dùng --live-weight != 1.0: áp live_weight cho hard_negative và fall live."""
    if live_weight == 1.0:
        return None
    if not np.isfinite(live_weight) or live_weight <= 0:
        raise ValueError(f"--live-weight phải hữu hạn và > 0 (nhận {live_weight})")
    if "kind" not in frame.columns:
        raise ValueError("Dataset thiếu cột 'kind' để áp --live-weight (cần build bằng build_live_dataset.py)")
    is_live = frame["trial_name"].str.contains("_live_", na=False)
    boosted = is_live & frame["kind"].isin(["hard_negative", "fall"])
    weights = np.ones(len(frame), dtype=np.float32)
    weights[boosted.to_numpy()] = float(live_weight)
    return weights


def run_epoch(model, loader, criterion, optimizer=None):
    training = optimizer is not None
    model.train(training)
    if training:
        # Khóa cả running mean/variance của BatchNorm trong mọi block bị đóng băng (u0 và partial fine-tuning).
        for block in model.features:
            if not any(p.requires_grad for p in block.parameters()):
                block.eval()
    total_loss, total_weight, labels, probs = 0.0, 0.0, [], []
    for batch in loader:
        if len(batch) == 3:
            x, y, w = batch
            x, y, w = x.to(DEVICE), y.to(DEVICE), w.to(DEVICE)
        else:
            x, y = batch
            x, y, w = x.to(DEVICE), y.to(DEVICE), None
        with torch.set_grad_enabled(training):
            logits = model(x)
            if w is None:
                loss = criterion(logits, y)
                batch_weight = float(len(y))
                batch_loss_sum = loss.item() * batch_weight
            else:
                per_sample = nn.functional.cross_entropy(logits, y, reduction="none")
                batch_weight = float(w.sum().item())
                loss = (per_sample * w).sum() / w.sum()
                batch_loss_sum = float((per_sample * w).sum().item())
            if training:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
        total_loss += batch_loss_sum
        total_weight += batch_weight
        labels.extend(y.cpu().numpy())
        probs.extend(torch.softmax(logits, 1)[:, 1].detach().cpu().numpy())
    return total_loss / max(total_weight, 1e-12), np.array(labels), np.array(probs)


def train_one_fold(train_df, val_df, augmentation: str = None, log_prefix: str = "", train_weights=None):
    """Huấn luyện với dừng sớm theo val loss; in log từng epoch. Trả về (model tốt nhất, lịch sử, epoch tốt nhất)."""
    train_loader = DataLoader(SpectrogramDataset(train_df, augmentation, sample_weights=train_weights),
                              batch_size=CONFIG["batch_size"], shuffle=True)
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
    outputs/checkpoints/<out_name>/<cấu hình>[_s<seed>]_fold<k>.pt để model_eval.ipynb dùng lại, không phải huấn luyện lại."""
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


def load_results(name: str, out_name: str = "cv_specaug", seed: int = None) -> dict:
    """Đọc kết quả CV đã lưu của 1 cấu hình (và 1 seed)."""
    return {key: pd.read_csv(LOGS_DIR / out_name / f"{results_prefix(name, seed)}_{key}.csv") for key in RESULT_KEYS}


def available_seeds(name: str, out_name: str) -> list:
    """Các seed đã chạy xong cho cấu hình này (có fold_metrics); None = lần chạy 1 lần không đặt seed."""
    files = (LOGS_DIR / out_name).glob(f"{name}_s*_fold_metrics.csv")
    seeds = sorted(int(f.name[len(name) + 2:].split("_")[0]) for f in files)
    return ([None] if (LOGS_DIR / out_name / f"{name}_fold_metrics.csv").exists() else []) + seeds


def summarize_run(fold_metrics, stream_probs, val_stream_probs, trials, frame_rate, window_sec) -> dict:
    """Tóm tắt test theo window và theo policy chọn trên validation của từng fold."""
    folds = set(fold_metrics.fold)
    if set(val_stream_probs.fold) != folds or set(stream_probs.fold) != folds:
        raise ValueError("Số fold validation và test phải khớp với log huấn luyện")
    policies, selection = {}, []
    for fold, stream in val_stream_probs.groupby("fold"):
        prepared = prepare_trial_streams(stream, trials, frame_rate, window_sec)
        policy, _ = search_trial_f1(prepared)
        policies[fold] = policy
        selection.append(dict(fold=int(fold), threshold=policy.threshold_on, consecutive=policy.consecutive))
    decisions = []
    for fold, stream in stream_probs.groupby("fold"):
        prepared = prepare_trial_streams(stream, trials, frame_rate, window_sec)
        decisions.append(evaluate_trials(prepared, policies[fold]))
    events = event_summary(pd.concat(decisions, ignore_index=True))
    summary = {key: f"{fold_metrics[key].mean():.3f} ± {fold_metrics[key].std():.3f}"
               for key in ("accuracy", "precision", "recall", "f1")}
    summary.update(fall_detected=events["detected"], n_fall_trials=events["n_fall"],
                   fall_detection_rate=events["event_recall"], median_latency_sec=events["median_latency_sec"],
                   nonfall_trials_with_alarm=events["nonfall_alarm_trials"], n_nonfall_trials=events["n_nonfall"],
                   falls_with_early_alarm=events["early_alarm_trials"],
                   alarm_policy=dict(selection_role="validation", objective="trial_f1", folds=selection))
    return summary


# ---------------------------------------------------------------
# Model cuối (train/validation nội bộ) cho Raspberry Pi
# ---------------------------------------------------------------
def train_final(name: str, final_name: str = None, live_weight: float = 1.0) -> Path:
    torch.manual_seed(CONFIG["seed"])
    np.random.seed(CONFIG["seed"])
    _, selected, trials = load_metadata()
    is_live = trials["trial_name"].str.contains("_live_", na=False)
    live_trials = trials.loc[is_live, "trial_id"].tolist()
    base_trials = trials.loc[~is_live, "trial_id"].tolist()
    if live_trials and base_trials:
        fit_base, val_trials = split_train_val(base_trials, trials, CONFIG["val_fraction"], CONFIG["seed"])
        fit_trials = fit_base + live_trials
        print(f"  [final {name}] giữ toàn bộ {len(live_trials)} trial live trong train; "
              f"val = {len(val_trials)}/{len(base_trials)} trial gốc", flush=True)
    else:
        fit_trials, val_trials = split_train_val(trials["trial_id"].tolist(), trials, CONFIG["val_fraction"], CONFIG["seed"])
    fit_df = selected[selected["trial_id"].isin(fit_trials)].reset_index(drop=True)
    val_df = selected[selected["trial_id"].isin(val_trials)].reset_index(drop=True)
    train_weights = compute_sample_weights(fit_df, live_weight)
    if train_weights is not None:
        is_live_win = fit_df["trial_name"].str.contains("_live_", na=False)
        n_hn = int((is_live_win & (fit_df["kind"] == "hard_negative")).sum())
        n_lf = int((is_live_win & (fit_df["kind"] == "fall")).sum())
        eff_fall = float(train_weights[fit_df["label_id"] == 1].sum())
        eff_non = float(train_weights[fit_df["label_id"] == 0].sum())
        print(f"  [final {name}] live_weight={live_weight:g} cho {n_hn} hard_negative + {n_lf} fall live | "
              f"hiệu dụng non-fall/fall = {eff_non:.1f}/{eff_fall:.1f} ({eff_non / max(eff_fall, 1e-9):.2f}:1)",
              flush=True)
    model, _, best_epoch = train_one_fold(fit_df, val_df, EXPERIMENTS[name],
                                          log_prefix=f"  [final {name}] ", train_weights=train_weights)
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    filename = final_name or f"mobilenet_v2_{name.replace('_specaug', '')}.pt"
    if not filename.endswith(".pt"):
        filename += ".pt"
    path = CHECKPOINT_DIR / filename
    torch.save({"model_state_dict": model.state_dict(), "config": CONFIG, "experiment": name,
                "best_epoch": best_epoch,
                "live_weight": float(live_weight),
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
                        help="Chạy lại (cấu hình, seed) trên cùng split (mặc định: bỏ qua)")
    parser.add_argument("--split", choices=("cv", "loso"), default="cv",
                        help="cv = 5-fold theo trial; loso = leave-one-person-out (mỗi fold test 1 người)")
    parser.add_argument("--split-file", type=Path, default=None,
                        help="Dùng lại split.csv cũ để so sánh cùng train/val/test; phải khớp dataset và --split")
    parser.add_argument("--split-only", action="store_true",
                        help="Chỉ ghi split.csv (bảng chia train/val/test) rồi thoát, không huấn luyện")
    parser.add_argument("--final", choices=list(EXPERIMENTS), default=None,
                        help="Huấn luyện model cuối trên toàn bộ dữ liệu cho cấu hình này (bỏ qua cross-validation)")
    parser.add_argument("--final-name", default=None,
                        help="Tên file checkpoint đầu ra khi dùng --final (lưu trong ai/outputs/checkpoints/, mặc định mobilenet_v2_<cấu hình>.pt)")
    parser.add_argument("--live-weight", type=float, default=1.0,
                        help="Trọng số loss cho mẫu hard_negative và fall live khi dùng --final (mặc định 1.0 = không tăng trọng số)")
    parser.add_argument("--processed", type=Path, default=None,
                        help="Thư mục dataset (mặc định ai/data/processed)")
    args = parser.parse_args()
    if args.final and args.split_file:
        parser.error("--split-file chỉ dùng cho CV/LOSO, không dùng cùng --final")
    if args.final_name and not args.final:
        parser.error("--final-name chỉ dùng cùng --final")
    if args.live_weight != 1.0 and not args.final:
        parser.error("--live-weight chỉ dùng cùng --final")
    if not np.isfinite(args.live_weight) or args.live_weight <= 0:
        parser.error("--live-weight phải là số dương hữu hạn")
    if args.final_name and (Path(args.final_name).name != args.final_name or args.final_name in (".", "..")):
        parser.error("--final-name chỉ nhận tên file, không chứa dấu gạch chéo")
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
        print(f"Đã lưu model cuối: {train_final(args.final, args.final_name, live_weight=args.live_weight)}")
        return

    out_dir = LOGS_DIR / args.out_name
    out_dir.mkdir(parents=True, exist_ok=True)
    _, selected, trials = load_metadata()
    split = (load_saved_split(args.split_file, trials, selected, args.split) if args.split_file
             else build_split(trials, selected, args.split))
    try:
        save_run_split(split, out_dir / "split.csv", CHECKPOINT_DIR / args.out_name)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Chế độ chia: {args.split} | bảng chia: {out_dir / 'split.csv'}", flush=True)
    if args.split_only:
        return
    frame_rate, window_sec = dataset_timing(PROCESSED_DIR)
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
            summary[name] = summarize_run(results["fold_metrics"], results["stream_probs"],
                                          results["val_stream_probs"], trials, frame_rate, window_sec)
            for key, frame in results.items():
                frame.to_csv(out_dir / f"{prefix}_{key}.csv", index=False)
            print(json.dumps(summary[name], indent=2, ensure_ascii=False, default=float), flush=True)
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    print(f"\nĐã lưu kết quả: {out_dir} | model từng fold: {CHECKPOINT_DIR / args.out_name}")


if __name__ == "__main__":
    main()
