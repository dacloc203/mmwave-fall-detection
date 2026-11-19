"""Tạo và kiểm tra bảng chia train/validation/test theo trial."""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold


DEFAULT_N_SPLITS = 5
DEFAULT_SEED = 42
DEFAULT_VAL_FRACTION = 0.2
SPLIT_COLUMNS = ["fold", "role", "trial_id", "person_id", "label", "activity_type", "n_selected_windows"]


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
                n_splits: int = DEFAULT_N_SPLITS, seed: int = DEFAULT_SEED,
                val_fraction: float = DEFAULT_VAL_FRACTION) -> pd.DataFrame:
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


def save_run_split(split: pd.DataFrame, path: Path, checkpoint_dir: Path) -> None:
    """Publish an initial split and reject changes to the split of an existing run."""
    if not path.exists():
        patterns = ("*_fold_metrics.csv", "*_histories.csv", "*_stream_probs.csv", "summary*.json")
        if any(any(path.parent.glob(pattern)) for pattern in patterns) or any(checkpoint_dir.glob("*_fold*.pt")):
            raise ValueError(f"{path.parent} đã có kết quả nhưng thiếu split.csv. Hãy dùng --out-name mới.")
        contents = split.to_csv(index=False)
        try:
            handle = path.open("x", encoding="utf-8", newline="")
        except FileExistsError:
            pass  # Một lần chạy khác đã tạo split; kiểm tra bảng đó bên dưới.
        else:
            try:
                with handle:
                    handle.write(contents)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            return

    order = ["fold", "trial_id"]
    try:
        saved = pd.read_csv(path, usecols=SPLIT_COLUMNS)[SPLIT_COLUMNS]
        pd.testing.assert_frame_equal(saved.sort_values(order, ignore_index=True),
                                      split[SPLIT_COLUMNS].sort_values(order, ignore_index=True),
                                      check_dtype=False)
    except (ValueError, AssertionError) as exc:
        raise ValueError(f"Split hoặc metadata khác {path}. Hãy dùng --out-name mới.") from exc
