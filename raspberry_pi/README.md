# Runtime Raspberry Pi và hệ thống IoT

Runtime tách ba process để mạng hoặc modem chậm không giữ luồng đọc radar và
điều khiển còi. Chạy các lệnh dưới đây từ `raspberry_pi/`, sau khi cài
`requirements.txt` trong Python venv trên Raspberry Pi OS 64-bit.

## Tổ chức source và luồng dữ liệu

```text
src/
  main.py                 CLI, khởi tạo và dừng process
  workers.py              Gán CPU, queue, tạo backend
  sensor/                 Core 0: XM125, nguồn frame, Doppler FFT
  model/                  Core 1: spectrogram, CNN, đọc checkpoint/policy
  alert/
    manager.py            Core 2: sở hữu trạng thái và phân phối công việc
    alarm_rules.py        Threshold, consecutive, cooldown dùng chung với AI
    gpio.py               Thread actuator: relay, LED, nút hủy
    mqtt.py               Thread network: MQTT, heartbeat, lệnh app
    bridge_ack.py         Đồng bộ cảnh báo và ACK với bridge server
    alert_delivery.py     Theo dõi QoS 1, PUBACK, timeout và TTL
    sim.py                Worker A7680C sở hữu UART; theo dõi Wi-Fi phụ trợ
  tools/                  Replay, vẽ recording, demo và kiểm tra phần cứng
tests/                    Kiểm thử hồi quy; không chạy khi deploy
deploy/                   Mẫu systemd và biến môi trường
models/                   Model final và policy JSON đi kèm
```

```mermaid
flowchart LR
  XM[XM125] --> C0[Core 0: đọc frame và DSP]
  C0 -->|Queue Doppler| C1[Core 1: spectrogram và CNN]
  C1 -->|Queue xác suất| C2[Core 2: policy và AlertManager]
  C2 -->|Queue GPIO| G[Thread actuator: còi / LED / nút]
  G -->|Queue lệnh hủy| C2
  C2 -->|Queue mạng| N[Thread network: MQTT / heartbeat / ACK]
  N --> B[Broker MQTT]
  B <--> A[Ứng dụng điện thoại]
  B --> F[Bridge trên server → FCM → điện thoại]
  N -->|Chưa có PUBACK| S[SIM worker: UART → A7680C → SMS / gọi]
  B -->|Queue lệnh điều khiển| C2
```

Gán Core 0/1/2 là CPU affinity trên Linux, không chiếm độc quyền CPU của hệ điều
hành. Hai thread chính ở Core 2 là actuator và network. Paho có thread socket;
SIM có worker riêng để chờ AT mà không chặn MQTT. Chỉ actuator tạo/đóng GPIO;
chỉ SIM worker mở UART modem. Callback MQTT/nút đưa lệnh vào queue;
`AlertManager` là nơi duy nhất thay đổi trạng thái hệ thống/cảnh báo.

`alarm_rules.py` chuyển xác suất CNN thành sự kiện ngã; `alert_delivery.py` theo dõi
việc giao sự kiện đó. `bridge_ack.py` giữ ID/revision từ server và vòng đời ACK
nút vật lý; callback MQTT chỉ đưa trạng thái đã kiểm tra vào queue của nó.

Radar lấy frame 10 Hz; CNN dùng window 6.4 s, dự đoán mỗi 0.5 s sau khi đủ dữ liệu.
Core 2 áp dụng policy gắn với checkpoint. Model final hiện dùng threshold 0.2,
consecutive 3 và cooldown 5 s; giữ `.pt` và `.policy.json` cùng nhau. Không có
model/detector thứ hai trong code IoT. Watchdog báo mất tín hiệu khi không có
kết quả CNN 10 s; lượt khởi động đầu có thêm thời gian gom window.

## Cảnh báo, heartbeat và dự phòng

- Cảnh báo hợp lệ được đưa đồng thời sang GPIO và mạng. Còi hoạt động độc lập
  với tình trạng broker/modem.
- `radar/fall_alert` dùng QoS 1, không retain. Mã chỉ đánh dấu broker đã nhận
  khi có PUBACK, không coi `publish()` trả thành công là đã giao xong.
- Nếu chưa có PUBACK sau 10 s tính từ lúc phát hiện, gửi yêu cầu SMS rồi gọi qua
  A7680C khi đã bật `--sim`. Nếu biết Wi-Fi đã rớt và MQTT cũng mất kết nối,
  có thể yêu cầu dự phòng sớm. Wi-Fi còn kết nối nhưng broker/Internet lỗi vẫn
  được xử lý bằng timeout. Không có `nmcli` thì timeout vẫn hoạt động.
- Paho tự truyền lại QoS 1 sau reconnect; không tạo thêm bản publish khi bản cũ
  còn chờ PUBACK. Queue sự kiện tối đa 32, TTL 180 s. Khi hủy/hết TTL, client
  được tạo lại nếu cần để bỏ bản MQTT còn nằm trong queue cũ.
- SIM gom yêu cầu gần nhau, chỉ một job chờ/đang chạy, cooldown 120 s. Không tự
  gửi lại SMS sau timeout mơ hồ để tránh gửi trùng. Cuộc gọi có giới hạn 25 s
  sau khi modem nhận lệnh gọi; dùng `AT+CHUP` và kiểm tra `AT+CLCC` để gác máy.
- Heartbeat 5 s chứa boot ID, số thứ tự, uptime, trạng thái radar/model,
  tuổi kết quả CNN gần nhất, queue giao tin và SIM worker. App bỏ heartbeat
  retained/trùng/sai thiết bị, báo Pi không phản hồi sau 15 s dù vẫn nối broker.
  Cấu hình heartbeat nên giữ 5 s khi dùng app hiện tại.

Các timer là mặc định, không phải cam kết thời gian giao đến điện thoại.
`--heartbeat-sec` và `--mqtt-ack-timeout` chỉnh được phía Pi. Queue và trạng thái
đang chờ nằm trong RAM, mất khi khởi động lại.

| Topic | Payload / vai trò | QoS / retain |
|---|---|---|
| `radar/fall_alert` | `"1"`, sự kiện ngã tương thích bridge | 1 / không |
| `system/heartbeat` | JSON version 1, trạng thái sống và sức khỏe pipeline | 0 / không |
| `system/availability` | `online` / `offline`; LWT khi mất kết nối | online 0, offline/LWT 1 / có |
| `system/power`, `system/radar_status`, `system/network` | Trạng thái khi đổi hoặc reconnect | 0 / có |
| `app/control/power`, `app/control/alert` | `1` / `0`, `dismiss` từ app | app gửi 1 / không |
| `system/alert_state` | JSON do bridge cấp `alert_id`, `revision`, `active` | Pi/app đăng ký 1; bridge giữ trạng thái |
| `device/alert_ack` | JSON version/device/alert ID/revision từ nút vật lý | 1 / không |

MQTT hiện dùng 3.1.1, keep-alive 15 s. Pi dùng TCP 1883, app dùng WebSocket 9001.
`system/network=wifi` là nhãn tương thích cũ, không xác nhận Internet đã chuyển
sang SIM. A7680C ở đây gửi SMS/gọi qua UART; chưa cấu hình PPP/Internet di động.
App đã bỏ nút chuyển sang "SIM 4G" vốn không thực sự chuyển đường mạng.

**PUBACK chỉ xác nhận broker nhận bản tin.** Nó không xác nhận FCM/app/điện thoại
đã nhận hoặc người nhà đã đọc. Bridge là chương trình ngoài repository, nhận
MQTT và gửi push FCM. Payload `"1"` được giữ để tương thích bridge hiện có.
App gom bản lặp khi một cảnh báo đang active; chống trùng xuyên dismiss, reboot
và qua FCM cần bridge cùng hỗ trợ event ID ổn định. Event ID nội bộ Pi hiện dùng
cho log/SIM, chưa được truyền trong payload MQTT cũ.

Nút vật lý tắt còi rồi gửi ACK theo ID/revision của bridge; Pi chờ revision mới
xác nhận thay vì chỉ nhìn PUBACK. Nếu chưa có ID, chờ tối đa 10 s. Không có phản
hồi bridge thì không khẳng định đã dừng FCM. App `dismiss` tắt cảnh báo cục bộ
và gửi lệnh tắt còi; dừng vòng FCM phía server vẫn phụ thuộc bridge.
Tắt nguồn trên app chỉ disarm phần mềm, không cắt nguồn radar. Tắt còi vẫn giữ
detector hoạt động. Job SMS/gọi đã nhận không bị hủy bằng nút tắt còi.

## Chạy và cấu hình

```bash
# Replay model/policy final, không mở GPIO, MQTT hoặc modem.
python -m src.main thu2 --multiprocess

# Pi thật: UART radar riêng, GPIO và MQTT.
export MQTT_HOST=YOUR_BROKER
python -m src.main --radar --port /dev/ttyUSB0 --multiprocess --gpio --leds --mqtt

# Bật dự phòng A7680C sau khi kiểm tra UART và số điện thoại.
export SIM_PHONE=+84xxxxxxxxx
python -m src.main --radar --port /dev/ttyUSB0 --multiprocess --gpio --leds --mqtt --sim --sim-port /dev/serial0

# Demo: f=ngã, s=tắt còi/ACK, q=thoát; mặc định chỉ console.
python -m src.tools.iot_demo --keyboard

# Công cụ dữ liệu không cần khi service chạy.
python -m src.tools.replay --all
python -m src.tools.plot_recording thu2
```

Hỗ trợ `python src/main.py ...`; từ repository root dùng
`python -m raspberry_pi.src.main ...`. Không chạy trực tiếp `workers.py`.
`--gpio`, `--mqtt`, `--sim` trong pipeline thật cần `--multiprocess`.
`--broker`, `--mqtt-port`, `--device-id` cấu hình kết nối; biến môi trường là
`MQTT_HOST`, `DEVICE_ID` (mặc định `pi-01`), `SIM_PHONE`, `SIM_BAUD` (115200).
App hiện theo dõi `pi-01`; nếu đổi device ID phải đổi cấu hình tracker ở app.

GPIO: relay BCM23, nút hủy BCM16, LED tùy chọn BCM24/25. Nút được debounce và nhận
sự kiện sau khi nhả. `--active-low` dành cho relay kích mức thấp. Demo `--gpio`
còn dùng nút BCM27 mô phỏng ngã. Radar và SIM không được dùng cùng UART.

A7680C cần nguồn và anten đúng bo mạch. Bật UART Pi, tắt serial login console
trên UART modem, nối TX/RX chéo và chung GND; đối chiếu mức logic của chính bo
A7680C đang có trước khi nối GPIO Pi. Không chạy minicom/PPP đồng thời với worker.
Đăng ký LTE không tự chứng minh SIM/gói cước/nhà mạng hỗ trợ cuộc gọi.

## Kiểm tra và nghiệm thu phần cứng

Trên máy phát triển, từ repository root:

```bash
python -m unittest discover -s raspberry_pi/tests -v
cd mobile_app/FallDetectApp
npm run test:iot
```

Python suite có GPIO giả, UART phân mảnh, modem lỗi, queue/TTL/ACK và MQTT TCP
loopback bằng Paho thật, gồm cả socket còn nối nhưng broker không trả PUBACK.
Test app dùng Node >=22.11, không cần cài dependencies React Native.
Các test này không thay thế nghiệm thu thiết bị.

Trên Pi, chạy từng probe trước khi bật service:

```bash
# Model/policy/dependencies, không gửi SMS/gọi.
python -m src.tools.hardware_check

# Topic broker riêng; GPIO yêu cầu nhấn-nhả BCM16 trong 15 s.
python -m src.tools.hardware_check --mqtt --broker YOUR_BROKER --gpio --seconds 15

# Xác định A7680C/firmware, đăng ký mạng và đọc radar thật.
python -m src.tools.hardware_check --modem --sim-port /dev/serial0 --radar --radar-port /dev/ttyUSB0

# Hai lệnh này gửi SMS / gọi thật đến SIM_PHONE; người nhận phải xác nhận.
python -m src.tools.hardware_check --sms --sim-port /dev/serial0
python -m src.tools.hardware_check --call --sim-port /dev/serial0
```

Report ở `outputs/hardware_check.json` được gitignore. Trên PC, GPIO/radar/modem
luôn là `NOT_RUN`; MQTT dùng topic `diagnostics/<nonce>`, không phát sự kiện ngã.
GPIO cần người xác nhận còi/LED thật. `+CMGS` và lệnh gọi được chấp nhận không đủ
để đánh dấu điện thoại nhận thành công. Công cụ giữ nghiệm thu `INCOMPLETE`
vì còn bước thủ công; exit 1 nếu probe lỗi, exit 2 nếu còn chờ.

Trước khi nghiệm thu phải thực hiện trên Pi:

1. Xác nhận còi/LED, nút hủy và tắt còi khi thoát/chết process; thử đúng relay.
2. Theo dõi heartbeat; ngắt radar thử watchdog, ngắt Pi để xem app báo mất Pi
   dù app vẫn nối broker, nối lại kiểm tra phục hồi.
3. Dùng demo có chủ đích `--mqtt --sim` thử ngã khi mất Internet/broker,
   PUBACK chậm, reconnect, cooldown SIM; xác nhận SMS và cuộc gọi trên điện thoại.
4. Thử app/bridge/FCM, bản QoS 1 lặp và ACK nút vật lý; không đánh dấu hoàn tất
   chỉ vì diagnostic broker hoặc PUBACK thành công.
5. Chạy phiên dài có nhãn, theo dõi CPU/RAM/nhiệt độ, độ trễ, cảnh báo sai theo
   giờ; kiểm tra tự khởi động cùng OS và dừng service.

**Trạng thái ngày 17/11/2026:** kiểm tra phần mềm và replay trên Windows đã chạy;
broker thực tế đã trả PUBACK và round trip trên TCP 1883 và WebSocket 9001 bằng
topic chẩn đoán riêng. Chưa xác nhận routing giữa hai listener hoặc FCM thực tế.
Người dùng chưa có Pi để kết nối: GPIO/XM125/A7680C thật và chạy dài chưa được
kiểm thử. App chưa build Android/iOS trong môi trường hiện tại.

## Tự chạy khi khởi động

`deploy/radar-fall.service` và `deploy/radar-fall.env.example` là mẫu, chưa cài
trên Pi. Mẫu giả định source ở `/opt/radar-fall`, user `radar` đã tồn tại, venv ở
`/opt/radar-fall/raspberry_pi/.venv` và có quyền nhóm `gpio`, `dialout`.
Điều chỉnh đường dẫn/user, chép biến môi trường vào `/etc/radar-fall.env`, đặt
broker và số nhận tại Pi. Không đưa số thật/credentials vào Git.

Sau khi kiểm tra thủ công mới cài unit vào `/etc/systemd/system/`, chạy
`sudo systemctl daemon-reload`, `sudo systemctl enable --now radar-fall`, xem
`journalctl -u radar-fall -f`. Mẫu khởi động GPIO/MQTT; thêm `--sim` ở `ExecStart`
sau khi kiểm tra modem. Service không chờ Internet mới cho chạy cảnh báo cục bộ;
MQTT tự reconnect. Dừng service trước khi probe để tránh cùng giữ UART/GPIO.

Tài liệu giao thức: [Paho Python](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html),
[MQTT 3.1.1](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html),
[A7680C của SIMCom](https://cn.simcom.com/product/A7680C.html).
Yêu cầu từ Word cũ đã chuyển vào đây; không cần giữ Word/legacy để triển khai.
MQTT 5.0, namespace nhiều thiết bị và PPP không nằm trong runtime hiện tại.
