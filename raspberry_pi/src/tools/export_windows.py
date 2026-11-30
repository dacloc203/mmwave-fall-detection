"""Xuất cửa sổ có nhãn từ bản ghi recordings/ để bổ sung dataset train (chạy trên Pi hoặc PC).

Đọc recordings/labels.json (nhãn thật do người dùng xác nhận), tạo ảnh 224x224 ĐÚNG pipeline
runtime (model/spectrogram.OnlineSpectrogram: cửa sổ 64 frame, bước 5 frame, start_frame từ 0)
và ghi theo cấu trúc ai/data/processed:
  <out>/windows.csv   person_id, trial_id, start_frame, npy_path, label (1 ngã / 0 không ngã),
                      kind, split, recording, end_sec, prob_old_model
  <out>/npy/<bản ghi>/w0000.npy   ảnh float32 [0, 1]
  <out>/preview_falls.png         mọi cửa sổ 'ngã' + các mẫu âm khó để kiểm tra bằng mắt
Quy tắc nhãn (KHÔNG dựa vào P của model cũ — để không chỉ học lại điều model đã biết):
  bản ghi has_fall=false            -> mọi cửa sổ = 0 (kind 'hard_negative' nếu model cũ P >= 0.55)
  bản ghi có ngã, cửa sổ chứa TRỌN falls[].motion_sec            -> 1 (kind 'fall')
  chạm một phần [motion_sec ± AMBIGUOUS_MARGIN]                  -> bỏ qua (nhãn không rõ)
  còn lại                                                         -> 0
  cửa sổ chạm đoạn ignore_sec (nhãn chưa rõ, chờ người dùng xác nhận) -> bỏ qua
trial_id = '<fall|nonfall>_live_<bản ghi>' để pipeline gán nhãn theo tiền tố trial vẫn đúng.
Bản ghi status != 'confirmed' bị bỏ qua.

  python -m src.tools.export_windows                       # -> recordings/_training_windows/
  python -m src.tools.export_windows --out D:/radar/ai/data/live_2026-11-29
"""
import argparse
import csv
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.tools"

import numpy as np

from ..model.spectrogram import STRIDE, WINDOW_SIZE, OnlineSpectrogram
from ..sensor.dsp import FRAME_RATE
from ..sensor.sources import RECORDINGS

AMBIGUOUS_MARGIN = 1.0   # giây quanh đoạn ngã: cửa sổ chỉ chạm một phần -> bỏ qua
HARD_NEGATIVE_P = 0.55   # = FALL_THRESHOLD lúc thu


def old_probs(folder, name):
    path = folder / f"{name}.csv"
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {round(float(r["end_sec"]), 1): float(r["prob"]) for r in csv.DictReader(f)}


def label_window(start_sec, end_sec, info):
    """1 ngã / 0 không ngã / None bỏ qua."""
    for a, b in info.get("ignore_sec", []):
        if start_sec < b and end_sec > a:
            return None
    if not info.get("has_fall"):
        return 0
    for fall in info.get("falls", []):
        a, b = fall["motion_sec"]
        if start_sec <= a and end_sec >= b:
            return 1
        if start_sec < b + AMBIGUOUS_MARGIN and end_sec > a - AMBIGUOUS_MARGIN:
            return None
    return 0


def export(labels_path, out):
    labels = json.loads(Path(labels_path).read_text(encoding="utf-8"))
    person = labels.get("person_id", 8)
    out.mkdir(parents=True, exist_ok=True)
    rows, previews = [], []
    for name, info in labels["recordings"].items():
        if info.get("status") != "confirmed":
            print(f"[bỏ qua] {name}: status={info.get('status')}")
            continue
        folder = RECORDINGS / name
        frames = np.load(folder / f"{name}.npy")
        probs = old_probs(folder, name)
        dsp, k, counts = OnlineSpectrogram(WINDOW_SIZE, STRIDE), 0, {0: 0, 1: 0, None: 0}
        (out / "npy" / name).mkdir(parents=True, exist_ok=True)
        for i, frame in enumerate(frames):
            image = dsp.push(frame)
            if image is None:
                continue
            start_frame = i + 1 - WINDOW_SIZE
            start_sec, end_sec = start_frame / FRAME_RATE, (i + 1) / FRAME_RATE
            label = label_window(start_sec, end_sec, info)
            counts[label] += 1
            k += 1
            if label is None:
                continue
            p_old = probs.get(round(end_sec, 1))
            kind = "fall" if label else ("hard_negative" if p_old is not None and p_old >= HARD_NEGATIVE_P else "nonfall")
            rel = f"npy/{name}/w{k - 1:04d}.npy"
            np.save(out / rel, image.astype(np.float32))
            rows.append(dict(person_id=person, trial_id=f"{'fall' if label else 'nonfall'}_live_{name}",
                             start_frame=start_frame, npy_path=rel, label=label, kind=kind,
                             split=info.get("split", "train"), recording=name, end_sec=round(end_sec, 1),
                             prob_old_model="" if p_old is None else round(p_old, 4)))
            if kind != "nonfall":
                previews.append((f"{name[11:16]} {end_sec:.1f}s P={p_old if p_old is not None else float('nan'):.2f}",
                                 image, kind))
        print(f"{name} [{info.get('split', 'train')}]: {counts[0]} không ngã, {counts[1]} ngã, {counts[None]} bỏ qua")
    with open(out / "windows.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    preview(previews, out / "preview_falls.png")
    return rows


def preview(items, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    cols = 8
    rows = (len(items) + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(2 * cols, 2.3 * rows), squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for ax, (title, image, kind) in zip(axes.flat, items):
        ax.imshow(image, cmap="gray")
        ax.set_title(f"{'NGÃ' if kind == 'fall' else 'âm khó'}\n{title}", fontsize=7,
                     color="darkgreen" if kind == "fall" else "darkred")
    plt.tight_layout()
    plt.savefig(path, dpi=70)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--labels", type=Path, default=RECORDINGS / "labels.json")
    parser.add_argument("--out", type=Path, default=RECORDINGS / "_training_windows")
    args = parser.parse_args()
    rows = export(args.labels, args.out)
    for split in ("train", "test"):
        sel = [r for r in rows if r["split"] == split]
        kinds = {k: sum(r["kind"] == k for r in sel) for k in ("nonfall", "hard_negative", "fall")}
        print(f"TỔNG {split}: {len(sel)} cửa sổ = {kinds['nonfall']} không ngã + {kinds['hard_negative']} âm khó + {kinds['fall']} ngã")
    print(f"-> {args.out / 'windows.csv'}, ảnh xem nhanh: {args.out / 'preview_falls.png'}")


if __name__ == "__main__":
    main()
