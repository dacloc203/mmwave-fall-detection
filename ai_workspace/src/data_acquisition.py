"""
Thu dữ liệu thô từ XM125 (A121) qua UART/USB-C.
Yêu cầu: pip install acconeer-exptool

LƯU Ý: Chỉ lo phần thu/ghi raw, KHÔNG xử lý DSP ở đây
(tránh rớt frame do vòng lặp đọc UART bị chặn bởi tính toán nặng).
DSP/cắt sliding window/xuất ảnh full-trial nằm ở signal_processing.py + image_preprocessing.py, 
chạy offline sau khi có file .h5.
"""

from acconeer.exptool import a121
import numpy as np
import time
import csv
import json
import os
from datetime import datetime

# =================================================================
# 0. THAM SỐ CỐ ĐỊNH 
# =================================================================
SERIAL_PORT = "COM4"          # Linux: "/dev/ttyUSB0"
BAUDRATE = 115200

DATA_ROOT = "D:/capstone_project/ai_workspace/data-raw"  # đổi path cho phù hợp

FALL_RECORD_SEC = 15.0   # đủ dài cho toàn bộ trial ngã

NONFALL_RECORD_SEC = 75.0      # 60-90s, hoạt động diễn ra liên tục, mọi window đều hợp lệ

BASELINE_SEC = 30.0

# Taxonomy theo kịch bản
FALL_TYPES = [
    ("standing", "forward"), ("standing", "side"), ("standing", "backward"),
    ("sitting", "forward"), ("sitting", "side"),
]
NONFALL_ACTIVITIES = [
    "walking", "sitting_down", "standing_up", "picking_up", "lying_down",
]

METADATA_FIELDS = [
    "trial_id", "person_id", "label", "posture", "direction",
    "activity", "record_start_iso", "record_duration_sec", "h5_filename",
    "frame_count", "expected_frame_count", "note",
]


# =================================================================
# 1. KẾT NỐI SENSOR (dùng chung cho mọi trial trong 1 phiên chạy script)
# =================================================================
def connect_sensor():
    client = a121.Client.open(serial_port=SERIAL_PORT, override_baudrate=BAUDRATE)
    print("Server Info:", client.server_info)

    sensor_config = a121.SensorConfig()
    sensor_config.sweep_rate = 2000
    sensor_config.sweeps_per_frame = 64
    sensor_config.frame_rate = 10
    sensor_config.hwaas = 16
    sensor_config.num_points = 3
    sensor_config.step_length = 360
    sensor_config.start_point = 400              # ~1m
    sensor_config.profile = a121.Profile.PROFILE_5
    sensor_config.prf = a121.PRF.PRF_13_0_MHz

    client.setup_session(sensor_config)
    return client


# =================================================================
# 2. GHI 1 TRIAL (dùng chung cho fall & non-fall)
# =================================================================
def record_trial(client, duration_sec: float, h5_path: str):
    # Dọn recorder còn sót từ trial trước trước khi gắn recorder mới.
    previous_recorder = client.detach_recorder()
    if previous_recorder is not None:
        previous_recorder.close()

    recorder = a121.H5Recorder(h5_path, attachable=client)
    client.start_session()

    record_start_perf = time.perf_counter()
    frame_count = 0
    try:
        while (time.perf_counter() - record_start_perf) < duration_sec:
            result = client.get_next()
            frame = result.frame
            frame_count += 1
            if frame_count % 20 == 0:
                elapsed = time.perf_counter() - record_start_perf
                print(f"  t={elapsed:5.1f}s | frame#{frame_count} | shape={frame.shape}")
    finally:
        try:
            client.stop_session()
        except Exception:
            pass
        try:
            detached_recorder = client.detach_recorder()
            if detached_recorder is not None:
                detached_recorder.close()
        except Exception:
            pass

    expected_frame_count = int(duration_sec * 10)  # frame_rate = 10Hz trong connect_sensor()
    drop_ratio = 1 - (frame_count / expected_frame_count)
    if drop_ratio > 0.05:
        print(f"  ⚠️  CẢNH BÁO: kỳ vọng ~{expected_frame_count} frame, "
              f"thực tế {frame_count} ({drop_ratio * 100:.1f}% rớt). Cân nhắc ghi lại trial này.")

    return frame_count


# =================================================================
# 3. BASELINE (đo 1 lần đầu phiên làm việc, không ai di chuyển)
# =================================================================
def record_baseline(client, out_dir: str):
    print(f"\n[BASELINE] Giữ nguyên hiện trường, KHÔNG ai di chuyển trong {BASELINE_SEC:.0f}s.")
    input("  Nhấn Enter khi sẵn sàng để bắt đầu đo...")
    h5_path = os.path.join(out_dir, "baseline.h5")
    frame_count = record_trial(client, BASELINE_SEC, h5_path)
    baseline_info = {
        "h5_filename": os.path.basename(h5_path),
        "duration_sec": BASELINE_SEC,
        "frame_count": frame_count,
        "recorded_at_iso": datetime.now().isoformat(),
        "note": "Giá trị energy thật tính offline từ file .h5 này, xem signal_processing.py",
    }
    with open(os.path.join(out_dir, "baseline_energy.json"), "w", encoding="utf-8") as f:
        json.dump(baseline_info, f, ensure_ascii=False, indent=2)
    print(f"  Đã lưu baseline: {h5_path}")


# =================================================================
# 4. METADATA CSV
# =================================================================
def append_metadata(csv_path: str, row: dict):
    file_exists = os.path.isfile(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=METADATA_FIELDS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def next_trial_index(csv_path: str, prefix: str) -> int:
    """Chọn số trial chưa được dùng trong metadata hoặc trên đĩa."""
    used_trial_ids = set()
    if os.path.isfile(csv_path):
        with open(csv_path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                trial_id = row.get("trial_id", "")
                if trial_id.startswith(f"{prefix}_"):
                    used_trial_ids.add(trial_id)

    output_dir = os.path.dirname(csv_path)
    index = 1
    while True:
        trial_id = f"{prefix}_{index:03d}"
        h5_path = os.path.join(output_dir, f"{trial_id}.h5")
        if trial_id not in used_trial_ids and not os.path.exists(h5_path):
            return index
        index += 1


# =================================================================
# 5. MENU TƯƠNG TÁC CHO 1 TRIAL
# =================================================================
def choose_from_list(options, prompt):
    print(prompt)
    for i, opt in enumerate(options):
        print(f"  [{i}] {opt}")
    idx = int(input("Chọn số: ").strip())
    return options[idx]


def run_fall_trial(client, out_dir: str, person_id: str, csv_path: str):
    posture_direction = choose_from_list(
        [f"{p}_{d}" for p, d in FALL_TYPES], "\n-- Chọn kiểu ngã --"
    )
    posture, direction = posture_direction.split("_", 1)

    prefix = f"fall_{posture}_{direction}"
    idx = next_trial_index(csv_path, prefix)
    trial_id = f"{prefix}_{idx:03d}"
    h5_filename = f"{trial_id}.h5"
    h5_path = os.path.join(out_dir, h5_filename)

    print(f"\n[{trial_id}] Vào vị trí, chuẩn bị tư thế {posture}.")
    print(f"  Ghi sẽ kéo dài {FALL_RECORD_SEC:.0f}s. Thực hiện hành động ngã vào khoảng giữa "
            f"recording (khoảng giây {FALL_RECORD_SEC / 2:.1f}, không cần chính xác tuyệt đối).")
    input("  Nhấn Enter khi sẵn sàng để bắt đầu ghi...")

    record_start_iso = datetime.now().isoformat()
    expected_frame_count = int(FALL_RECORD_SEC * 10)
    frame_count = record_trial(client, FALL_RECORD_SEC, h5_path)
    print(f"  Xong trial. {frame_count} frame đã ghi.")
    note = input("  Ghi chú biến thể quan sát được (Enter nếu không có): ").strip()

    append_metadata(csv_path, {
        "trial_id": trial_id,
        "person_id": person_id,
        "label": "fall",
        "posture": posture,
        "direction": direction,
        "activity": "",
        "record_start_iso": record_start_iso,
        "record_duration_sec": FALL_RECORD_SEC,
        "h5_filename": h5_filename,
        "frame_count": frame_count,
        "expected_frame_count": expected_frame_count,
        "note": note,
    })


def run_nonfall_trial(client, out_dir: str, person_id: str, csv_path: str):
    activity = choose_from_list(NONFALL_ACTIVITIES, "\n-- Chọn hoạt động non-fall --")

    prefix = f"nonfall_{activity}"
    idx = next_trial_index(csv_path, prefix)
    trial_id = f"{prefix}_{idx:03d}"
    h5_filename = f"{trial_id}.h5"
    h5_path = os.path.join(out_dir, h5_filename)

    print(f"\n[{trial_id}] Chuẩn bị thực hiện hoạt động: {activity}.")
    print(f"  Ghi liên tục {NONFALL_RECORD_SEC:.0f}s.")
    input("  Nhấn Enter khi sẵn sàng để bắt đầu ghi...")

    record_start_iso = datetime.now().isoformat()
    expected_frame_count = int(NONFALL_RECORD_SEC * 10)
    frame_count = record_trial(client, NONFALL_RECORD_SEC, h5_path)
    print(f"  Xong trial. {frame_count} frame đã ghi.")
    note = input("  Ghi chú biến thể quan sát được (Enter nếu không có): ").strip()

    append_metadata(csv_path, {
        "trial_id": trial_id,
        "person_id": person_id,
        "label": "non-fall",
        "posture": "",
        "direction": "",
        "activity": activity,
        "record_start_iso": record_start_iso,
        "record_duration_sec": NONFALL_RECORD_SEC,
        "h5_filename": h5_filename,
        "frame_count": frame_count,
        "expected_frame_count": expected_frame_count,
        "note": note,
    })


# =================================================================
# MAIN
# =================================================================
if __name__ == "__main__":
    person_id = input("Nhập person_id: ").strip()
    out_dir = os.path.join(DATA_ROOT, f"person_{person_id}")
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "metadata.csv")

    client = connect_sensor()

    try:
        if not os.path.isfile(os.path.join(out_dir, "baseline_energy.json")):
            record_baseline(client, out_dir)
        else:
            print("Đã có baseline_energy.json, bỏ qua bước đo baseline.")

        while True:
            mode = input("\nChọn chế độ [fall / nonfall / quit]: ").strip().lower()
            if mode == "fall":
                run_fall_trial(client, out_dir, person_id, csv_path)
            elif mode == "nonfall":
                run_nonfall_trial(client, out_dir, person_id, csv_path)
            elif mode == "quit":
                break
            else:
                print("Không hợp lệ, nhập lại.")
    finally:
        try:
            client.close()
        except Exception:
            pass
        print(f"\nHoàn tất phiên thu cho person_id={person_id}. Thư mục: {out_dir}")
