[← Quay lại README tổng](../README.md) | [Phân hệ AI](../ai/README.md) | [Mobile App](../mobile_app/README.md)

# Phân hệ Raspberry Pi Runtime thời gian thực và hệ thống IoT

Phân hệ `raspberry_pi/` triển khai hệ thống phát hiện té ngã thời gian thực trên Raspberry Pi 4 (Raspberry Pi OS 64-bit). Kiến trúc tách thành ba tiến trình (process) độc lập để tác vụ mạng hoặc modem chậm không làm nghẽn luồng thu dữ liệu radar và kích hoạt còi tại chỗ. Cấu hình tập trung đặt tại [src/config.py](src/config.py).

## Mục lục

- [Kiến trúc tiến trình và cấu trúc mã nguồn](#kiến-trúc-tiến-trình-và-cấu-trúc-mã-nguồn)
- [Giao thức cảnh báo MQTT và dự phòng SIM](#giao-thức-cảnh-báo-mqtt-và-dự-phòng-sim)
- [Cài đặt và vận hành](#cài-đặt-và-vận-hành)
- [Kiểm thử và nghiệm thu phần cứng](#kiểm-thử-và-nghiệm-thu-phần-cứng)
- [Triển khai dịch vụ systemd](#triển-khai-dịch-vụ-systemd)
- [Tài liệu tham khảo](#tài-liệu-tham-khảo)

## Kiến trúc tiến trình và cấu trúc mã nguồn

```mermaid
flowchart LR
  XM[XM125] --> C0[Core 0: đọc frame và DSP]
  C0 -->|Queue Doppler| C1[Core 1: spectrogram và MobileNetV2]
  C1 -->|Queue xác suất| C2[Core 2: policy và AlertManager]
  C2 -->|Queue GPIO| G[Thread actuator: còi / nút / PWR_EN_SIM]
  G -->|Queue lệnh hủy| C2
  C2 -->|Queue mạng| N[Thread network: MQTT / heartbeat / ACK / Wi-Fi]
  N -->|Yêu cầu nguồn modem| C2
  N --> B[Broker MQTT]
  B <--> A[Ứng dụng điện thoại]
  B --> F[Bridge trên server → FCM → điện thoại]
  N -->|SIM_MODE=internet| P[PPP qua A7680C → MQTT đi 4G]
  N -->|SIM_MODE=call_sms + mất Wi-Fi| S[SIM worker: UART → A7680C → SMS / gọi]
  B -->|Queue lệnh điều khiển| C2
  K[Bàn phím ở main process] -->|control_q| C2
```

### Cấu trúc mã nguồn

```text
raspberry_pi/
├── README.md
├── requirements.txt                Thư viện Python cho Raspberry Pi OS 64-bit
├── src/
│   ├── config.py                   Cấu hình tập trung: GPIO, MQTT, SIM_MODE, radar, model, ngưỡng, ghi bản ghi
│   ├── main.py                     Điểm vào: chế độ thật, mô phỏng, phát lại, bàn phím và ghi recordings/
│   ├── workers.py                  Gán CPU affinity, tạo queue và điều phối backend
│   ├── sensor/                     Core 0: XM125 (xm125.py), nguồn dữ liệu (sources.py), DSP cột Doppler (dsp.py)
│   ├── model/                      Core 1: spectrogram 6.4 s (spectrogram.py), suy luận MobileNetV2 (inference.py), policy (runtime_policy.py)
│   ├── alert/                      Core 2:
│   │   ├── manager.py              AlertManager: sở hữu trạng thái, phân phối actuator/network, quản lý thứ tự dừng
│   │   ├── alarm_rules.py          EventAlarm: kiểm tra threshold, consecutive và cooldown
│   │   ├── gpio.py                 Thread actuator: relay BCM24, nút BCM16, PWR_EN_SIM BCM23, LED tùy chọn
│   │   ├── network.py              Thread network: điều phối MQTT, Wi-Fi và SIM theo SIM_MODE
│   │   ├── wifi_monitor.py         Kiểm tra liên kết wlan0 qua nmcli
│   │   ├── keyboard.py             Xử lý phím f/s/w/r/q đọc từ main process
│   │   ├── mqtt/                   client.py (MQTT, heartbeat, route Wi-Fi/PPP), bridge_ack.py, alert_delivery.py
│   │   └── sim/                    modem.py (AT A7680C), internet.py (PPP 4G), sms_network.py, sms_alert.py
│   └── tools/                      replay.py, plot_recording.py, hardware_check.py, export_windows.py, setup_sim_ppp.py, setup_wifi_probe.py
├── models/                         Checkpoint .pt và file .policy.json đi kèm
├── recordings/                     Nhãn thực tế (labels.json) và các bản ghi radar đã gán nhãn
├── deploy/                         Mẫu systemd unit và file cấu hình môi trường
└── tests/                          Bộ unit test hồi quy (không chạy khi deploy)
```

### Quy ước tiến trình và suy luận

- **Phân bổ CPU và luồng:** Gán Core 0, Core 1, Core 2 là CPU affinity trên Linux (không chiếm độc quyền CPU hệ điều hành). Core 2 tách hai luồng chính là `actuator` (`gpio.py`) và `network` (`network.py`); các tác vụ Paho socket, Wi-Fi monitor, PPP worker và SIM worker chạy trên luồng riêng để lệnh hệ thống hoặc lệnh AT không chặn MQTT.
- **Ranh giới tài nguyên:** Chỉ thread actuator tạo và điều khiển chân GPIO (kể cả `PWR_EN_SIM`; thread network chỉ gửi yêu cầu bật/tắt). Chỉ `AlertManager` thay đổi trạng thái hệ thống và cảnh báo. Khi dừng chương trình, còi tắt ngay lập tức, thread network dừng PPP/SMS trước rồi thread actuator mới hạ `PWR_EN_SIM`.
- **Suy luận thời gian thực:** Radar lấy frame ở tần số `10 Hz`; Core 1 gom cửa sổ `6.4 s` (64 frame) và chạy MobileNetV2 mỗi `0.5 s` (bước trượt 5 frame). Hàm DSP trong [src/sensor/dsp.py](src/sensor/dsp.py) và [src/model/spectrogram.py](src/model/spectrogram.py) phải khớp hoàn toàn với [ai/src/signal_processing.py](../ai/src/signal_processing.py), bao gồm quy ước trục vận tốc hướng tâm của A121 (`v = dR/dt`: nửa trên ảnh là vận tốc dương/ra xa, nửa dưới là vận tốc âm/tiến lại gần; không đảo chiều độc lập nếu không tiền xử lý và huấn luyện lại mô hình).
- **Chính sách cảnh báo hiện tại:** Cấu hình mặc định sử dụng model `models/mobilenet_v2_radar_final.pt` kết hợp [models/mobilenet_v2_radar_final.policy.json](models/mobilenet_v2_radar_final.policy.json) với `FALL_THRESHOLD = 0.6`, `CONFIRM_WINDOWS = 3` (tăng từ 2 lên 3 để giảm báo nhầm khi đi ra khỏi vùng quét), `COOLDOWN_SECONDS = 10.0` (ghi đè mức 3.0 của `.policy.json` để khớp `PRE_ALARM_SECONDS = 10.0` và chống báo đúp), `WATCHDOG_SECONDS = 10.0` và thời gian chờ cục bộ `PRE_ALARM_SECONDS = 10.0`. Chỉ có một model phát hiện duy nhất trong runtime.

Lưu ý: mã nguồn đối chiếu cũ `code_IOT/` đã được chuyển hoàn toàn vào `src/` và đưa vào `.gitignore`, không còn sử dụng khi chạy hệ thống.

## Giao thức cảnh báo MQTT và dự phòng SIM

### Cơ chế cảnh báo và hàng đợi giao tin

- Khi thỏa điều kiện cảnh báo (`EventAlarm`), hệ thống chạy quy trình hai giai đoạn theo `PRE_ALARM_SECONDS` (mặc định `10.0 s` khi chạy thực tế/mô phỏng; `0.0 s` khi phát lại bản ghi, có thể ghi đè qua `--pre-alarm`): còi relay được bật tại chỗ ngay lập tức; nếu người dùng nhấn nút `BCM16` (hoặc phím `s`) trong thời gian chờ thì cảnh báo bị hủy cục bộ và không gửi qua MQTT/FCM/SIM. Hết thời gian chờ mà chưa hủy, sự kiện mới được chuyển sang luồng mạng (`_net_q`). Hoạt động của còi tại chỗ độc lập với trạng thái kết nối broker hoặc modem SIM.
- Bản tin `radar/fall_alert` gửi với QoS 1, không retain. Hệ thống chỉ đánh dấu broker đã nhận khi nhận được `PUBACK`, không coi giá trị trả về của `publish()` là đã giao thành công.
- Paho tự động truyền lại QoS 1 sau khi kết nối lại; không phát thêm bản tin mới khi bản tin cũ đang chờ `PUBACK`. Hàng đợi sự kiện chứa tối đa 32 bản tin với TTL 180 s trong RAM (mất khi khởi động lại).
- Heartbeat phát định kỳ `5.0 s` (`HEARTBEAT_SECONDS`) mang theo boot ID, số thứ tự, uptime, trạng thái radar/model, tuổi kết quả CNN gần nhất, trạng thái hàng đợi và thông tin SIM/route (`wifi` hoặc `sim`). Ứng dụng di động dựa vào heartbeat này để đánh dấu thiết bị mất kết nối sau 15 s.

### Danh sách topic MQTT

Pi sử dụng giao thức MQTT 3.1.1 (keep-alive 15 s) qua TCP cổng `1883` tới broker mặc định `15.134.228.181` (cấu hình qua `MQTT_HOST`).

| Topic | Hướng / Payload / Vai trò | QoS / Retain |
|---|---|---|
| `radar/fall_alert` | Pi gửi `"1"`, sự kiện ngã tương thích bridge | 1 / Không |
| `system/heartbeat` | Pi gửi JSON v1, trạng thái sống và sức khỏe pipeline | 0 / Không |
| `system/availability` | Pi gửi `"online"` / `"offline"` (LWT khi mất kết nối) | online 0, offline 1 / Có |
| `system/power` | Pi gửi trạng thái disarm/arm phần mềm (`"1"` / `"0"`) | 0 / Có |
| `system/radar_status` | Pi gửi `"connected"` / `"disconnected"` | 0 / Có |
| `system/network` | Pi gửi `"wifi"` / `"sim"` sau khi kiểm tra route tới broker | 0 / Có |
| `app/control/power` | App gửi `"1"` / `"0"` (tắt phần mềm chỉ disarm, không cắt nguồn radar) | 1 / Không |
| `app/control/alert` | App/Bridge gửi `"dismiss"` để tắt còi tại chỗ | 1 / Không |
| `app/control/network` | App gửi `"wifi"` / `"sim"` / `"auto"` (chỉ hiệu lực khi `SIM_MODE="internet"`) | 1 / Không |
| `system/alert_state` | Bridge cấp JSON `alert_id`, `revision`, `active` | 1 / Có |
| `device/alert_ack` | Pi gửi JSON xác nhận theo `alert_id` và `revision` khi nhấn nút vật lý | 1 / Không |

**Phạm vi xác nhận:** `PUBACK` chỉ xác nhận broker MQTT đã nhận bản tin, không xác nhận FCM hay điện thoại đã hiển thị thông báo. Khi nhấn nút vật lý (BCM16), Pi tắt còi ngay và gửi `device/alert_ack` theo `alert_id`/`revision` đã nhận từ bridge (nếu chưa có ID thì chờ tối đa 10 s); việc dừng thông báo lặp trên điện thoại phụ thuộc vào tiến trình bridge bên ngoài repository.

### Hai chế độ dự phòng SIM A7680C

Cấu hình `SIM_MODE` trong [src/config.py](src/config.py) chọn một trong hai chế độ loại trừ nhau trên cổng `/dev/serial0`:

- **`"internet"` (mặc định):** Khi mất liên kết `wlan0` hoặc kiểm tra WAN lỗi 3 chu kỳ liên tiếp, Core 2 cấp nguồn modem (`PWR_EN_SIM`), thiết lập kết nối PPP 4G và định tuyến MQTT qua giao diện `ppp-sim`. Tự động chuyển về Wi-Fi khi đường truyền ổn định trở lại sau 30 s. Hỗ trợ lệnh chuyển mạng `wifi` / `sim` / `auto` từ app.
- **`"call_sms"`:** Khi mất Wi-Fi/WAN và có sự kiện té ngã (với `SIM_ALERT_ENABLED = True` và có `SIM_PHONE`), hệ thống bật modem, gửi SMS và gọi điện tới `SIM_PHONE`. Nếu chưa có `PUBACK` sau `10 s` (`MQTT_ACK_TIMEOUT`), hệ thống chỉ ghi log cảnh báo chứ không tự ý gửi SMS. Thời gian gọi tối đa `25 s`, gác máy bằng `AT+CHUP` và xác nhận qua `AT+CLCC`; thời gian hồi giữa hai lần gọi/SMS là `120 s`.

Các thông số bảo vệ phần cứng SIM: sau khi ngắt nguồn modem, giữ mức tắt tối thiểu `15.0 s` (`SIM_POWER_OFF_MIN_SECONDS`) để tụ nguồn xả hết; bật `SIM_UART_ISOLATE = True` để đưa chân GPIO14/15 về trạng thái input pull-down khi modem tắt, tránh rò điện ngược qua UART.

## Cài đặt và vận hành

### Cài đặt môi trường trên Raspberry Pi

Trên Raspberry Pi OS 64-bit, tạo môi trường ảo Python và cài thư viện từ [requirements.txt](requirements.txt):

```bash
cd raspberry_pi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Cấu hình và biến môi trường

Chỉnh sửa trực tiếp tại [src/config.py](src/config.py) hoặc ghi đè bằng biến môi trường / tham số dòng lệnh của `src/main.py`:

| Biến môi trường / Cờ CLI | Mặc định trong `src/config.py` | Ghi chú |
|---|---|---|
| `MQTT_HOST` / `--broker` | `"15.134.228.181"` | IPv4 broker MQTT |
| `DEVICE_ID` / `--device-id` | `"pi-01"` | Phải khớp với cấu hình trên app và bridge |
| `RADAR_PORT` / `--port` | `"/dev/ttyUSB0"` | Cổng UART riêng cho XM125, không trùng `/dev/serial0` của SIM |
| `SIM_PHONE` | `""` | Số điện thoại định dạng quốc tế (ví dụ `+84912345678`) |
| `SIM_BAUD` | `115200` | Tốc độ baud UART modem SIM |
| `PRE_ALARM_SECONDS` / `--pre-alarm` | `10.0` | Thời gian chờ (giây) bật còi tại chỗ trước khi gửi MQTT/FCM/SIM (`0.0` khi phát lại) |

### Các lệnh vận hành chính

Chạy các lệnh dưới đây từ thư mục `raspberry_pi/` (hoặc từ gốc repository với `python -m raspberry_pi.src.main ...`):

```bash
# 1. Chạy thực tế (SIMULATION_MODE=False): radar + model + GPIO + MQTT + SIM
python -m src.main --keyboard               # q+Enter thoát (lưu bản ghi), s = tắt còi/ACK, r = Wi-Fi thật
python -m src.main --keyboard --mock        # dùng radar giả của exptool (không cần XM125)
python -m src.main --console --mock         # chạy thử không mở GPIO/MQTT/SIM
python -m src.main --record ten_ban_ghi     # đặt tên thư mục ghi bản ghi (hoặc --no-record để tắt)

# 2. Chế độ mô phỏng (khi đặt SIMULATION_MODE=True trong config.py): chỉ chạy Core 2; relay/MQTT/SIM thật
python -m src.main --keyboard               # phím f = giả lập ngã, w = giả mất Wi-Fi, s/r/q
python -m src.main --keyboard --console     # mô phỏng chỉ in màn hình

# 3. Phát lại bản ghi cũ (không mở GPIO/MQTT trừ khi truyền --gpio / --mqtt)
python -m src.main ten_ban_ghi --multiprocess

# 4. Cài đặt một lần cho chế độ SIM_MODE="internet"
sudo python3 src/tools/setup_sim_ppp.py --apn APN_NHA_MANG --user pi
sudo python3 src/tools/setup_wifi_probe.py --user pi --interface wlan0

# 5. Công cụ kiểm chứng DSP và trực quan hóa bản ghi
python -m src.tools.replay --all
python -m src.tools.plot_recording ten_ban_ghi
```

### Xử lý mất radar, ghi bản ghi và sơ đồ chân GPIO

- **Mất kết nối radar:** Nếu radar chưa cắm lúc khởi động hoặc mất kết nối UART khi đang chạy, Core 0 đóng cổng và thử kết nối lại mỗi `5.0 s` (`RADAR_RETRY_SECONDS`) liên tục mà không thoát chương trình. Sau `10.0 s` không có kết quả model, Core 2 gửi `system/radar_status=disconnected`. Khi kết nối lại thành công, cửa sổ 6.4 s được tích lũy lại từ đầu.
- **Ghi bản ghi (`recordings/`):** Mặc định mỗi phiên chạy radar lưu dữ liệu trong RAM (~5.5 MB/giờ) và ghi xuống `recordings/<tên>/` khi thoát bằng `q`, `Ctrl+C` hoặc `SIGTERM`, gồm: `.npy` (frame I/Q thô `(N, 64, 3)` complex64), `.csv` (`window,end_sec,prob,fired,ms_img,ms_model`), `.json` (tóm tắt phiên, có mục `perf`: trung bình / p95 / lớn nhất của từng độ trễ, số frame mất, số cột bỏ) và `.png` (biểu đồ). Không ghi đè thư mục đã tồn tại.
- **Hiệu năng giữa các core (`src/perf.py`):** khi có ghi bản ghi, main ghi dần (flush từng dòng, mất điện vẫn giữ tới dòng cuối) hai file:
  - `<tên>_perf.csv`, 1 dòng/cửa sổ: `core0_ms_col` (tạo cột Doppler), `q01_ms` (chờ trong hàng đợi core 0 → 1), `q_depth`, `core1_ms_img`, `core1_ms_model`, `q12_ms` (core 1 → 2), `core2_ms_rule` (luật báo động), `q2m_ms` (core 2 → main), `e2e_ms` (frame cuối của cửa sổ từ radar → quyết định báo), `dropped`/`missed` cộng dồn, tải `cpu0..3_pct`, `temp_c`, `freq_mhz`, kèm giờ thực.
  - `<tên>_events.csv`: mốc `fall_detected`, `alarm`/`pre_alarm_start`, `gpio:fall` (còi bật), `escalate_network`, `network:fall` (gửi MQTT/SIM), `silence`/`pre_alarm_cancelled`, `gap`, `watchdog`.
  - Mốc mạng (`src/alert/perf_hook.py`): `mqtt_publish_fall` (gọi publish `radar/fall_alert`, kèm `event_id`, `mid`), `mqtt_puback_fall` (broker xác nhận QoS1), `bridge_state` (server/bridge tạo hoặc đổi cảnh báo, kèm `alert_id`: mốc gần nhất với lúc app nhận FCM), `app_dismiss_received`, `mqtt_publish_hw_ack`, `bridge_ack_confirmed`, `sim_fallback`, `sim_sms_sent`/`sim_sms_failed`, `sim_call_done`.
  - Cột `time` (giờ địa phương có múi giờ, vd. `+07:00`) và `epoch_ms` lấy bằng `time.time()` ngay tại nơi xảy ra, để so trực tiếp với log app/server; `.json` ghi `perf.clock` (NTP đã đồng bộ chưa, múi giờ). Độ trễ giữa các core tính bằng `time.monotonic()`. Nhãn thực tế của các bản ghi để phục vụ huấn luyện lại được lưu trong `recordings/labels.json` và xuất bằng `python -m src.tools.export_windows`.
- **Sơ đồ chân GPIO (đánh số BCM):** `RELAY_PIN = 24` (chân vật lý 18), `BUTTON_PIN = 16` (chân vật lý 36, pull-up nội, debounce 50 ms), `PWR_EN_SIM = 23` (chân vật lý 16, kích mức cao cho mạch nguồn ngoài). UART SIM dùng `GPIO14/TXD` và `GPIO15/RXD` (`/dev/serial0`), tách biệt hoàn toàn với UART radar (`/dev/ttyUSB0`). Cần tắt serial login console trên UART modem và kiểm tra tương thích mức logic 3.3 V / 1.8 V trước khi đấu nối phần cứng A7680C.

## Kiểm thử và nghiệm thu phần cứng

### Kiểm thử phần mềm trên máy phát triển

Chạy từ thư mục gốc repository:

```bash
python -m unittest discover -s raspberry_pi/tests -v
```

Bộ unit test sử dụng GPIO giả, mô phỏng UART phân mảnh, lỗi modem, kiểm tra hàng đợi/TTL/ACK và kiểm thử MQTT TCP loopback với Paho thật (bao gồm kịch bản socket còn nối nhưng broker không trả `PUBACK`). Tham khảo phần kiểm thử phía app tại [mobile_app/README.md](../mobile_app/README.md).

### Kiểm tra phần cứng trên Raspberry Pi

Dừng dịch vụ systemd (nếu đang chạy) trước khi thực hiện kiểm tra từng phần cứng để tránh xung đột cổng UART và GPIO:

```bash
# Kiểm tra model, policy và thư viện (không gửi SMS/gọi)
python -m src.tools.hardware_check

# Kiểm tra broker MQTT trên topic chẩn đoán riêng và nút bấm BCM16 trong 15 s
python -m src.tools.hardware_check --mqtt --broker YOUR_BROKER --gpio --seconds 15

# Kiểm tra module A7680C và đọc radar XM125 thật
python -m src.tools.hardware_check --modem --sim-port /dev/serial0 --radar --radar-port /dev/ttyUSB0

# Gửi SMS / gọi thử nghiệm thật tới SIM_PHONE
python -m src.tools.hardware_check --sms --sim-port /dev/serial0
python -m src.tools.hardware_check --call --sim-port /dev/serial0
```

Báo cáo được xuất ra `raspberry_pi/outputs/hardware_check.json` (tệp này bị `.gitignore`). Công cụ trả về mã thoát `1` nếu có bước kiểm tra lỗi và mã `2` nếu còn bước cần người vận hành xác nhận thủ công.

### Danh mục nghiệm thu trước khi vận hành thực tế

1. Xác nhận còi/relay, nút bấm tắt còi và cơ chế tự ngắt còi khi tiến trình dừng hoặc thoát bất thường.
2. Theo dõi heartbeat trên app, rút cáp radar kiểm tra watchdog `radar_status`, ngắt kết nối Pi kiểm tra trạng thái `offline` (LWT) và phục hồi kết nối.
3. Kiểm tra kịch bản mất Wi-Fi/WAN, chuyển đổi sang PPP 4G hoặc gửi SMS/gọi (tùy `SIM_MODE`), cooldown 120 s và xác nhận điện thoại nhận được cuộc gọi/tin nhắn.
4. Xác nhận luồng thông báo đẩy FCM qua bridge và đồng bộ trạng thái `device/alert_ack` khi nhấn nút vật lý.
5. Chạy thử nghiệm liên tục dài giờ trong môi trường thực tế để ghi nhận nhiệt độ CPU, RAM, độ trễ suy luận và tỷ lệ báo nhầm theo giờ.

**Trạng thái hiện tại:** Bộ unit test (`tests/`) và replay kiểm chứng trên model `mobilenet_v2_radar_final.pt` (`0.6 / K=3 / 3.0 s`) đã chạy đạt trên máy phát triển. Việc chạy thực nghiệm dài ngày trên phần cứng Raspberry Pi kết hợp radar XM125 và module SIM A7680C thật vẫn đang chờ hoàn tất nghiệm thu.

## Triển khai dịch vụ systemd

Các tệp mẫu nằm tại [deploy/radar-fall.service](deploy/radar-fall.service) và [deploy/radar-fall.env.example](deploy/radar-fall.env.example). Mẫu mặc định giả định mã nguồn đặt tại `/opt/radar-fall`, chạy dưới user `radar` (thuộc nhóm `gpio` và `dialout`) và sử dụng venv `/opt/radar-fall/raspberry_pi/.venv`.

Nếu sử dụng `SIM_MODE="internet"`, cần cấp quyền sudo cho các lệnh PPP/probe bằng cách chạy lại hai script cài đặt với `--user radar` trước khi bật service.

```bash
sudo cp deploy/radar-fall.env.example /etc/radar-fall.env
# Chỉnh sửa BROKER, DEVICE_ID, SIM_PHONE và đường dẫn nếu cần trong /etc/radar-fall.env
sudo cp deploy/radar-fall.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now radar-fall
journalctl -u radar-fall -f
```

## Tài liệu tham khảo

- [Paho MQTT Python Client](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html)
- [Đặc tả MQTT 3.1.1](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html)
- [SIMCom A7680C Product Reference](https://cn.simcom.com/product/A7680C.html)
