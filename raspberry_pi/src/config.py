"""Cấu hình tập trung cho runtime trên Pi (chuyển từ code_IOT/config.py).
GPIO dùng số BCM, không dùng số chân vật lý. Sửa cấu hình tại đây; cờ dòng lệnh
của src/main.py (--broker, --device-id, --port, --threshold, ...) ghi đè khi cần.

Ai đọc gì:
  core 0 (sensor/xm125.py)     RADAR_*
  core 1 (model, workers.py)    MODEL_PATH, WINDOW/STRIDE, TORCH_THREADS
  core 2 (alert/)               ngưỡng báo ngã, GPIO (thread actuator),
                                MQTT/Wi-Fi/SIM (thread network)
  main process (main.py)        SIMULATION_MODE, RECORD_*
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]   # thư mục raspberry_pi/

# ================= MQTT / BRIDGE (core 2, thread network) =================
BROKER = os.environ.get("MQTT_HOST", "15.134.228.181")  # IPv4: SIM_MODE internet kiểm tra route theo IP.
PORT = 1883
# Phải trùng device ID trên bridge/app. Không đổi các topic cũ.
# Bridge gửi JSON retained trên system/alert_state; Pi KHÔNG tự tạo alert_id.
# Nút nhấn-rồi-nhả (hoặc phím s) -> tắt còi + ACK QoS1 đúng alert_id/revision của bridge.
# Lệnh dismiss từ app chỉ tắt còi, không lặp ACK. ACK chờ gửi lại nằm trong RAM.
DEVICE_ID = os.environ.get("DEVICE_ID", "pi-01")
HEARTBEAT_SECONDS = 5.0     # system/heartbeat; app báo mất Pi sau 15 s không có heartbeat.
MQTT_ACK_TIMEOUT = 10.0     # Giây chờ PUBACK của radar/fall_alert (QoS1) trước khi log cảnh báo.

# ================= GPIO (core 2, thread actuator) =================
RELAY_PIN = 24     # chân vật lý 18: relay/còi
BUTTON_PIN = 16    # chân vật lý 36: nút tắt còi/ACK, nối xuống GND (pull-up nội)
RELAY_ACTIVE_LOW = False
DEBOUNCE_SECONDS = 0.050
# LED trạng thái tùy chọn (--leds). None = chưa nối LED. Không được trùng các chân ở trên.
LED_RED_PIN = None
LED_GREEN_PIN = None
# PWR_EN_SIM: BCM23 (chân vật lý 16), mức CAO khi cần modem SIM.
# Là tín hiệu enable HIGH cho MẠCH NGOÀI (MOSFET/regulator), KHÔNG cấp nguồn modem
# trực tiếp từ GPIO và KHÔNG tương đương chân PWRKEY. LOW khi khởi động/thoát.
# Chỉ thread actuator ghi chân này; thread network chỉ YÊU CẦU bật/tắt.
PWR_EN_SIM = 23

# ================= NGUỒN TÉ NGÃ: MÔ PHỎNG / RADAR THẬT =================
# SIMULATION_MODE = True : không mở radar, không nạp model; ngã bằng phím f.
#   python -m src.main --keyboard   (f: ngã, s: tắt còi, w: giả mất Wi-Fi, r: Wi-Fi thật, q: thoát)
#   Relay/MQTT/SIM vẫn chạy THẬT.
# SIMULATION_MODE = False: radar XM125 (core 0) + MobileNetV2 (core 1) + core 2.
#   python -m src.main --keyboard   (thêm --mock để dùng radar giả của exptool)
# Chế độ thật khóa phím f/w. Nút tắt còi và dismiss từ app vẫn hoạt động.
SIMULATION_MODE = False

# ---- Radar XM125 (core 0) ----
# Đọc bằng acconeer-exptool. Không để chương trình khác (exptool GUI, minicom) mở cùng cổng.
# Kiểm tra cổng: python -m serial.tools.list_ports -v; ưu tiên /dev/serial/by-id/...
RADAR_PORT = os.environ.get("RADAR_PORT", "/dev/ttyUSB0")
RADAR_BAUD = 115200
# Cấu hình sensor PHẢI KHỚP lúc thu dữ liệu train (data_acquisition.connect_sensor).
# Sai một thông số -> ảnh lệch phân phối, model sai. sensor/dsp.py kiểm tra khớp.
RADAR_SENSOR = dict(sweep_rate=2800, sweeps_per_frame=64, frame_rate=10, hwaas=32,
                    num_points=3, step_length=240, start_point=400)
RADAR_PROFILE = "PROFILE_5"    # a121.Profile.PROFILE_5
RADAR_PRF = "PRF_13_0_MHz"     # a121.PRF.PRF_13_0_MHz
# Mất radar (rút cáp, lỗi UART) hoặc chưa cắm lúc khởi động: đóng cổng, chờ rồi mở lại,
# THỬ MÃI (như code_IOT). Trong lúc đó relay/nút/MQTT/SIM vẫn chạy; core 2 báo
# radar_status=disconnected sau WATCHDOG_SECONDS không có kết quả model.
RADAR_RETRY_SECONDS = 5.0

# ---- Model (core 1) ----
# Checkpoint MobileNetV2 (dict 'model_state_dict', 2 lớp, lớp 1 = ngã).
# Đường dẫn tuyệt đối, hoặc tương đối với thư mục raspberry_pi.
# 2026-12-04: dùng model _final (đổi tên từ _live_v3, nonfall-stride 6.4s, live-weight 2.0, kèm .policy.json).
# Quay lại model cũ: đổi thành "models/mobilenet_v2_radar_live_v2.pt", "models/mobilenet_v2_radar_live.pt"
# hoặc "models/mobilenet_v2_radar.pt" (giữ làm backup), hoặc chạy một lần với --checkpoint ...
MODEL_PATH = "models/mobilenet_v2_radar_final.pt"
TORCH_THREADS = 1    # Đo trên Pi 4: 1 thread ~210 ms/lần, nhanh hơn 2 thread.
# Cửa sổ 64 frame (6.4 s) và bước 5 frame (0.5 s) cố định trong model/spectrogram.py.

# ---- Luật báo ngã (core 2, alert/alarm_rules.py EventAlarm) ----
# - Báo ngã khi P(fall) >= FALL_THRESHOLD trong CONFIRM_WINDOWS cửa sổ LIÊN TIẾP.
# - Sau khi báo: chờ 1 cửa sổ < FALL_THRESHOLD là hết đợt ngã, mới được báo lần mới.
# - COOLDOWN_SECONDS tính từ lúc báo; trong khoảng này điểm cao không được đếm.
# Đặt cả ba = None để dùng policy .policy.json đi kèm checkpoint (vd. model _final).
# (2026-12-04: FALL_THRESHOLD và CONFIRM_WINDOWS khớp mobilenet_v2_radar_final.policy.json;
#  2026-12-11: COOLDOWN_SECONDS = 10.0 ghi đè mức 3.0 của .policy.json để khớp PRE_ALARM_SECONDS = 10.0
#  và chống báo đúp sau khi hủy nút hoặc hậu té ngã.)
FALL_THRESHOLD = 0.6
CONFIRM_WINDOWS = 3   # 2026-11-29: 2 -> 3 (báo nhầm khi đi ra khỏi vùng quét, xem CLAUDE.md)
COOLDOWN_SECONDS = 10.0
WATCHDOG_SECONDS = 10.0  # Không có kết quả model quá lâu -> báo radar mất tín hiệu.
# Cảnh báo 2 giai đoạn (pre-alarm / grace period): bật còi tại chỗ trước, chờ tối đa
# PRE_ALARM_SECONDS giây rồi mới gửi MQTT/FCM/SIM. Nhấn nút tắt BCM16 (hoặc phím s)
# trong thời gian chờ sẽ hủy cục bộ (không báo lên app). Đặt 0.0 để gửi mạng ngay.
PRE_ALARM_SECONDS = 10.0


# ---- Ghi lại phiên quét radar (main process + core 0) ----
# Chạy radar (thật hoặc --mock): khi thoát (q, Ctrl+C, systemctl stop) lưu vào
# RECORDINGS_DIR/<tên>/<tên>.npy (frame I/Q thô), .csv (P(fall) từng cửa sổ), .json, .png.
# Tên mặc định theo thời gian bắt đầu (vd. 2026-11-29_14-30-05); đổi bằng --record TÊN,
# tắt bằng --no-record. Frame nằm trong RAM ~5.5 MB/giờ đến lúc thoát.
RECORD_ENABLED = True
RECORDINGS_DIR = PROJECT_ROOT / "recordings"

# ====================== SIM QUA UART GPIO14/15 (core 2, thread network) ======================
# GPIO14/TXD (chân 8) -> RX modem; GPIO15/RXD (chân 10) <- TX modem.
# Bật UART, tắt serial login console. Dùng /dev/serial0, không đoán ttyAMA0.
# UART Pi là logic 3.3V; module trần có thể 1.8V: CẦN ĐỔI MỨC PHÙ HỢP.
#
# HAI CHẾ ĐỘ SIM LOẠI TRỪ NHAU (cùng dùng UART /dev/serial0), chọn MỘT:
#   "internet": mất Wi-Fi/WAN -> PWR_EN_SIM HIGH -> PPP qua SIM -> MQTT đi qua 4G.
#               Cần chạy src/tools/setup_sim_ppp.py + setup_wifi_probe.py một lần. Không gọi/SMS.
#               Cũng theo lệnh app/control/network (wifi/sim/auto).
#   "call_sms": mất Wi-Fi/WAN + té ngã -> PWR_EN_SIM HIGH -> gửi SMS rồi gọi SIM_PHONE.
#               Cần SIM_PHONE và SIM_ALERT_ENABLED=True. HIGH thêm SIM_POWER_HOLD_SECONDS.
SIM_MODE = "internet"
SIM_ALERT_ENABLED = False  # Chỉ có tác dụng trong call_sms.
# Phím f trong chế độ mô phỏng VẪN tạo gọi/SMS THẬT nếu Wi-Fi mất và số đã cấu hình.

SIM_POWER_ON_DELAY = 15.0      # Giây chờ modem khởi động sau khi enable. Chỉnh theo module.
SIM_POWER_HOLD_SECONDS = 60.0  # call_sms: giữ nguồn thêm sau khi Wi-Fi trở lại.
# Tắt nguồn tối thiểu trước khi bật lại: C4 1000uF + điện trở xả 2.2k (tau ~2.2s)
# cần ~11s để về 0V. Nếu VCC_SIM còn điện dư, bo SIM KHÔNG tự khởi động.
SIM_POWER_OFF_MIN_SECONDS = 15.0
# internet: sau SIM_POWER_ON_DELAY, gửi AT tối đa SIM_AT_TIMEOUT giây. Không có OK -> tắt
# nguồn, chờ, bật lại. Sau SIM_POWER_RETRY_LIMIT lần lỗi: chờ SIM_POWER_RETRY_BACKOFF.
SIM_AT_TIMEOUT = 20.0
SIM_POWER_RETRY_LIMIT = 3
SIM_POWER_RETRY_BACKOFF = 120.0
# PPP đã start nhưng chưa có đường tới broker qua ppp-sim quá lâu -> khởi động lại modem.
SIM_PPP_STALL_SECONDS = 120.0
# Khi modem TẮT nguồn, GPIO14/15 về input pull-down để Pi không cấp ngược điện vào
# VCC_SIM qua UART (~0.6V). Trả về UART trước khi gửi AT/PPP. Cần user thuộc nhóm gpio.
SIM_UART_ISOLATE = True
SIM_PORT = "/dev/serial0"
SIM_BAUD = int(os.environ.get("SIM_BAUD", "115200"))  # Xác nhận theo modem.
SIM_PHONE = os.environ.get("SIM_PHONE", "")  # Dạng +84912345678 (export SIM_PHONE=...).
SIM_CALL_SECONDS = 25       # Thời gian tối đa tính từ khi ATD được chấp nhận.
SIM_COOLDOWN_SECONDS = 120  # Gom các sự kiện gần nhau để tránh gọi liên tục.
SIM_EVENT_TTL = 180         # Bỏ yêu cầu chưa xử lý quá cũ; queue chỉ nằm trong RAM.
SIM_SETUP_TIMEOUT = 75      # Chờ modem boot, SIM READY, đăng ký mạng.
WIFI_INTERFACE = "wlan0"
WIFI_POLL_SECONDS = 1.0
WIFI_STALE_SECONDS = 4.0
