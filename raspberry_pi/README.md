# Runtime Raspberry Pi và hệ thống IoT

Runtime tách ba process để mạng hoặc modem chậm không giữ luồng đọc radar và
điều khiển còi. Chạy các lệnh dưới đây từ `raspberry_pi/`, sau khi cài
`requirements.txt` trong Python venv trên Raspberry Pi OS 64-bit.

Từ 2026-11-29, các chức năng của `code_IOT/` (relay BCM24, PWR_EN_SIM BCM23, PPP
Internet qua SIM, gọi/SMS, kiểm tra WAN Wi-Fi, đổi mạng từ app, bàn phím, ghi bản ghi)
đã chuyển vào `src/` theo đúng core. `code_IOT/` không dùng nữa, chỉ giữ trên máy để đối chiếu
(đã đưa vào `.gitignore`, không có trên GitHub).
Cấu hình tập trung ở `src/config.py`.

## Tổ chức source và luồng dữ liệu

```text
src/
  config.py               Cấu hình tập trung: chân GPIO, broker, SIM_MODE, radar, model, ngưỡng, ghi bản ghi
  main.py                 Điểm vào: chế độ thật/mô phỏng/phát lại, bàn phím, ghi recordings/
  workers.py              Gán CPU, queue, tạo backend
  sensor/                 Core 0: XM125, nguồn frame, Doppler FFT, Recorder
  model/                  Core 1: spectrogram, CNN, đọc checkpoint/policy
  alert/                  Core 2
    manager.py              Dispatcher: sở hữu trạng thái, phân phối cho 2 thread, thứ tự dừng
    alarm_rules.py          Threshold, consecutive, cooldown dùng chung với AI
    gpio.py                 Thread actuator: relay BCM24, nút BCM16, PWR_EN_SIM BCM23, LED tùy chọn
    network.py              Thread network: điều phối MQTT + Wi-Fi + SIM theo SIM_MODE
    wifi_monitor.py         Trạng thái liên kết wlan0 qua nmcli
    keyboard.py             Phím f/s/w/r/q (đọc ở main process, gửi sang core 2)
    mqtt/                   Giao thức MQTT & ACK
      client.py               MQTT, heartbeat, PUBACK, lệnh app, đổi route (bind IP Wi-Fi/PPP)
      bridge_ack.py           Đồng bộ cảnh báo và ACK với bridge server
      alert_delivery.py       Theo dõi QoS 1, PUBACK, timeout và TTL
    sim/                    Dự phòng SIM 4G / SMS / gọi (A7680C)
      modem.py                Lệnh AT A7680C
      internet.py             SIM_MODE=internet: PPP, nguồn modem, cách ly UART, kiểm tra WAN
      sms_network.py          SIM_MODE=call_sms: khi nào gửi SMS/gọi, khi nào cần nguồn modem
      sms_alert.py            Worker SMS/gọi
  tools/                  Replay, vẽ recording, kiểm tra phần cứng, setup_sim_ppp, setup_wifi_probe
tests/                    Kiểm thử hồi quy; không chạy khi deploy
deploy/                   Mẫu systemd và biến môi trường
models/                   Model final và policy JSON đi kèm
```

```mermaid
flowchart LR
  XM[XM125] --> C0[Core 0: đọc frame và DSP]
  C0 -->|Queue Doppler| C1[Core 1: spectrogram và CNN]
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

Gán Core 0/1/2 là CPU affinity trên Linux, không chiếm độc quyền CPU của hệ điều
hành. Hai thread chính ở Core 2 là actuator và network. Paho có thread socket;
Wi-Fi monitor, PPP worker và SIM worker có thread riêng để lệnh hệ thống/AT không
chặn MQTT. Chỉ actuator tạo/đóng GPIO (kể cả PWR_EN_SIM: thread network chỉ yêu cầu);
chỉ SIM worker hoặc PPP dùng UART modem. Callback MQTT/nút/bàn phím đưa lệnh vào queue;
`AlertManager` là nơi duy nhất thay đổi trạng thái hệ thống/cảnh báo. Khi dừng, còi tắt
ngay, thread network dừng PPP/SMS trước rồi actuator mới hạ PWR_EN_SIM.

`alarm_rules.py` chuyển xác suất CNN thành sự kiện ngã; `mqtt/alert_delivery.py` theo dõi
việc giao sự kiện đó. `mqtt/bridge_ack.py` giữ ID/revision từ server và vòng đời ACK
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
- Dự phòng qua SIM theo `SIM_MODE` trong `src/config.py` (hành vi của code_IOT):
  `internet` chuyển MQTT sang PPP 4G khi mất liên kết wlan0 hoặc WAN lỗi 3 vòng, về
  Wi-Fi sau 30 s ổn định; `call_sms` gửi SMS rồi gọi `SIM_PHONE` khi té ngã lúc mất
  Wi-Fi/WAN. Chưa có PUBACK sau 10 s chỉ ghi log cảnh báo, không tự gửi SMS.
- Paho tự truyền lại QoS 1 sau reconnect; không tạo thêm bản publish khi bản cũ
  còn chờ PUBACK. Queue sự kiện tối đa 32, TTL 180 s. Khi hủy/hết TTL, client
  được tạo lại nếu cần để bỏ bản MQTT còn nằm trong queue cũ.
- SIM gom yêu cầu gần nhau, chỉ một job chờ/đang chạy, cooldown 120 s. Không tự
  gửi lại SMS sau timeout mơ hồ để tránh gửi trùng. Cuộc gọi có giới hạn 25 s
  sau khi modem nhận lệnh gọi rồi gác máy bằng `AT+CHUP` (kiểm tra lại qua `AT+CLCC`).
- Heartbeat 5 s chứa boot ID, số thứ tự, uptime, trạng thái radar/model,
  tuổi kết quả CNN gần nhất, queue giao tin và mục `sim` (chế độ, nguồn modem,
  route wifi/sim). App bỏ heartbeat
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
`system/network` (retained) là `wifi` hoặc `sim`: đường MQTT đang dùng đã được kiểm tra
route tới broker. `app/control/network` (`wifi`/`sim`/`auto`, retain=False) chỉ có tác dụng
khi `SIM_MODE=internet`; lệnh retained cũ bị bỏ qua.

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

Cấu hình ở `src/config.py` (chân GPIO, broker, `DEVICE_ID`, `SIM_MODE`, radar, model,
ngưỡng `FALL_THRESHOLD`/`CONFIRM_WINDOWS`/`COOLDOWN_SECONDS`, `RECORD_ENABLED`).
Cờ dòng lệnh ghi đè khi cần. Biến môi trường: `MQTT_HOST`, `DEVICE_ID` (mặc định
`pi-01`), `RADAR_PORT`, `SIM_PHONE`, `SIM_BAUD`.

```bash
# Chạy thật (SIMULATION_MODE=False): radar + model + relay/nút/PWR_EN_SIM + MQTT + SIM_MODE.
python -m src.main --keyboard            # q+Enter thoát (lưu bản ghi), s = tắt còi/ACK, r = Wi-Fi thật
python -m src.main --keyboard --mock     # radar giả của exptool
python -m src.main --console --mock      # không mở GPIO/MQTT/SIM, chỉ in ra màn hình
python -m src.main --record thu6         # tên bản ghi (mặc định = giờ bắt đầu); --no-record để tắt

# Mô phỏng (SIMULATION_MODE=True): chỉ core 2; f=ngã, s, w=giả mất Wi-Fi, r, q. Relay/MQTT/SIM THẬT.
python -m src.main --keyboard
python -m src.main --keyboard --console    # chỉ in ra màn hình, không mở GPIO/MQTT/SIM

# Phát lại, không mở GPIO/MQTT/modem (thêm --gpio/--mqtt --multiprocess nếu muốn).
python -m src.main thu2 --multiprocess

# Cài một lần cho SIM_MODE=internet (PPP + helper kiểm tra WAN).
sudo python3 src/tools/setup_sim_ppp.py --apn APN_THAT --user pi
sudo python3 src/tools/setup_wifi_probe.py --user pi --interface wlan0

# Công cụ dữ liệu không cần khi service chạy.
python -m src.tools.replay --all
python -m src.tools.plot_recording thu2
```

Hỗ trợ `python src/main.py ...`; từ repository root dùng
`python -m raspberry_pi.src.main ...`. Không chạy trực tiếp `workers.py`.
Chạy radar luôn dùng 3 process. Bàn phím đọc ở main process và gửi lệnh sang core 2;
khi chạy radar, phím f/w bị khóa. App hiện theo dõi `pi-01`; nếu đổi device ID phải
đổi cấu hình tracker ở app.

**Mất radar:** radar chưa cắm lúc khởi động hoặc bị rút/lỗi UART khi đang chạy thì core 0
đóng cổng và thử mở lại mỗi `RADAR_RETRY_SECONDS` (5 s), **không bao giờ bỏ cuộc**. Trong lúc
đó còi/nút/MQTT/SIM vẫn chạy; sau `WATCHDOG_SECONDS` (10 s) không có kết quả model, core 2 báo
`system/radar_status=disconnected`. Có radar lại thì cửa sổ 6.4 s được gom lại từ đầu.

**Bản ghi:** khi chạy radar, mọi frame được ghi lại; khi thoát (q, Ctrl+C, SIGTERM) lưu
`recordings/<tên>/<tên>.npy` (frame I/Q `(N, 64, 3)` complex64), `.csv`
(`window,end_sec,prob,fired,ms_img,ms_model`), `.json` (tóm tắt, các lần báo ngã), `.png`.
Frame nằm trong RAM (~5.5 MB/giờ) đến lúc thoát; kill -9/mất điện thì mất bản ghi.

GPIO (BCM): relay 24, nút hủy 16, PWR_EN_SIM 23, LED tùy chọn (`LED_RED_PIN`,
`LED_GREEN_PIN`, mặc định chưa nối). Nút được debounce và nhận sự kiện sau khi nhả.
`--active-low` dành cho relay kích mức thấp. Demo `--gpio` còn dùng nút BCM27 mô phỏng
ngã. Radar và SIM không được dùng cùng UART.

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
`journalctl -u radar-fall -f`. Mẫu chạy `python -m src.main` với radar + GPIO + MQTT +
SIM theo `SIM_MODE`; `SIM_MODE=internet` cần user của service có quyền sudo do
`setup_sim_ppp.py`/`setup_wifi_probe.py` cấp (chạy lại với `--user radar`). Service không chờ Internet mới cho chạy cảnh báo cục bộ;
MQTT tự reconnect. Dừng service trước khi probe để tránh cùng giữ UART/GPIO.

Tài liệu giao thức: [Paho Python](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html),
[MQTT 3.1.1](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html),
[A7680C của SIMCom](https://cn.simcom.com/product/A7680C.html).
Yêu cầu từ Word cũ đã chuyển vào đây; không cần giữ Word/legacy để triển khai.
MQTT 5.0 và namespace nhiều thiết bị không nằm trong runtime hiện tại.
