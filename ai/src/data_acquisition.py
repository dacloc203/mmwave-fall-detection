from acconeer.exptool import a121
import time
import csv
import os
import threading
from datetime import datetime

try:
    import winsound                                  # Windows
except ImportError:                                  # Linux/RPi: không có winsound
    winsound = None

# =================================================================
# 0. THAM SỐ CỐ ĐỊNH 
# =================================================================
SERIAL_PORT = "COM7"          # Linux: "/dev/ttyUSB0"
BAUDRATE = 115200

DATA_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data", "raw")
)

RECORD_SEC = 12.0           # mọi trial (fall, non-fall, walking): 12 s = 6 window 6.4 s (stride 1 s)
COUNTDOWN_SEC = 3           # đếm ngược trước khi ghi để vào vị trí (không bị ghi vào dữ liệu)
ACTION_CUE_SEC = 4.0        # bíp báo thực hiện động tác. person_1 thu với 4.5 s: động tác bắt đầu ~1.0 s và
                            # kết thúc ~3.4 s sau bíp (trung vị) -> bíp 4.0 s để động tác xong trước ~7.4 s,
                            # nhiều window chứa trọn hơn. Pipeline đọc action_cue_sec từng trial nên trộn được 2 mốc.
CUE_ACTIVITIES_EXCLUDED = {"walking"}   # hoạt động liên tục: không cần bíp báo động tác

# Vị trí người so với radar (ghi vào metadata để phân tích model yếu ở vùng nào)
DISTANCES_M = ["1.0", "1.6", "2.2"]     # khớp 3 lát khoảng cách của cấu hình radar
FACINGS = ["doi_dien", "nghieng_90", "quay_lung"]   # mặt người: đối diện radar / nghiêng 90° / quay lưng

# Âm báo (tần số Hz, thời lượng ms)
START_BEEP = (1000, 120)    # x2, cách nhau 50 ms: bắt đầu ghi
ACTION_BEEP = (1500, 250)   # x1: thực hiện động tác
END_BEEP = (700, 1200)      # x1 kéo dài: kết thúc trial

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
    "frame_count", "expected_frame_count", "action_cue_sec", "note",
    "distance_m", "facing",
]


# =================================================================
# 1. KẾT NỐI SENSOR (dùng chung cho mọi trial trong 1 phiên chạy script)
# =================================================================
def connect_sensor():
    client = a121.Client.open(serial_port=SERIAL_PORT, override_baudrate=BAUDRATE)
    print("Server Info:", client.server_info)

    sensor_config = a121.SensorConfig()
    sensor_config.sweep_rate = 2800
    sensor_config.sweeps_per_frame = 64
    sensor_config.frame_rate = 10
    sensor_config.hwaas = 32
    sensor_config.num_points = 3
    sensor_config.step_length = 240
    sensor_config.start_point = 400              # ~1m
    sensor_config.profile = a121.Profile.PROFILE_5
    sensor_config.prf = a121.PRF.PRF_13_0_MHz

    client.setup_session(sensor_config)
    return client


# =================================================================
# 2. ÂM BÁO + ĐẾM NGƯỢC
# =================================================================
def beep(freq_hz: int, duration_ms: int):
    if winsound is not None:
        winsound.Beep(freq_hz, duration_ms)
    else:
        print("\a", end="", flush=True)
        time.sleep(duration_ms / 1000)


def beep_async(freq_hz: int, duration_ms: int):
    """Bíp trong luồng riêng để không chặn vòng đọc frame (tránh rớt frame)."""
    threading.Thread(target=beep, args=(freq_hz, duration_ms), daemon=True).start()


def countdown_and_start_beeps(seconds: int = COUNTDOWN_SEC):
    for remaining in range(seconds, 0, -1):
        print(f"  Bắt đầu sau {remaining}...", flush=True)
        time.sleep(1)
    beep(*START_BEEP)
    time.sleep(0.05)
    beep(*START_BEEP)


# =================================================================
# 3. GHI 1 TRIAL (dùng chung cho fall & non-fall)
# =================================================================
def record_trial(client, duration_sec: float, h5_path: str, action_cue_sec: float | None = None):
    """Ghi `duration_sec` giây. Nếu có action_cue_sec: bíp báo động tác tại giây đó (tính từ lúc bắt đầu ghi)."""
    # Dọn recorder còn sót từ trial trước trước khi gắn recorder mới.
    previous_recorder = client.detach_recorder()
    if previous_recorder is not None:
        previous_recorder.close()

    recorder = a121.H5Recorder(h5_path, attachable=client)
    client.start_session()

    record_start_perf = time.perf_counter()
    frame_count = 0
    cue_pending = action_cue_sec is not None
    try:
        while (time.perf_counter() - record_start_perf) < duration_sec:
            result = client.get_next()
            frame = result.frame
            frame_count += 1
            if cue_pending and (time.perf_counter() - record_start_perf) >= action_cue_sec:
                beep_async(*ACTION_BEEP)
                cue_pending = False
                print(f"  >>> BÍP: thực hiện động tác (t={action_cue_sec:.1f}s)")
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
    beep(*END_BEEP)

    expected_frame_count = int(duration_sec * 10)  # frame_rate = 10Hz trong connect_sensor()
    drop_ratio = 1 - (frame_count / expected_frame_count)
    if drop_ratio > 0.05:
        print(f"    CẢNH BÁO: kỳ vọng ~{expected_frame_count} frame, "
              f"thực tế {frame_count} ({drop_ratio * 100:.1f}% rớt). Cân nhắc ghi lại trial này.")

    return frame_count


# =================================================================
# 4. METADATA CSV
# =================================================================
def upgrade_metadata_header(csv_path: str):
    """Metadata cũ thiếu cột mới (vd. action_cue_sec) -> ghi lại với header đầy đủ, cột mới để trống."""
    with open(csv_path, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames == METADATA_FIELDS:
            return
        rows = list(reader)
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=METADATA_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def append_metadata(csv_path: str, row: dict):
    file_exists = os.path.isfile(csv_path)
    if file_exists:
        upgrade_metadata_header(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=METADATA_FIELDS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def next_trial_index(csv_path: str, prefix: str) -> int:
    """Chọn số nhỏ nhất chưa có file H5 trong thư mục raw."""
    output_dir = os.path.dirname(csv_path)
    index = 1
    while True:
        trial_id = f"{prefix}_{index:03d}"
        h5_path = os.path.join(output_dir, f"{trial_id}.h5")
        if not os.path.exists(h5_path):
            return index
        index += 1


# =================================================================
# 5. MENU TƯƠNG TÁC CHO 1 TRIAL
# =================================================================
def choose_from_list(options, prompt, default=None):
    """Hỏi lại tới khi nhập đúng (gõ nhầm không làm dừng phiên thu). Enter = giữ `default` nếu có."""
    print(prompt)
    for i, opt in enumerate(options):
        print(f"  [{i}] {opt}" + ("  (Enter = giữ)" if opt == default else ""))
    while True:
        answer = input("Chọn số: ").strip()
        if answer == "" and default is not None:
            return default
        if answer.isdigit() and int(answer) < len(options):
            return options[int(answer)]
        print(f"  Không hợp lệ, nhập số từ 0 đến {len(options) - 1}.")


LAST_POSITION = {"distance_m": None, "facing": None}


def ask_position() -> dict:
    """Vị trí người so với radar cho trial này; Enter = giữ như trial trước."""
    LAST_POSITION["distance_m"] = choose_from_list(DISTANCES_M, "-- Khoảng cách tới radar (m) --",
                                                   LAST_POSITION["distance_m"])
    LAST_POSITION["facing"] = choose_from_list(FACINGS, "-- Hướng mặt so với radar --", LAST_POSITION["facing"])
    return dict(LAST_POSITION)


def run_fall_trial(client, out_dir: str, person_id: str, csv_path: str):
    posture_direction = choose_from_list(
        [f"{p}_{d}" for p, d in FALL_TYPES], "\n-- Chọn kiểu ngã --"
    )
    posture, direction = posture_direction.split("_", 1)
    position = ask_position()

    prefix = f"fall_{posture}_{direction}"
    idx = next_trial_index(csv_path, prefix)
    trial_id = f"{prefix}_{idx:03d}"
    h5_filename = f"{trial_id}.h5"
    h5_path = os.path.join(out_dir, h5_filename)

    print(f"\n[{trial_id}] Tư thế {posture}, ngã hướng {direction}.")
    print(f"  Nhấn Enter -> đếm ngược {COUNTDOWN_SEC}s để vào vị trí -> 2 tiếng bíp ngắn = bắt đầu ghi.")
    print(f"  Đứng/ngồi yên, NGÃ NGAY khi nghe bíp cao (giây {ACTION_CUE_SEC}). Bíp dài = kết thúc ({RECORD_SEC:.0f}s).")
    input("  Nhấn Enter khi sẵn sàng...")
    countdown_and_start_beeps()

    record_start_iso = datetime.now().isoformat()
    expected_frame_count = int(RECORD_SEC * 10)
    frame_count = record_trial(client, RECORD_SEC, h5_path, action_cue_sec=ACTION_CUE_SEC)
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
        "record_duration_sec": RECORD_SEC,
        "h5_filename": h5_filename,
        "frame_count": frame_count,
        "expected_frame_count": expected_frame_count,
        "action_cue_sec": ACTION_CUE_SEC,
        "note": note,
        **position,
    })


def run_nonfall_trial(client, out_dir: str, person_id: str, csv_path: str):
    activity = choose_from_list(NONFALL_ACTIVITIES, "\n-- Chọn hoạt động non-fall --")
    position = ask_position()
    action_cue_sec = None if activity in CUE_ACTIVITIES_EXCLUDED else ACTION_CUE_SEC

    prefix = f"nonfall_{activity}"
    idx = next_trial_index(csv_path, prefix)
    trial_id = f"{prefix}_{idx:03d}"
    h5_filename = f"{trial_id}.h5"
    h5_path = os.path.join(out_dir, h5_filename)

    print(f"\n[{trial_id}] Hoạt động: {activity}.")
    print(f"  Nhấn Enter -> đếm ngược {COUNTDOWN_SEC}s để vào vị trí -> 2 tiếng bíp ngắn = bắt đầu ghi.")
    if action_cue_sec is None:
        print(f"  Thực hiện liên tục suốt {RECORD_SEC:.0f}s. Bíp dài = kết thúc.")
    else:
        print(f"  Đứng/ngồi yên, THỰC HIỆN ngay khi nghe bíp cao (giây {action_cue_sec}). "
              f"Bíp dài = kết thúc ({RECORD_SEC:.0f}s).")
    input("  Nhấn Enter khi sẵn sàng...")
    countdown_and_start_beeps()

    record_start_iso = datetime.now().isoformat()
    expected_frame_count = int(RECORD_SEC * 10)
    frame_count = record_trial(client, RECORD_SEC, h5_path, action_cue_sec=action_cue_sec)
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
        "record_duration_sec": RECORD_SEC,
        "h5_filename": h5_filename,
        "frame_count": frame_count,
        "expected_frame_count": expected_frame_count,
        "action_cue_sec": "" if action_cue_sec is None else action_cue_sec,
        "note": note,
        **position,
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
