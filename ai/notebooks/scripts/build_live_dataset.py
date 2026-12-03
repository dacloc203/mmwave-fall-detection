"""Gộp dataset gốc (ai/data/processed) với cửa sổ thực tế (split=train) thành thư mục riêng để train --final.

Không làm thay đổi ai/data/processed/ (giữ sạch để chạy LOSO/CV chuẩn trên p1–p7).
Nếu chưa có raspberry_pi/recordings/_training_windows/windows.csv, script tự chạy
raspberry_pi/src/tools/export_windows.py trước.

Chạy từ thư mục gốc repository:
  python ai/notebooks/scripts/build_live_dataset.py
  python ai/notebooks/scripts/train_model.py --device cuda --processed ai/data/processed_live --unfreeze-last 19 --final radar_specaug
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BASE_DIR = REPO_ROOT / "ai" / "data" / "processed"
DEFAULT_LIVE_DIR = REPO_ROOT / "raspberry_pi" / "recordings" / "_training_windows"
DEFAULT_OUT_DIR = REPO_ROOT / "ai" / "data" / "processed_live"
EXPORT_SCRIPT = REPO_ROOT / "raspberry_pi" / "src" / "tools" / "export_windows.py"


def link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build_dataset(base_dir: Path, live_dir: Path, out_dir: Path, run_export: bool = False,
                  hard_stride: float = 0.5, fall_stride: float = 1.0, nonfall_stride: float = 3.2) -> pd.DataFrame:
    live_csv = live_dir / "windows.csv"
    if run_export or not live_csv.is_file():
        print(f"[build_live_dataset] Chạy {EXPORT_SCRIPT.relative_to(REPO_ROOT)} "
              f"(hard={hard_stride}s, fall={fall_stride}s, nonfall={nonfall_stride}s)...", flush=True)
        subprocess.run([
            sys.executable, str(EXPORT_SCRIPT),
            "--out", str(live_dir),
            "--hard-stride", str(hard_stride),
            "--fall-stride", str(fall_stride),
            "--nonfall-stride", str(nonfall_stride),
        ], check=True)

    base_df = pd.read_csv(base_dir / "windows.csv")
    base_sel = base_df[base_df["selected"] == 1].copy()

    live_df = pd.read_csv(live_csv)
    live_train = live_df[live_df["split"] == "train"].copy()
    if live_train.empty:
        raise ValueError(f"Không có mẫu split=='train' trong {live_csv}")

    live_train["label"] = live_train["label"].map({1: "fall", 0: "non-fall"})
    if live_train["label"].isna().any():
        raise ValueError("Cột label trong _training_windows/windows.csv chỉ được chứa 0 hoặc 1")
    live_train["selected"] = 1
    live_train = live_train.sort_values(["trial_id", "start_frame"]).reset_index(drop=True)
    live_train["window_id"] = live_train.groupby("trial_id").cumcount()
    live_train["src_npy_path"] = live_train["npy_path"]
    live_train["npy_path"] = live_train.apply(
        lambda r: f"person_{int(r['person_id'])}/{r['trial_id']}/{Path(r['src_npy_path']).name}", axis=1
    )

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for rel in base_sel["npy_path"]:
        link_or_copy(base_dir / rel, out_dir / rel)
    for src_rel, dst_rel in zip(live_train["src_npy_path"], live_train["npy_path"]):
        link_or_copy(live_dir / src_rel, out_dir / dst_rel)

    live_train = live_train.drop(columns=["src_npy_path"])
    merged = pd.concat([base_sel, live_train], ignore_index=True)
    merged.to_csv(out_dir / "windows.csv", index=False)

    manifest = json.loads((base_dir / "dataset.json").read_text(encoding="utf-8"))
    manifest["persons"] = sorted({str(p) for p in merged["person_id"].unique()}, key=lambda x: int(x) if x.isdigit() else x)
    manifest["n_trials"] = int(merged.groupby(["person_id", "trial_id"]).ngroups)
    manifest["n_windows"] = int(len(merged))
    manifest["live_split_included"] = "train"
    manifest["live_strides"] = {
        "hard_sec": float(hard_stride),
        "fall_sec": float(fall_stride),
        "nonfall_sec": float(nonfall_stride),
    }
    (out_dir / "dataset.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    n_base_fall = int((base_sel["label"] == "fall").sum())
    n_base_non = int((base_sel["label"] == "non-fall").sum())
    n_live_fall = int((live_train["label"] == "fall").sum())
    n_live_non = int((live_train["label"] == "non-fall").sum())
    n_hard = int((live_train["kind"] == "hard_negative").sum())
    print(f"Gốc (p1-p7) : {n_base_fall} fall + {n_base_non} non-fall = {len(base_sel)}")
    print(f"Live (train): {n_live_fall} fall + {n_live_non} non-fall (gồm {n_hard} âm khó) = {len(live_train)}")
    print(f"Tổng cộng   : {n_base_fall + n_live_fall} fall + {n_base_non + n_live_non} non-fall = {len(merged)} -> {out_dir}")
    return merged


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--live", type=Path, default=DEFAULT_LIVE_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--export", action="store_true", help="Chạy lại export_windows.py trước khi gộp")
    parser.add_argument("--hard-stride", type=float, default=0.5,
                        help="Bước trượt (giây) cho mẫu hard_negative khi export (mặc định 0.5)")
    parser.add_argument("--fall-stride", type=float, default=1.0,
                        help="Bước trượt (giây) cho mẫu fall live khi export (mặc định 1.0)")
    parser.add_argument("--nonfall-stride", type=float, default=3.2,
                        help="Bước trượt (giây) cho mẫu nonfall live khi export (mặc định 3.2)")
    args = parser.parse_args()
    build_dataset(args.base, args.live, args.out, run_export=args.export,
                  hard_stride=args.hard_stride, fall_stride=args.fall_stride,
                  nonfall_stride=args.nonfall_stride)


if __name__ == "__main__":
    main()
