# code_IOT — Hệ thống phát hiện té ngã trên Raspberry Pi 4

Chương trình chạy trên Raspberry Pi 4. Nó nhận tín hiệu té ngã (mô phỏng hoặc radar thật),
bật còi qua relay, báo về app điện thoại qua MQTT, và dùng module SIM A7680C làm
đường dự phòng khi Pi mất Wi-Fi.

Mục lục

1. [Hệ thống làm gì?](#1-hệ-thống-làm-gì)
2. [Hai công tắc cấu hình quan trọng](#2-hai-công-tắc-cấu-hình-quan-trọng)
3. [Phần cứng và đấu dây](#3-phần-cứng-và-đấu-dây)
4. [Cài đặt lần đầu](#4-cài-đặt-lần-đầu)
5. [Chạy chương trình](#5-chạy-chương-trình)
6. [Các luồng hoạt động](#6-các-luồng-hoạt-động)
7. [MQTT: các topic với app/bridge](#7-mqtt-các-topic-với-appbridge)
8. [Chuyển sang radar và model thật](#8-chuyển-sang-radar-và-model-thật)
9. [Kiểm thử](#9-kiểm-thử)
10. [Xử lý sự cố](#10-xử-lý-sự-cố)
11. [Cấu trúc mã nguồn](#11-cấu-trúc-mã-nguồn)
12. [Giới hạn và lưu ý an toàn](#12-giới-hạn-và-lưu-ý-an-toàn)

---

## 1. Hệ thống làm gì?

```text
 ┌──────────────┐   té ngã   ┌──────────────────────────────┐  MQTT   ┌─────────┐  FCM  ┌──────────┐
 │ Nguồn té ngã │ ─────────▶ │        Raspberry Pi 4        │ ──────▶ │ Bridge  │ ────▶ │ App điện │
 │ • phím f     │            │  • bật còi (relay BCM24)     │ ◀────── │ server  │ ◀──── │  thoại   │
 │   (mô phỏng) │            │  • gửi radar/fall_alert      │  lệnh,  └─────────┘       └──────────┘
 │ • radar+model│            │  • nút BCM16 tắt còi + ACK   │  trạng thái
 └──────────────┘            │  • theo dõi Wi-Fi            │
                             │  • PWR_EN_SIM BCM23 ──▶ SIM  │──▶ 4G (PPP) hoặc SMS/gọi điện
                             └──────────────────────────────┘
```

Tóm tắt một lần té ngã:

1. Có té ngã → **còi kêu ngay** (relay đóng), không cần mạng.
2. Pi gửi `radar/fall_alert = 1` lên broker MQTT → bridge tạo cảnh báo và đẩy thông báo FCM tới app.
3. Người chăm sóc bấm **nút tắt còi** trên thiết bị (hoặc "dismiss" trên app) → còi tắt,
   Pi gửi ACK để bridge ngừng nhắc lại thông báo.
4. Nếu Pi **mất Wi-Fi**: chân `PWR_EN_SIM` lên mức cao để bật module SIM, sau đó
   - chế độ `internet`: Pi lên mạng 4G qua SIM, MQTT tiếp tục chạy, app vẫn nhận cảnh báo;
   - chế độ `call_sms`: Pi gửi SMS rồi gọi điện tới số đã cấu hình.

---

## 2. Hai công tắc cấu hình quan trọng

Mọi cấu hình nằm trong [config.py](config.py). Có hai lựa chọn độc lập nhau:

### 2.1. `SIMULATION_MODE` — nguồn phát hiện té ngã

| Giá trị | Ý nghĩa | Nguồn té ngã |
|---|---|---|
| `True` (hiện tại) | **Mô phỏng**: không mở radar, không nạp model | Phím `f` + Enter (không dùng nút GPIO) |
| `False` | **Thực tế**: radar gửi dữ liệu qua UART, model tính xác suất té ngã | Radar + model (phím `f` bị khóa) |

Chế độ mô phỏng **chỉ thay nguồn té ngã**. Relay, MQTT, PWR_EN_SIM, PPP, SMS và cuộc gọi đều là thật.

### 2.2. `SIM_MODE` — dùng module SIM làm gì khi mất Wi-Fi

| Giá trị | Khi mất Wi-Fi | Cần chuẩn bị |
|---|---|---|
| `"internet"` (hiện tại) | Bật SIM → kết nối 4G (PPP) → MQTT chuyển sang 4G | `setup_wifi_probe.py`, `setup_sim_ppp.py` (APN nhà mạng) |
| `"call_sms"` | Có té ngã → bật SIM → gửi SMS rồi gọi điện | `setup_wifi_probe.py`, `SIM_PHONE`, `SIM_ALERT_ENABLED = True` |

Hai chế độ **không chạy cùng lúc** vì cùng dùng cổng UART `/dev/serial0` của modem.
Ở chế độ `internet` không có SMS/cuộc gọi; ở chế độ `call_sms` không có Internet qua SIM.

### 2.3. Các tham số hay chỉnh

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `BROKER`, `PORT` | `15.134.228.181`, `1883` | Broker MQTT (phải là địa chỉ IPv4 khi dùng `internet`) |
| `DEVICE_ID` | `pi-01` (hoặc biến môi trường `DEVICE_ID`) | Phải trùng device ID trên bridge |
| `RELAY_ACTIVE_LOW` | `False` | Đặt `True` nếu module relay kích mức thấp |
| `SIM_POWER_ON_DELAY` | `15` giây | Thời gian chờ modem khởi động sau khi bật PWR_EN_SIM, trước khi quay số PPP |
| `SIM_POWER_HOLD_SECONDS` | `60` giây | (`call_sms`) giữ nguồn modem thêm sau khi Wi-Fi trở lại |
| `SIM_POWER_OFF_MIN_SECONDS` | `15` giây | Thời gian tắt nguồn tối thiểu trước khi bật lại modem (cho tụ C4 xả về 0 V) |
| `SIM_AT_TIMEOUT` | `20` giây | (`internet`) thời gian chờ modem trả lời `AT` trước khi tắt/bật lại nguồn |
| `SIM_POWER_RETRY_LIMIT`, `SIM_POWER_RETRY_BACKOFF` | `3` lần, `120` giây | Sau 3 lần modem không lên liên tiếp, chờ 120 s rồi mới thử tiếp |
| `SIM_PPP_STALL_SECONDS` | `120` giây | (`internet`) PPP chạy quá lâu mà chưa có đường tới broker → khởi động lại modem |
| `SIM_UART_ISOLATE` | `True` | Chuyển GPIO14/15 sang input khi modem tắt, để Pi không cấp ngược điện vào VCC_SIM |
| `SIM_PHONE` | biến môi trường `SIM_PHONE` | Số nhận SMS/cuộc gọi, dạng `+84...` |
| `SIM_BAUD` | `115200` | Baud UART của modem |
| `SIM_COOLDOWN_SECONDS` | `120` giây | (`call_sms`) khoảng cách tối thiểu giữa hai lần gọi/SMS |
| `FALL_THRESHOLD`, `CLEAR_THRESHOLD`, `CONFIRM_WINDOWS`, `CLEAR_WINDOWS` | `0.80`, `0.30`, `3`, `3` | Bộ lọc kết quả model (chỉ dùng ở chế độ thực tế) |

---

## 3. Phần cứng và đấu dây

Số chân dùng **đánh số BCM** (số GPIO), kèm chân vật lý trên header 40 chân.

| Tín hiệu | BCM | Chân vật lý | Ghi chú |
|---|---:|---:|---|
| Relay còi | 24 | 18 | Mức cao = còi kêu (đảo lại nếu `RELAY_ACTIVE_LOW`) |
| PWR_EN_SIM | 23 | 16 | Mức cao = bật mạch nguồn modem SIM |
| Nút tắt còi / ACK | 16 | 36 | Nút nối xuống GND, dùng pull-up trong Pi |
| UART TX → RX modem | 14 | 8 | `/dev/serial0` |
| UART RX ← TX modem | 15 | 10 | `/dev/serial0` |
| GND chung | — | 6, 9, 14, 20, 25, 30, 34, 39 | Pi, relay, modem phải chung GND |

Lưu ý điện:

- **PWR_EN_SIM chỉ là tín hiệu điều khiển 3.3 V** cho MOSFET hoặc chân enable của mạch nguồn.
  Không cấp điện cho modem trực tiếp từ GPIO. Tín hiệu này cũng không thay cho chân PWRKEY:
  nếu bo A7680C cần xung PWRKEY để khởi động thì phải bổ sung mạch hoặc code riêng.
- Khi Pi vừa cấp điện, BCM23 và BCM24 có điện trở kéo xuống mặc định → modem tắt, relay nhả.
- **Bắt buộc có điện trở xả 2.2 kΩ (≥ 0.25 W) song song với tụ C4 1000 µF** trên đường VCC_SIM.
  Diode D2 (SS34) chặn tụ C4 xả ngược về mạch buck. Nếu không có điện trở xả, VCC_SIM giữ
  điện áp dư sau khi tắt, và lần bật sau bo SIM **có 5 V nhưng không tự khởi động**.
  Với 2.2 kΩ, C4 về gần 0 V sau khoảng 11 s, nên code chờ `SIM_POWER_OFF_MIN_SECONDS = 15` s.
- Khi modem tắt nguồn, code chuyển **GPIO14/15 sang input pull-down**, để chân TX của Pi
  (3.3 V lúc nghỉ) không cấp ngược điện qua R8 vào module (khoảng 0.6 V nếu không cách ly).
  User `pi` phải thuộc nhóm `gpio` để chạy `pinctrl` không cần sudo.
  Chương trình cũng khởi tạo cả hai chân ở mức thấp và hạ chúng xuống khi thoát.
- Nút nhấn chỉ được tính sau khi **nhấn rồi nhả** và đã qua chống dội 50 ms.
- UART của Pi là 3.3 V. Dùng mạch chuyển mức nếu bo modem dùng mức điện áp khác.
- Không còn LED rời và nút giả lập té ngã; giả lập té ngã chỉ bằng phím `f`.

---

## 4. Cài đặt lần đầu

Làm **một lần** trên Pi. Thư mục chương trình:
`/home/pi/Desktop/radar-fall-detection/raspberry_pi/code_IOT`.

### Bước 1 — Bật UART cho modem

```bash
sudo raspi-config
# Interface Options → Serial Port
#   "login shell over serial?"  → No
#   "serial port hardware enabled?" → Yes
sudo reboot
ls -l /dev/serial0          # phải tồn tại, ví dụ -> ttyAMA0
```

### Bước 2 — Thư viện Python (trong venv có sẵn)

```bash
cd /home/pi/Desktop/radar-fall-detection/raspberry_pi
source .venv/bin/activate
python -m pip install -r code_IOT/requirements.txt   # paho-mqtt, gpiozero, lgpio, pyserial
```

Không dùng `sudo pip`. Nếu `lgpio` báo lỗi biên dịch, cài thêm gói hệ thống mà thông báo lỗi yêu cầu.

### Bước 3 — Bộ kiểm tra Internet qua Wi-Fi (cần cho CẢ HAI chế độ SIM)

```bash
sudo python3 code_IOT/setup_wifi_probe.py --user pi --interface wlan0
# Kiểm tra (chạy bằng user pi, không cần mật khẩu):
sudo -n /usr/bin/python3 -I /usr/local/libexec/pi-wifi-probe.py
# Kết quả đúng khi Wi-Fi có Internet: "status": "online", "interface": "wlan0"
```

Script này cài một chương trình nhỏ, thuộc root, để kiểm tra Internet **đúng qua wlan0**:
nó thử kết nối TLS tới 1.1.1.1 và 8.8.8.8, ngay cả khi route mặc định đang đi qua SIM.
Script cũng cấp quyền sudo cho đúng lệnh đó và đặt `rp_filter=2` trên `wlan0`.

### Bước 4a — Nếu dùng `SIM_MODE = "internet"`: cấu hình PPP

```bash
sudo apt install ppp
sudo python3 code_IOT/setup_sim_ppp.py --apn <APN_CUA_NHA_MANG> --user pi --baud 115200
```

- `<APN_CUA_NHA_MANG>`: APN Internet do nhà mạng của SIM cung cấp.
- Script tạo các file sau:
  - kịch bản quay số `/etc/chatscripts/pi-sim-*`;
  - cấu hình `/etc/ppp/peers/pi-sim`;
  - script route/DNS `/usr/local/libexec/pi-sim-ip-up|down`;
  - service `pi-sim-ppp.service`;
  - quyền sudo để user `pi` chỉ được `start`/`stop` đúng service này.
- Service **không tự chạy khi khởi động**. Chương trình chính sẽ bật/tắt nó khi cần.
- Muốn đổi APN hoặc baud: dừng chương trình, `sudo systemctl stop pi-sim-ppp.service`, rồi chạy lại script.

### Bước 4b — Nếu dùng `SIM_MODE = "call_sms"`: số điện thoại

Trong `config.py` đặt `SIM_MODE = "call_sms"` và `SIM_ALERT_ENABLED = True`, rồi trước khi chạy:

```bash
export SIM_PHONE="+84912345678"   # thay bằng số thật; bỏ số 0 đầu, thêm +84
export SIM_BAUD="115200"
```

`export` chỉ có tác dụng trong terminal hiện tại. Không đưa số thật lên GitHub.

---

## 5. Chạy chương trình

```bash
cd /home/pi/Desktop/radar-fall-detection/raspberry_pi
source .venv/bin/activate
python code_IOT/main.py --keyboard --device-id pi-01
# hoặc: python -m code_IOT --keyboard --device-id pi-01
```

| Tùy chọn | Ý nghĩa |
|---|---|
| `--keyboard` | Bật điều khiển bằng bàn phím (gõ phím rồi Enter) |
| `--device-id pi-01` | ID thiết bị, phải trùng với bridge |
| `--broker IP`, `--port N` | Ghi đè broker trong config |
| `--active-low` | Relay kích mức thấp |

Phím điều khiển (mỗi phím **gõ rồi nhấn Enter**):

| Phím | Tác dụng | Chế độ thực tế |
|---|---|---|
| `f` | Giả lập té ngã | Bị khóa |
| `s` | Tắt còi + gửi ACK (giống nút BCM16) | Dùng được |
| `w` | Giả lập **mất Wi-Fi** cho nhánh SIM (Wi-Fi thật vẫn chạy) | Bị khóa |
| `r` | Bỏ giả lập, dùng lại trạng thái Wi-Fi thật | Dùng được |
| `q` hoặc Ctrl+C | Thoát an toàn | Dùng được |

Chỉ chạy **một** chương trình điều khiển GPIO cùng lúc. Chương trình cũ `src/code_IOT.py`
dùng GPIO23 làm relay, nên phải dừng nó trước.

Log khởi động mẫu:

```text
INFO: Chế độ MÔ PHỎNG; SIM_MODE=internet; relay BCM24; nút tắt còi BCM16; PWR_EN_SIM BCM23.
INFO: Wi-Fi: connected
INFO: Đường tới broker đã kiểm tra: wifi, IP nguồn 192.168.1.20.
INFO: MQTT da ket noi va dang ky du 4 topic; device_id=pi-01.
```

---

## 6. Các luồng hoạt động

### 6.1. Kiến trúc: ai làm việc gì

Chương trình có **một vòng lặp chính** chạy khoảng 5 ms/lần, cùng một số **luồng phụ (thread)**.
Những việc chậm (mạng, lệnh hệ thống, UART, model) đều chạy ở luồng phụ, nên nút bấm và
relay luôn phản hồi ngay.

| Thành phần | Chạy ở | Nhiệm vụ |
|---|---|---|
| Vòng lặp chính (`main.py`) | main thread | Đọc nút/phím, bật tắt relay, ghi PWR_EN_SIM, điều phối mọi thứ. **Chỉ luồng này chạm GPIO** |
| `WifiMonitor` | thread `wifi-monitor` | Mỗi 1 s hỏi `nmcli` xem wlan0 còn nối router không |
| `WifiInternetMonitor` | thread `wifi-wan-monitor` | Mỗi 5 s kiểm tra Internet thật qua wlan0 |
| `SimInternetWorker` | thread `sim-ppp` | (`internet`) Quyết định Wi-Fi hay SIM, bật/tắt PPP, kiểm tra đường tới broker |
| `SimAlertWorker` | thread `sim-alert` | (`call_sms`) Gửi lệnh AT: SMS rồi gọi |
| `MqttApp` | thread Paho + `mqtt-route` | Kết nối MQTT, nhận lệnh, gửi trạng thái, nối lại khi đổi mạng |
| `RadarWorker` | thread `radar-uart-model` | (thực tế) Đọc UART radar, chạy model |

Mỗi vòng lặp chính làm lần lượt:

```text
1. Xử lý lệnh từ app (bật/tắt hệ thống, dismiss) và trạng thái alert từ bridge
2. Lấy kết quả radar (chế độ thực tế)
3. Đọc nút BCM16 và phím bàn phím → té ngã (f) / tắt còi / thoát
4. Cập nhật relay
5. Lấy trạng thái Wi-Fi (có áp dụng giả lập w/r)
6. Nhánh SIM: (internet) chọn đường mạng cho MQTT + ghi PWR_EN_SIM
              (call_sms) xét gửi SMS/gọi + ghi PWR_EN_SIM
7. Gửi MQTT: trạng thái, bản tin té ngã, ACK
```

### 6.2. Khởi động và tắt

**Khởi động:**

1. Đọc config, kiểm tra cấu hình. Ở chế độ thực tế, chương trình dừng ngay nếu radar/model chưa sẵn sàng.
2. Khởi tạo GPIO: relay **tắt**, PWR_EN_SIM **mức thấp**, các nút bấm.
3. Khởi động luồng theo dõi Wi-Fi và luồng SIM.
   - `internet`: tắt PPP cũ còn sót, rồi kiểm tra đường tới broker qua wlan0.
     MQTT **chỉ kết nối sau khi** đường này được xác nhận.
   - `call_sms`: nếu chưa có số điện thoại hoặc `SIM_ALERT_ENABLED=False` thì không tạo
     worker gọi/SMS; các chức năng khác vẫn chạy.
4. Kết nối MQTT (bất đồng bộ, không chặn chương trình).

**Tắt** (phím `q`, Ctrl+C hoặc `SIGTERM`), theo đúng thứ tự an toàn:

```text
relay TẮT → MQTT gửi "offline" rồi ngắt → dừng PPP → trả GPIO14/15 về UART
         → dừng các luồng → PWR_EN_SIM xuống THẤP → giải phóng GPIO
```

Còi được tắt **trước tiên**. Nguồn modem chỉ tắt **sau khi** PPP đã dừng hẳn.

### 6.3. Luồng té ngã

```text
phím f (mô phỏng)   hoặc   radar+model xác nhận (thực tế)
                  │
                  ▼
      Hệ thống đang BẬT? ── không ──▶ bỏ qua
                  │ có
                  ▼
      Còi BẬT ngay (relay BCM24)
      Xếp bản tin té ngã vào hàng đợi MQTT (tối đa 16, trong RAM)
                  │
                  ▼
      MQTT sẵn sàng? ── chưa ──▶ giữ trong hàng đợi, gửi khi kết nối lại
                  │ rồi
                  ▼
      Publish radar/fall_alert = "1"  ──▶  Bridge tạo alert_id, gửi FCM tới app,
                                            publish system/alert_state (active=true)
```

Ở chế độ `call_sms`, nếu lúc té ngã Pi đang mất Wi-Fi thì có thêm SMS và cuộc gọi (xem 6.8).

### 6.4. Luồng tắt còi và ACK

Có hai cách tắt còi, khác nhau ở chỗ có gửi ACK hay không:

| Cách | Còi | Gửi ACK cho bridge? |
|---|---|---|
| Nút BCM16 / phím `s` (tại thiết bị) | Tắt ngay | **Có** |
| App gửi `dismiss` | Tắt ngay | Không (app đã báo bridge rồi) |

Quy trình ACK khi bấm nút:

```text
Bấm nút → còi tắt ngay
   │
   ├─ Đã biết cảnh báo đang active (alert_id, revision từ bridge)?
   │     → bỏ các bản tin té ngã CŨ chưa gửi (tránh mở lại cảnh báo vừa xác nhận)
   │     → gửi {"version":1,"device_id","alert_id","revision"} lên device/alert_ack (QoS1)
   │     → cứ 2 s gửi lại cho tới khi bridge publish revision mới:
   │           cùng alert_id và active=false → "Bridge da xac nhan ACK" ✔
   │           trạng thái khác               → hủy ACK cũ
   │
   └─ Chưa biết alert_id (vừa ngã, bridge chưa trả lời)?
         → chờ tối đa 10 s; có trạng thái active thì gửi ACK
         → quá 10 s: chỉ tắt còi; cần bấm lại sau khi bridge đồng bộ
```

ACK đang chờ chỉ nằm trong RAM: nếu Pi khởi động lại thì mất. Bấm nút **không hủy** SMS hoặc
cuộc gọi đã xếp hàng.

### 6.5. Bật/tắt hệ thống từ app

- App gửi `app/control/power` = `0`/`off`:
  - tắt còi, bỏ qua mọi té ngã mới;
  - ở chế độ thực tế, radar ngừng xử lý;
  - Pi publish `system/power = 0` và `system/radar_status = disconnected`.
- App gửi `1`/`on`: hoạt động lại bình thường.
- Nút tắt còi vẫn dùng được khi hệ thống đang tắt.

### 6.6. Luồng theo dõi Wi-Fi (hai tầng)

```text
Tầng 1 — Liên kết router (WifiMonitor, mỗi 1 s, dùng nmcli)
   connected     : wlan0 đã kết nối router
   disconnected  : wlan0 mất kết nối router
   UNKNOWN       : nmcli lỗi / không quản lý / dữ liệu cũ quá 4 s  → KHÔNG coi là mất Wi-Fi

Tầng 2 — Internet thật qua wlan0 (WifiInternetMonitor, mỗi 5 s, chỉ khi tầng 1 = connected)
   Thử TLS cổng 443 tới 1.1.1.1 và 8.8.8.8, bắt buộc đi qua wlan0
   online   : ít nhất 1 đích thành công
   offline  : cả 2 đích lỗi  → đếm 1 lần lỗi
   unknown  : lỗi quyền / chứng chỉ / helper  → không đếm
   3 lần offline LIÊN TIẾP (~15 s) = "Wi-Fi còn router nhưng mất Internet"
```

Kết luận "**mất Wi-Fi**" khi xảy ra **một** trong hai trường hợp:

- tầng 1 = disconnected (hoặc đang giả lập bằng phím `w`); kết luận ngay;
- tầng 1 = connected nhưng tầng 2 lỗi 3 lần liên tiếp.

Trạng thái UNKNOWN không bao giờ tự kích hoạt SIM. Lỗi broker cũng không được tính là mất Wi-Fi,
vì tầng 2 kiểm tra Internet độc lập với broker.

### 6.7. Luồng Internet qua SIM (`SIM_MODE = "internet"`)

**Chuyển sang SIM:**

```text
Mất Wi-Fi (6.6)  hoặc  app gửi app/control/network = "sim"
   │
   ▼
Modem đã tắt đủ SIM_POWER_OFF_MIN_SECONDS = 15 s?  ── chưa ──▶ chờ (tụ C4 xả về 0 V)
   │ rồi
   ▼
PWR_EN_SIM = HIGH  (bật nguồn modem)
   │  chờ SIM_POWER_ON_DELAY = 15 s cho modem khởi động
   ▼
GPIO14/15 về UART (TXD0/RXD0) → gửi "AT" tối đa 20 s
   ├─ không có OK ──▶ cách ly UART → PWR_EN_SIM = LOW → chờ 15 s → bật lại (về bước trên)
   │                  3 lần lỗi liên tiếp → chờ 120 s rồi mới thử tiếp
   │ có OK
   ▼
sudo systemctl start pi-sim-ppp.service
   │  pppd quay số APN qua /dev/serial0 → tạo interface ppp-sim
   │  thêm default route metric 5 qua ppp-sim (không xóa route Wi-Fi/LAN), cấu hình DNS
   ▼
Mỗi 3 s kiểm tra: route tới broker đi qua ppp-sim? kết nối TCP tới broker được?
   │  được
   ▼
MQTT gửi "offline" qua đường cũ → nối lại qua 4G (bind IP của ppp-sim)
   → publish system/network = "sim"; té ngã đang chờ được gửi đi

Nếu PPP chạy quá SIM_PPP_STALL_SECONDS = 120 s mà vẫn chưa có đường tới broker
   → dừng PPP → tắt nguồn modem → bật lại theo đúng trình tự trên (modem bị treo)
```

**Quay lại Wi-Fi:**

```text
Wi-Fi có Internet ỔN ĐỊNH liên tục ≥ 30 s (chế độ auto)
   hoặc app gửi "wifi" và lần kiểm tra Internet qua Wi-Fi gần nhất thành công
   │
   ▼
sudo systemctl stop pi-sim-ppp.service   (dừng PPP TRƯỚC)
   │  dừng thành công
   ▼
GPIO14/15 → input pull-down (cách ly UART)
   ▼
PWR_EN_SIM = LOW   (tắt nguồn modem SAU)
   ▼
Kiểm tra đường qua wlan0 → MQTT nối lại qua Wi-Fi → system/network = "wifi"
```

Lệnh từ app qua `app/control/network` (gửi **không retain**; bản tin retained bị bỏ qua):

| Lệnh | Tác dụng |
|---|---|
| `sim` | Giữ SIM cho tới khi có lệnh khác, kể cả khi Wi-Fi tốt |
| `wifi` | Về Wi-Fi ngay nếu Internet qua Wi-Fi đang tốt; nếu không thì bỏ qua lệnh |
| `auto` | Tự động (mặc định khi khởi động): mất Wi-Fi → SIM; Wi-Fi tốt 30 s → Wi-Fi |

Những điểm cần biết:

- Trong lúc đổi mạng, MQTT tạm ngắt. Còi, nút bấm và hàng đợi té ngã vẫn hoạt động, té ngã
  được gửi bù khi MQTT nối lại.
- Kiểm tra đường tới broker phải **lỗi 3 lần liên tiếp** (~9 s) mới bỏ đường đang dùng,
  nên mạng chập chờn một lần không làm MQTT ngắt.
- Nếu pppd thoát bất thường, systemd tự khởi động lại sau 10 s.
- Mỗi lần bật modem, chương trình chỉ quay số PPP sau khi modem **trả lời `AT`**. Bo SIM có
  lúc không tự lên khi vừa có điện; chương trình tự tắt rồi bật lại nguồn để xử lý, bạn không
  cần chạm que đo vào nguồn nữa.
- Ngay khi khởi động, chương trình cũng chờ 15 s rồi mới bật modem, vì lần chạy trước có thể
  vừa tắt modem.
- Phím `w` đổi route mặc định **THẬT** sang SIM. SSH trong cùng mạng LAN thường vẫn giữ được,
  còn SSH qua Internet/VPN có thể bị ngắt.
- Chế độ này **không** gửi SMS hay gọi điện.

### 6.8. Luồng gọi/SMS (`SIM_MODE = "call_sms"`)

```text
Có té ngã MỚI
   │
   ├─ Mạng đang tốt (Wi-Fi + Internet)            → không gửi SIM
   ├─ Mạng chưa rõ (UNKNOWN / chưa đủ kiểm tra)   → chờ kết luận tối đa 180 s
   └─ Mất Wi-Fi (6.6)                             → xếp 1 tác vụ SIM
                                                     │
   PWR_EN_SIM = HIGH (đã bật từ lúc mất Wi-Fi) ◀─────┘
   │
   ▼  SimAlertWorker (tối đa 75 s chuẩn bị)
   Mở /dev/serial0 → AT, ATE0 → AT+CPIN? (SIM READY) → AT+CREG?/CEREG? (đã đăng ký mạng)
   │
   ▼
   Gửi SMS: "CANH BAO TE NGA! WiFi mat ket noi. Kiem tra ngay. <thời gian>"
   │  (lỗi SMS → KHÔNG gửi lại để tránh trùng, vẫn chuyển sang gọi)
   ▼
   Gọi ATD<số>; → chờ tối đa 25 s → gác máy ATH
```

Quy tắc của nhánh này:

- Mỗi lần chỉ có 1 tác vụ. Sau mỗi lần gửi có **cooldown 120 s**, té ngã trong lúc đó được gộp lại.
- PWR_EN_SIM ở mức HIGH khi mất Wi-Fi hoặc khi đang gửi SMS/gọi. Sau khi Wi-Fi trở lại,
  nguồn modem được giữ thêm 60 s để Wi-Fi chập chờn không làm bật/tắt modem liên tục.
- Sau khi tắt, modem chỉ được bật lại khi đã tắt đủ 15 s (cho tụ C4 xả hết).
  SimAlertWorker tự chờ modem sẵn sàng tới 75 s.
- "Modem chấp nhận lệnh" **chưa có nghĩa** là điện thoại đã nhận SMS hay đã nghe máy.
- Khi mất Wi-Fi, MQTT thường cũng mất nên app có thể không nhận được FCM; SMS và cuộc gọi
  là đường báo duy nhất trong lúc đó.

### 6.9. Luồng radar thật (`SIMULATION_MODE = False`)

```text
RadarWorker: mở SERIAL_PORT → adapter.configure() → đọc byte UART → adapter.feed()
   → model trả xác suất té ngã p ∈ [0, 1] cho mỗi cửa sổ dữ liệu
   │
   ▼ (vòng lặp chính, bộ lọc FallGate)
   p ≥ 0.80 liên tiếp 3 cửa sổ  → XÁC NHẬN TÉ NGÃ (luồng 6.3), rồi "khóa"
   Đang khóa: phải có p ≤ 0.30 liên tiếp 3 cửa sổ mới cho phép báo lần mới
   Kết quả cũ hơn 3 s, mất thứ tự hoặc mất kết nối → xóa bộ đếm
   Không có byte UART trong 5 s → đóng cổng, thử lại sau 5 s; radar_status = disconnected
```

Bộ khóa giúp một lần ngã chỉ báo một lần. Sau khi tắt còi, điểm số cao kéo dài cũng
không bật còi lại.

---

## 7. MQTT: các topic với app/bridge

| Topic | Hướng | Nội dung |
|---|---|---|
| `system/availability` | Pi → | `online` / `offline`, retained. LWT = `offline` |
| `system/power` | Pi → | `1` / `0`, retained |
| `system/radar_status` | Pi → | `connected` / `disconnected`, retained |
| `system/network` | Pi → | `wifi` / `sim`, retained |
| `radar/fall_alert` | Pi → | `1`, QoS0, không retain: mỗi bản tin là một lần té ngã |
| `device/alert_ack` | Pi → | JSON `{"version":1,"device_id","alert_id","revision"}`, QoS1, không retain |
| `app/control/power` | → Pi | `1`/`on`, `0`/`off` |
| `app/control/alert` | → Pi | `dismiss` |
| `app/control/network` | → Pi | `wifi` / `sim` / `auto` (không retain; chỉ có tác dụng ở `internet`) |
| `system/alert_state` | bridge → Pi | JSON `{"version":1,"device_id","revision","active","alert_id"}`, retained |

Pi chỉ nhận `system/alert_state` khi `device_id` trùng. `revision` phải tăng dần; bản tin có
revision cũ bị bỏ qua. Nếu xóa database của bridge (revision quay về 0), hãy **khởi động lại Pi**.

---

## 8. Chuyển sang radar và model thật

Hiện [radar_adapter.py](radar_adapter.py) mới là khung, các hàm còn `NotImplementedError`.
Chỉ đổi `SIMULATION_MODE = False` thì chưa thể nhận diện thật.

1. Hoàn thiện 4 hàm trong `RadarAdapter`:
   1. `__init__`: nạp model **một lần**, đúng định dạng (TorchScript / state_dict / ONNX…).
   2. `reset`: xóa bộ đệm và cửa sổ dữ liệu khi mất kết nối hoặc bật lại hệ thống.
   3. `configure`: gửi lệnh cấu hình/start radar đúng firmware (range, frame rate **giống lúc train**).
   4. `feed`: ghép gói UART → xử lý IQ/DSP **đúng pipeline train** → chạy model → trả `[p_fall]`.
2. Sửa `config.py`:
   ```python
   SIMULATION_MODE = False
   SERIAL_PORT = "/dev/serial/by-id/..."   # xem: python -m serial.tools.list_ports -v
   SERIAL_BAUD = ...                        # baud của firmware radar
   MODEL_PATH = "models/..."               # tuyệt đối, hoặc tương đối với thư mục raspberry_pi
   ADAPTER_READY = True
   ```
3. Hiệu chỉnh `FALL_THRESHOLD`, `CLEAR_THRESHOLD`, `CONFIRM_WINDOWS`, `CLEAR_WINDOWS` trên tập validation.
4. Chạy `python code_IOT/main.py` (có thể bỏ `--keyboard`).
   Phím `f`/`w` bị khóa. Relay, nút tắt còi, MQTT và SIM vẫn hoạt động như cũ.

Nếu dùng firmware Acconeer Exploration Server thì dùng SDK/driver tương ứng thay cho pySerial.
Không để SDK và pySerial cùng mở một cổng.

---

## 9. Kiểm thử

### 9.1. Test tự động (không cần phần cứng)

```bash
cd /home/pi/Desktop/radar-fall-detection/raspberry_pi
.venv/bin/python -m unittest discover -s code_IOT/tests -v
```

Test dùng GPIO, MQTT và lệnh hệ thống giả: không bật relay, không chạy sudo/PPP, không gửi SMS
hay kết nối broker. Test bao phủ:

- luồng f/s/q, ACK/retry, chống dội nút;
- trình tự PWR_EN_SIM ↔ PPP, lọc kết quả radar;
- giả lập w/r, chịu lỗi kiểm tra đường mạng.

Bộ test này không thay được việc thử trên Pi với modem, radar và app thật.

### 9.2. Thử trên phần cứng — chế độ mô phỏng

| Bước | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | `f` + Enter | Còi kêu, app nhận thông báo |
| 2 | Bấm nút BCM16 (hoặc `s`) | Còi tắt; log `Da xep ACK...` rồi `Bridge da xac nhan ACK` |
| 3 | App gửi dismiss sau một lần `f` | Còi tắt, không gửi ACK |

### 9.3. Thử Internet qua SIM bằng phím `w`

| Bước | Thao tác | Log / kiểm tra mong đợi |
|---|---|---|
| 1 | `w` + Enter | `GIẢ LẬP MẤT WI-FI`; nếu vừa khởi động thì có `Chờ ...s cho tụ VCC_SIM xả hết` |
| 2 | Chờ tối đa ~15 s | `PWR_EN_SIM (BCM23) -> HIGH` |
| 2b | Chờ ~15 s nữa | `UART GPIO14/15: bật lại TXD0/RXD0` → `Modem trả lời AT` → `Đã yêu cầu PPP start` |
| 3 | Chờ PPP lên | `Đường tới broker đã kiểm tra: sim, IP nguồn ...`, MQTT kết nối lại |
| 4 | `f` + Enter | App nhận thông báo **qua 4G** |
| 5 | `r` + Enter, chờ ≥ 30 s | `phục hồi ổn định ít nhất 30s`, `PPP stop`, `PWR_EN_SIM -> LOW`, MQTT về Wi-Fi |

Lệnh xem trạng thái trong terminal khác:

```bash
pinctrl get 23,24                         # mức chân PWR_EN_SIM và relay (hi/lo)
ip -4 route                               # có "default dev ppp-sim metric 5" khi đang dùng SIM
systemctl status pi-sim-ppp.service
journalctl -u pi-sim-ppp.service -f       # log quay số của pppd
```

### 9.4. Thử mất Wi-Fi thật

Ngắt Wi-Fi thật thì phiên SSH qua Wi-Fi cũng mất, và chương trình gắn với phiên đó có thể bị dừng theo.
Hãy chạy qua cáp LAN, dùng màn hình + bàn phím gắn trực tiếp, hoặc chạy chương trình
dưới dạng service. Phím `w` không gặp vấn đề này.

---

## 10. Xử lý sự cố

| Hiện tượng / log | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `Chưa kiểm tra được WAN ... setup_wifi_probe.py` | Chưa cài helper hoặc thiếu quyền sudo | Làm lại Bước 3 mục 4 |
| `Wi-Fi: UNKNOWN` | `nmcli` lỗi, wlan0 không do NetworkManager quản lý | `nmcli device status` |
| (`internet`) MQTT không bao giờ kết nối, log `PPP/kiểm tra mạng: sudo: ...` | Chưa chạy `setup_sim_ppp.py` nên không `systemctl stop` được | Làm Bước 4a; chạy thử `sudo -n systemctl stop pi-sim-ppp.service` |
| `Modem không trả lời AT ... tắt nguồn rồi bật lại` | Bo SIM không tự khởi động, sai baud, đứt dây TX/RX | Kiểm tra điện trở xả C4; đo VCC_SIM về 0 V khi tắt; tăng `SIM_POWER_ON_DELAY`; kiểm tra dây UART |
| `Modem lỗi 3 lần liên tiếp. Chờ 120s` | Modem không lên sau nhiều lần bật lại | Kiểm tra nguồn 5V_BUCK, jumper JP1x3 ở `5V_BUCK`, pin, SIM, ăng-ten |
| `Không đổi được chân UART bằng pinctrl` | User không thuộc nhóm `gpio` hoặc thiếu `/usr/bin/pinctrl` | `groups` phải có `gpio`; hoặc đặt `SIM_UART_ISOLATE = False` |
| `PPP chạy 120s mà chưa có đường tới broker` | Modem treo, sai APN, hết data, sóng yếu | `journalctl -u pi-sim-ppp -f`; chương trình đã tự khởi động lại modem |
| `Kiểm tra đường sim tới broker lỗi 3/3` | PPP chưa lên: sai APN, modem chưa khởi động, SIM hết data | `journalctl -u pi-sim-ppp -f`; tăng `SIM_POWER_ON_DELAY`; kiểm tra APN |
| PPP báo không mở được `/dev/serial0` | Cổng bị chương trình khác chiếm (minicom, call_sms…) | Chỉ một chương trình dùng UART |
| `Gọi/SMS chưa bật` | Thiếu `SIM_PHONE` hoặc `SIM_ALERT_ENABLED=False` | Xem Bước 4b |
| `SIM chua READY` / `chua dang ky mang` | Thiếu SIM, có mã PIN, sóng yếu, modem chưa có nguồn | Kiểm tra SIM, ăng-ten, PWR_EN_SIM |
| `Gom canh bao SIM: ... cooldown` | Té ngã trong vòng 120 s sau lần gửi trước | Hành vi bình thường |
| `Bo qua alert_state sai dinh dang/device_id` | `--device-id` khác bridge | Đặt cùng `pi-01` |
| `Het han cho ID bridge` | Bấm nút khi bridge chưa trả trạng thái | Kiểm tra bridge; bấm lại |
| `Broker tu choi subscribe` | Broker có phân quyền topic | Cấp quyền 4 topic ở mục 7 |
| Còi kêu ngược (kêu khi nghỉ) | Relay kích mức thấp | `--active-low` hoặc `RELAY_ACTIVE_LOW = True` |
| Lỗi GPIO "busy" khi khởi động | Chương trình cũ vẫn chạy | Dừng tiến trình cũ (`pgrep -af python`) |

---

## 11. Cấu trúc mã nguồn

| File | Trách nhiệm |
|---|---|
| [main.py](main.py) | Điểm chạy chính: tạo các thành phần, vòng lặp chính, thứ tự tắt an toàn |
| [config.py](config.py) | Toàn bộ cấu hình: chân GPIO, broker, chế độ, ngưỡng, thời gian |
| [controller.py](controller.py) | Trạng thái hệ thống (bật/tắt, còi), chuyển té ngã/tắt còi sang MQTT và phần cứng |
| [hardware.py](hardware.py) | GPIO: relay, PWR_EN_SIM, nút bấm có chống dội |
| [mqtt_app.py](mqtt_app.py) | MQTT: kết nối, nhận lệnh, publish trạng thái, té ngã, ACK; đổi đường mạng |
| [simulation.py](simulation.py) | Bàn phím `f/s/w/r/q` |
| [fall_detection.py](fall_detection.py) | Luồng radar, bộ lọc FallGate, loại kết quả cũ |
| [radar_adapter.py](radar_adapter.py) | Khung ghép radar + DSP + model (cần hoàn thiện) |
| [wifi_monitor.py](wifi_monitor.py) | Tầng 1: trạng thái liên kết wlan0 qua `nmcli` |
| [sim_internet.py](sim_internet.py) | Tầng 2 (`WifiInternetMonitor`) và chế độ Internet qua SIM (`SimInternetWorker`) |
| [sms_network.py](sms_network.py) | Chế độ `call_sms`: quyết định khi nào gửi SMS/gọi, khi nào bật nguồn modem |
| [sim_alert.py](sim_alert.py) | Worker SMS/gọi: hàng đợi, cooldown |
| [sim_modem.py](sim_modem.py) | Lệnh AT cho A7680C: kiểm tra SIM/mạng, SMS, gọi, gác máy |
| [setup_wifi_probe.py](setup_wifi_probe.py) | Cài một lần: helper kiểm tra Internet qua wlan0 |
| [setup_sim_ppp.py](setup_sim_ppp.py) | Cài một lần: cấu hình PPP/service cho SIM |
| [tests/test_behavior.py](tests/test_behavior.py) | Test tự động với phần cứng giả |
| `__init__.py`, `__main__.py` | Cho phép chạy `python -m code_IOT` |

---

## 12. Giới hạn và lưu ý an toàn

- **MQTT chưa có mật khẩu và chưa mã hóa** (cổng 1883 trên IP công khai). Ai biết địa chỉ broker
  cũng có thể gửi `app/control/power = 0` để tắt hệ thống, hoặc gửi trạng thái giả. Trước khi dùng
  thật nên bật username/password, ACL theo topic và TLS (cổng 8883).
- Hàng đợi té ngã, ACK và tác vụ SMS chỉ nằm trong RAM, nên mất khi Pi khởi động lại hoặc mất điện.
- Bản tin té ngã gửi QoS0: broker nhận được không có nghĩa app đã hiện thông báo.
- SMS và cuộc gọi không có xác nhận đã tới người nhận.
- `SIM_POWER_ON_DELAY` (15 s) chỉ là giá trị khởi đầu, cần đo thời gian khởi động thật của module.
- Nếu bỏ điện trở xả ở C4 thì phải tăng `SIM_POWER_OFF_MIN_SECONDS` lên rất nhiều, và vẫn
  không đảm bảo bo SIM tự khởi động.
- Ngưỡng model trong config là giá trị ví dụ, cần hiệu chỉnh trên dữ liệu validation trước khi dùng thật.
