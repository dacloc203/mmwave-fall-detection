"""Cấu hình tập trung. GPIO dùng số BCM, không dùng số chân vật lý.
Chỉ sửa cấu hình tại đây; không cần sửa bản sao ở các module khác.
"""
import os
from pathlib import Path

# Đặt thư mục code_IOT trong raspberry_pi như README.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

BROKER = "15.134.228.181"
PORT = 1883
RELAY_PIN = 24     # chan vat ly 18
BUTTON_PIN = 16    # chan vat ly 36
RELAY_ACTIVE_LOW = False
DEBOUNCE_SECONDS = 0.050


# ================= ACK CHO BRIDGE FCM MOI ================================
# Phai trung --device-id pi-01 tren server. Khong doi cac topic cu.
# Bridge gui JSON retained tren system/alert_state. Pi KHONG tu tao alert_id.
# Nut BCM16 (chan vat ly 36) noi xuong GND: nhan-roi-nha -> tat coi + ACK.
# Phim s + Enter thu cung logic. Lenh dismiss tu app chi tat coi, khong lap ACK.
# ACK QoS1, retain=False; chi dung dung alert_id/revision nhan tu bridge.
# Chi xac nhan hoan tat khi bridge tra state inactive/revision moi.
# ACK cho gui lai nam trong RAM: thoat/reboot Pi se mat yeu cau chua gui.
# Neu nhan nut qua som, cho state toi da 10s; qua han can nhan lai.
# SIM goi/SMS da xep hang van theo logic cu; ACK nay chi dung FCM va tat coi.
DEVICE_ID = os.environ.get("DEVICE_ID", "pi-01")
ALERT_STATE_TOPIC = "system/alert_state"
HARDWARE_ACK_TOPIC = "device/alert_ack"
ACK_RETRY_SECONDS = 2.0
ACK_STATE_WAIT_SECONDS = 10.0


# ================= HUONG DAN CHUYEN MO PHONG -> RADAR THAT =================
# Hien tai: GIU dong SIMULATION_MODE = True de chay code mo phong cu.
# python code_IOT/main.py --keyboard  (f + Enter: nga; s: tat coi; q: thoat)
# Khi da hoan thien RadarAdapter trong radar_adapter.py:
#   1) COMMENT dong True, BO COMMENT dong False.
#   2) Dien SERIAL_PORT, SERIAL_BAUD, MODEL_PATH; sua giao thuc UART neu can.
#   3) Hoan thien 4 ham cua RadarAdapter, sau do dat ADAPTER_READY = True.
#   4) Chay python code_IOT/main.py (khong can --keyboard).
# Khong xoa code mo phong. Che do that tu vo hieu hoa nut gia nga va phim f.
# Nut tat coi vat ly va lenh dismiss tu app van hoat dong trong ca hai che do.
SIMULATION_MODE = True
# SIMULATION_MODE = False

SERIAL_PORT = "/dev/ttyUSB0"  # Kiem tra: python -m serial.tools.list_ports -v
# Uu tien /dev/serial/by-id/... neu co; khong doan thu tu ttyUSB0/ttyACM0.
SERIAL_BAUD = None  # BAT BUOC dien dung baud cua firmware radar, khong tu doan.
MODEL_PATH = ""    # Duong dan tuyet doi, hoac tuong doi voi thu muc raspberry_pi.
ADAPTER_READY = False
# Chi dat True SAU KHI thay cac NotImplementedError trong RadarAdapter.

# CAC GIA TRI DUOI DAY CHI LA VI DU KHOI DAU, CAN HIEU CHINH TREN TAP VALIDATION.
FALL_THRESHOLD = 0.80
CLEAR_THRESHOLD = 0.30
CONFIRM_WINDOWS = 3
CLEAR_WINDOWS = 3
# So cua so LIEN TIEP, khong phai so frame radar. Phu thuoc stride cua model.
RESULT_MAX_AGE = 3.0  # Giay toi da giua cac ket qua; tang neu inference cham hon.
STREAM_TIMEOUT = 5.0 # Khong co byte UART trong khoang nay -> ket noi lai.


# ====================== SIM QUA UART GPIO14/15 ===========================
# GPIO14/TXD (chan 8) -> RX modem; GPIO15/RXD (chan 10) <- TX modem.
# Bat UART, tat serial login console. Dung /dev/serial0, khong doan ttyAMA0.
# UART Pi la logic 3.3V; module tran co the 1.8V: CAN DOI MUC PHU HOP.
# PWR_EN_SIM: BCM23 (chan vat ly 16), muc CAO khi Pi mat ket noi Wi-Fi.
# Day la tin hieu enable HIGH cho MACH NGOAI (MOSFET/regulator), KHONG cap
# nguon modem truc tiep tu GPIO va KHONG tuong duong chan PWRKEY.
# Mac dinh LOW khi khoi dong/thoat chuong trinh (BCM23 co pull-down luc boot).
# - SIM_MODE="internet": HIGH khi can SIM (mat lien ket wlan0, WAN loi 3 vong,
#   phim w, hoac app chon sim). Cho SIM_POWER_ON_DELAY roi moi quay so PPP;
#   khi Wi-Fi phuc hoi on dinh: dung PPP TRUOC, sau do moi ve LOW.
# - SIM_MODE="call_sms": HIGH khi mat Wi-Fi/WAN; giu them SIM_POWER_HOLD_SECONDS
#   va giu suot luc SMS/cuoc goi dang xu ly.
PWR_EN_SIM = 23
SIM_POWER_ON_DELAY = 15.0      # Giay cho modem khoi dong sau khi enable. Chinh theo module.
SIM_POWER_HOLD_SECONDS = 60.0  # call_sms: giu nguon them sau khi Wi-Fi tro lai.
# Tat nguon toi thieu truoc khi bat lai: C4 1000uF + dien tro xa 2.2k (tau ~2.2s)
# can ~11s de ve 0V. Neu VCC_SIM con dien du, bo SIM KHONG tu khoi dong.
# Ap dung ca luc chuong trinh vua chay (lan chay truoc co the vua tat modem).
SIM_POWER_OFF_MIN_SECONDS = 15.0
# Che do internet: sau SIM_POWER_ON_DELAY, gui AT toi da SIM_AT_TIMEOUT giay.
# Khong co OK -> tat nguon, cho SIM_POWER_OFF_MIN_SECONDS, bat lai.
# Sau SIM_POWER_RETRY_LIMIT lan loi lien tiep: cho SIM_POWER_RETRY_BACKOFF roi thu tiep.
SIM_AT_TIMEOUT = 20.0
SIM_POWER_RETRY_LIMIT = 3
SIM_POWER_RETRY_BACKOFF = 120.0
# PPP da start nhung chua co duong toi broker qua ppp-sim trong khoang nay
# -> coi modem bi treo: dung PPP, tat/bat lai nguon modem.
SIM_PPP_STALL_SECONDS = 120.0
# Khi modem TAT nguon, chuyen GPIO14 (TX) / GPIO15 (RX) sang input pull-down
# de Pi khong cap nguoc dien vao VCC_SIM qua UART (do duoc ~0.6V). Tra ve UART
# (TXD0/RXD0) truoc khi gui AT/PPP. Can user thuoc nhom gpio (khong can sudo).
SIM_UART_ISOLATE = True
SIM_PORT = "/dev/serial0"
SIM_BAUD = int(os.environ.get("SIM_BAUD", "115200"))  # Vi du; xac nhan theo modem.
SIM_PHONE = os.environ.get("SIM_PHONE", "") #dùng thêm 2 lệnh: export SIM_PHONE="+84912345678"  export SIM_BAUD="115200"
#SIM_PHONE = ""  # Thay bằng số nhận cảnh báo của bạn (dùng trong chế độ gọi/SMS). Ví dụ: "+84912345678" (có dấu +, không có khoảng trắng).
#SIM_ALERT_ENABLED = True
# f trong che do mo phong VAN tao goi/SMS THAT neu Wi-Fi mat va so da cau hinh.
# Dat SIM_ALERT_ENABLED=False khi chi muon thu relay/MQTT, khong goi/SMS.
SIM_CALL_SECONDS = 25  # Thoi gian toi da tinh tu khi ATD duoc chap nhan.
SIM_COOLDOWN_SECONDS = 120  # Gom cac su kien gan nhau de tranh goi lien tuc.
SIM_EVENT_TTL = 180  # Bo yeu cau chua xu ly qua cu; queue chi nam trong RAM.
SIM_SETUP_TIMEOUT = 75  # Cho modem boot, SIM READY, dang ky mang.
WIFI_INTERFACE = "wlan0"
WIFI_POLL_SECONDS = 1.0
WIFI_STALE_SECONDS = 4.0


# HAI CHẾ ĐỘ SIM LOẠI TRỪ NHAU (cùng dùng UART /dev/serial0), chọn MỘT:
#   "internet": mất Wi-Fi -> PWR_EN_SIM HIGH -> PPP qua SIM -> MQTT đi qua 4G.
#               Cần chạy setup_sim_ppp.py + setup_wifi_probe.py một lần. Không gọi/SMS.
#   "call_sms": mất Wi-Fi + té ngã -> PWR_EN_SIM HIGH -> gửi SMS rồi gọi SIM_PHONE.
#               Cần SIM_PHONE và SIM_ALERT_ENABLED=True.
#SIM_MODE = "call_sms"
SIM_MODE = "internet"
SIM_ALERT_ENABLED = False  # Chỉ có tác dụng trong call_sms.
