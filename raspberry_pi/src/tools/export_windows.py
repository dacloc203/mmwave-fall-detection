"""Xuất cửa sổ có nhãn từ bản ghi recordings/ để bổ sung dataset train (chạy trên Pi hoặc PC).

Đọc recordings/labels.json (nhãn thật do người dùng xác nhận), tạo ảnh 224x224 ĐÚNG pipeline
runtime (dsp.ColumnExtractor + spectrogram.window_to_image: cửa sổ 64 frame) với bước trượt
riêng theo từng nhóm mẫu:
  hard_negative (âm khó, model cũ P >= 0.55) : bước 0.5 s (5 frame, khớp lưới runtime)
  fall (cửa sổ chứa TRỌN falls[].motion_sec) : bước 1.0 s (10 frame)
  nonfall (không ngã thường)                 : bước 3.2 s (32 frame, khớp tập dài cũ)
và ghi theo cấu trúc ai/data/processed:
  <out>/windows.csv   person_id, trial_id, start_frame, npy_path, label (1 ngã / 0 không ngã),
                      kind, split, recording, end_sec, prob_old_model,
                      event_time_sec, event_start_sec, event_end_sec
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
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.tools"

import numpy as np

from ..model.spectrogram import WINDOW_SIZE, window_to_image
from ..sensor.dsp import FRAME_RATE, ColumnExtractor
from ..sensor.sources import RECORDINGS

AMBIGUOUS_MARGIN = 1.0   # giây quanh đoạn ngã: cửa sổ chỉ chạm một phần -> bỏ qua
HARD_NEGATIVE_P = 0.55   # = FALL_THRESHOLD lúc thu
DEFAULT_HARD_STRIDE_SEC = 0.5
DEFAULT_FALL_STRIDE_SEC = 1.0
DEFAULT_NONFALL_STRIDE_SEC = 3.2


def find_recording_file(folder: Path, name: str, suffix: str) -> Path | None:
    """Tìm <name><suffix>, hoặc file duy nhất *<suffix> trong thư mục (khi tên thư mục có hậu tố như _kote)."""
    direct = folder / f"{name}{suffix}"
    if direct.exists():
        return direct
    # bỏ qua file hiệu năng <tên>_perf.csv / <tên>_events.csv (src/perf.py) nằm cùng thư mục
    matches = sorted(p for p in folder.glob(f"*{suffix}") if not p.stem.endswith(("_perf", "_events")))
    return matches[0] if len(matches) == 1 else None


def old_probs(folder, name):
    path = find_recording_file(folder, name, ".csv")
    if path is None:
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {round(float(r["end_sec"]), 1): float(r["prob"]) for r in csv.DictReader(f)}


def stride_to_frames(stride_sec: float) -> int:
    """Đổi bước trượt (giây) sang số frame ở FRAME_RATE (10 Hz)."""
    frames = int(round(stride_sec * FRAME_RATE))
    if frames <= 0 or not np.isclose(frames / FRAME_RATE, stride_sec, atol=1e-6):
        raise ValueError(f"stride {stride_sec}s phải là bội số dương của {1 / FRAME_RATE:.1f}s")
    return frames


def classify_window(start_sec, end_sec, info):
    """Trả về (1, fall_dict) / (0, None) / (None, None) nếu bỏ qua."""
    for a, b in info.get("ignore_sec", []):
        if start_sec < b and end_sec > a:
            return None, None
    if not info.get("has_fall"):
        return 0, None
    for fall in info.get("falls", []):
        a, b = fall["motion_sec"]
        if start_sec <= a and end_sec >= b:
            return 1, fall
        if start_sec < b + AMBIGUOUS_MARGIN and end_sec > a - AMBIGUOUS_MARGIN:
            return None, None
    return 0, None


def label_window(start_sec, end_sec, info):
    """1 ngã / 0 không ngã / None bỏ qua."""
    label, _ = classify_window(start_sec, end_sec, info)
    return label


def lookup_prob(probs: dict, end_sec: float, tol: float = 0.2):
    """Tra xác suất model cũ tại end_sec; cho phép lệch tối đa tol giây (khi bản ghi từng mất frame làm lệch pha 0.1–0.2 s)."""
    key = round(end_sec, 1)
    if key in probs:
        return probs[key]
    best_p, best_d = None, tol + 1e-9
    for d in (-0.2, -0.1, 0.1, 0.2):
        if abs(d) <= best_d:
            cand = round(key + d, 1)
            if cand in probs and abs(d) < best_d:
                best_p, best_d = probs[cand], abs(d)
    return best_p


def select_windows(n_frames: int, info: dict, probs: dict,
                   hard_stride_sec: float = DEFAULT_HARD_STRIDE_SEC,
                   fall_stride_sec: float = DEFAULT_FALL_STRIDE_SEC,
                   nonfall_stride_sec: float = DEFAULT_NONFALL_STRIDE_SEC) -> list[dict]:
    """Chọn các start_frame theo bước trượt riêng cho âm khó, ngã và không ngã thường."""
    max_start = n_frames - WINDOW_SIZE
    if max_start < 0:
        return []
    hard_step = stride_to_frames(hard_stride_sec)
    fall_step = stride_to_frames(fall_stride_sec)
    nonfall_step = stride_to_frames(nonfall_stride_sec)

    selected = {}
    hard_frames = []
    for sf in range(0, max_start + 1, hard_step):
        start_sec, end_sec = sf / FRAME_RATE, (sf + WINDOW_SIZE) / FRAME_RATE
        label, _ = classify_window(start_sec, end_sec, info)
        if label != 0:
            continue
        p_old = lookup_prob(probs, end_sec)
        if p_old is not None and p_old >= HARD_NEGATIVE_P:
            selected[sf] = dict(start_frame=sf, start_sec=start_sec, end_sec=end_sec,
                                label=0, kind="hard_negative", p_old=p_old, fall=None)
            hard_frames.append(sf)

    for sf in range(0, max_start + 1, fall_step):
        start_sec, end_sec = sf / FRAME_RATE, (sf + WINDOW_SIZE) / FRAME_RATE
        label, fall = classify_window(start_sec, end_sec, info)
        if label == 1:
            selected[sf] = dict(start_frame=sf, start_sec=start_sec, end_sec=end_sec,
                                label=1, kind="fall", p_old=lookup_prob(probs, end_sec), fall=fall)

    near_tol = hard_step // 2
    for sf in range(0, max_start + 1, nonfall_step):
        if sf in selected or any(abs(sf - hf) <= near_tol for hf in hard_frames):
            continue
        start_sec, end_sec = sf / FRAME_RATE, (sf + WINDOW_SIZE) / FRAME_RATE
        label, _ = classify_window(start_sec, end_sec, info)
        if label != 0:
            continue
        p_old = lookup_prob(probs, end_sec)
        if p_old is not None and p_old >= HARD_NEGATIVE_P:
            continue
        selected[sf] = dict(start_frame=sf, start_sec=start_sec, end_sec=end_sec,
                            label=0, kind="nonfall", p_old=p_old, fall=None)

    return [selected[sf] for sf in sorted(selected)]


def export(labels_path, out, hard_stride_sec=DEFAULT_HARD_STRIDE_SEC,
           fall_stride_sec=DEFAULT_FALL_STRIDE_SEC, nonfall_stride_sec=DEFAULT_NONFALL_STRIDE_SEC):
    labels = json.loads(Path(labels_path).read_text(encoding="utf-8"))
    person = labels.get("person_id", 8)
    out.mkdir(parents=True, exist_ok=True)
    npy_root = out / "npy"
    if npy_root.exists():
        shutil.rmtree(npy_root)
    npy_root.mkdir(parents=True, exist_ok=True)

    extractor = ColumnExtractor()
    rows, previews = [], []
    for name, info in labels["recordings"].items():
        if info.get("status") != "confirmed":
            print(f"[bỏ qua] {name}: status={info.get('status')}")
            continue
        folder = RECORDINGS / name
        npy_file = find_recording_file(folder, name, ".npy")
        if npy_file is None:
            print(f"[bỏ qua] {name}: không thấy file .npy trong {folder}")
            continue
        frames = np.load(npy_file)
        probs = old_probs(folder, name)
        picked = select_windows(len(frames), info, probs,
                                hard_stride_sec=hard_stride_sec,
                                fall_stride_sec=fall_stride_sec,
                                nonfall_stride_sec=nonfall_stride_sec)
        counts = {"nonfall": 0, "hard_negative": 0, "fall": 0}
        if not picked:
            print(f"{name} [{info.get('split', 'train')}]: 0 cửa sổ")
            continue

        columns = np.stack([extractor.column(frame) for frame in frames], axis=1)
        (npy_root / name).mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(picked):
            sf = item["start_frame"]
            end_sec = item["end_sec"]
            label = item["label"]
            kind = item["kind"]
            p_old = item["p_old"]
            fall = item["fall"]
            image = window_to_image(columns[:, sf:sf + WINDOW_SIZE])
            rel = f"npy/{name}/w{idx:04d}.npy"
            np.save(out / rel, image.astype(np.float32))
            counts[kind] += 1
            rows.append(dict(
                person_id=info.get("person_id", person),   # bản ghi của người khác ghi đè person_id chung
                trial_id=f"{'fall' if label else 'nonfall'}_live_{name}",
                start_frame=sf,
                npy_path=rel,
                label=label,
                kind=kind,
                split=info.get("split", "train"),
                recording=name,
                end_sec=round(end_sec, 1),
                prob_old_model="" if p_old is None else round(p_old, 4),
                event_time_sec="" if not fall else fall.get("peak_sec", ""),
                event_start_sec="" if not fall else fall["motion_sec"][0],
                event_end_sec="" if not fall else fall["motion_sec"][1],
            ))
            if kind != "nonfall":
                previews.append((f"{name[11:16]} {end_sec:.1f}s P={p_old if p_old is not None else float('nan'):.2f}",
                                 image, kind))
        print(f"{name} [{info.get('split', 'train')}]: {counts['nonfall']} không ngã, "
              f"{counts['hard_negative']} âm khó, {counts['fall']} ngã")

    fieldnames = ["person_id", "trial_id", "start_frame", "npy_path", "label", "kind", "split",
                  "recording", "end_sec", "prob_old_model", "event_time_sec", "event_start_sec", "event_end_sec"]
    with open(out / "windows.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    preview(previews, out / "preview_falls.png")
    return rows


def preview(items, path):
    if not items:
        return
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
    parser.add_argument("--hard-stride", type=float, default=DEFAULT_HARD_STRIDE_SEC,
                        help="bước trượt (giây) cho mẫu âm khó (mặc định 0.5)")
    parser.add_argument("--fall-stride", type=float, default=DEFAULT_FALL_STRIDE_SEC,
                        help="bước trượt (giây) cho mẫu ngã (mặc định 1.0)")
    parser.add_argument("--nonfall-stride", type=float, default=DEFAULT_NONFALL_STRIDE_SEC,
                        help="bước trượt (giây) cho mẫu không ngã thường (mặc định 3.2)")
    args = parser.parse_args()
    rows = export(args.labels, args.out,
                  hard_stride_sec=args.hard_stride,
                  fall_stride_sec=args.fall_stride,
                  nonfall_stride_sec=args.nonfall_stride)
    for split in ("train", "test"):
        sel = [r for r in rows if r["split"] == split]
        kinds = {k: sum(r["kind"] == k for r in sel) for k in ("nonfall", "hard_negative", "fall")}
        print(f"TỔNG {split}: {len(sel)} cửa sổ = {kinds['nonfall']} không ngã + {kinds['hard_negative']} âm khó + {kinds['fall']} ngã")
    print(f"-> {args.out / 'windows.csv'}, ảnh xem nhanh: {args.out / 'preview_falls.png'}")


if __name__ == "__main__":
    main()
