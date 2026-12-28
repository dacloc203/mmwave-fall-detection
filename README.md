# Hệ thống phát hiện té ngã thời gian thực bằng radar 60.5 GHz kết hợp CNN

![Radar](https://img.shields.io/badge/Radar-Acconeer%20XM125%20%2860.5%20GHz%29-0A66C2?style=flat)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?style=flat&logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-MobileNetV2-EE4C2C?style=flat&logo=pytorch&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi-4%20%2864--bit%29-A22846?style=flat&logo=raspberrypi&logoColor=white)
![React Native](https://img.shields.io/badge/React%20Native-0.87%20%2B%20TypeScript-61DAFB?style=flat&logo=react&logoColor=111111)
![IoT](https://img.shields.io/badge/IoT-MQTT%20%7C%20FCM%20%7C%204G%20SIM-5C2D91?style=flat)

Hệ thống phát hiện té ngã sử dụng module radar sóng milimet **Acconeer XM125 (cảm biến A121, 60.5 GHz)**, trích xuất tín hiệu I/Q thô (Sparse IQ), xử lý tín hiệu thành dạng spectrogram micro-Doppler để phân loại trạng thái `fall` / `non-fall` bằng mô hình **MobileNetV2**, triển khai suy luận thời gian thực trên **Raspberry Pi** và gửi cảnh báo tới ứng dụng di động **React Native** qua MQTT/FCM.

## Mục lục

- [Tổng quan hệ thống](#tổng-quan-hệ-thống)
- [Kiến trúc tổng thể](#kiến-trúc-tổng-thể)
- [Các phân hệ và tài liệu chi tiết](#các-phân-hệ-và-tài-liệu-chi-tiết)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Kiểm thử tổng thể](#kiểm-thử-tổng-thể)
- [Quy ước Git và giới hạn hiện tại](#quy-ước-git-và-giới-hạn-hiện-tại)

## Tổng quan hệ thống

Hệ thống giải quyết bài toán phát hiện té ngã không tiếp xúc (non-contact) dựa trên tín hiệu I/Q từ radar FMCW/pulsed coherent (A121) đặt trong phòng. Chuỗi xử lý đầu-cuối (end-to-end) gồm các bước: thu frame I/Q qua UART, khử thành phần tĩnh (DC removal), biến đổi FFT tạo phổ micro-Doppler, chuẩn hóa thành ảnh đầu vào cho mạng MobileNetV2, hậu xử lý xác suất theo chuỗi thời gian và kích hoạt cảnh báo đa kênh (còi tại chỗ, MQTT/FCM, dự phòng SIM 4G/SMS).

| Thành phần / Tham số | Giá trị kỹ thuật |
|---|---|
| Cảm biến radar | Acconeer XM125 / A121 (60.5 GHz), giao tiếp UART 115200 baud |
| Cấu hình quét | `start_point=400`, `step_length=240`, `num_points=3` (~1.0 / 1.6 / 2.2 m), `PROFILE_5`, `HWAAS=32` |
| Tần số lấy mẫu | `frame_rate=10 Hz`, `sweeps_per_frame=64`, `sweep_rate=2800 Hz` |
| Trục vận tốc micro-Doppler | Phạm vi `±3.47 m/s`, độ phân giải `0.108 m/s` (43.75 Hz/bin); vận tốc hướng tâm theo chuẩn A121 (`v = dR/dt`: âm = tiến lại gần, dương = ra xa, ngược dấu quy ước Doppler truyền thống) |
| Cửa sổ spectrogram | 64 frame (6.4 s), `to_db` → cắt percentile 1–99% → min-max `[0, 1]` → resize bicubic `224×224` |
| Bước trượt (stride) | Huấn luyện mặc định 1.0 s (fall/non-fall 12 s) hoặc 3.2 s (non-fall 30/60 s); chạy thực tế và replay 0.5 s (5 frame) |
| Mô hình phân loại | MobileNetV2 (pretrained ImageNet, 2 lớp `non-fall` / `fall`) |
| Chính sách cảnh báo trên Pi | `mobilenet_v2_radar_final.pt`: `threshold=0.6`, `consecutive=3`, `cooldown=3.0 s` |

## Kiến trúc tổng thể

```mermaid
flowchart LR
  XM[XM125 / A121<br/>UART 115200] --> PI[Raspberry Pi<br/>Core 0 DSP · Core 1 CNN · Core 2 Alert]
  PI -->|GPIO| HW[Còi relay / Nút bấm / PWR_EN_SIM]
  PI -->|Wi-Fi hoặc PPP 4G| EC2[Hạ tầng EC2<br/>Mosquitto 1883/9001 · Bridge FCM · FastAPI]
  PI -->|SIM_MODE=call_sms| SIM[Module A7680C<br/>SMS / Cuộc gọi]
  EC2 <-->|MQTT WebSocket / FCM / HTTP| APP[Mobile App<br/>FallDetectApp React Native]
```

Repository tách biệt rõ hai pha thực thi:

- **Pha nghiên cứu và huấn luyện (`ai/`):** Chạy offline trên PC/GPU để thu thập dữ liệu, tiền xử lý, chọn cửa sổ bằng thuật toán Power Burst Curve (PBC), huấn luyện mô hình và đánh giá hậu xử lý.
- **Pha triển khai (`raspberry_pi/` và `mobile_app/`):** Phần mềm trên Raspberry Pi chạy độc lập hoàn toàn với `ai/`, không import mã nguồn từ `ai/`. Phía máy chủ trung gian (Mosquitto broker, FCM bridge và API lịch sử trên EC2) chạy ngoài repository này; các script tham chiếu của bridge nằm tại `mobile_app/FallDetectApp/docs/examples/`.

## Các phân hệ và tài liệu chi tiết

| Phân hệ | Tài liệu chi tiết | Phạm vi phụ trách |
|---|---|---|
| AI & Xử lý tín hiệu | [ai/README.md](ai/README.md) | Thu thập dữ liệu XM125, DSP micro-Doppler, chọn cửa sổ PBC, `RadarSpecAugment`, huấn luyện MobileNetV2, đánh giá 5-fold CV và hậu xử lý |
| Runtime Raspberry Pi | [raspberry_pi/README.md](raspberry_pi/README.md) | Kiến trúc 3 tiến trình ghim CPU core, suy luận thời gian thực, GPIO relay/nút bấm, giao thức MQTT QoS 1, dự phòng SIM A7680C và kiểm tra phần cứng |
| Ứng dụng di động | [mobile_app/README.md](mobile_app/README.md) | Ứng dụng React Native (`FallDetectApp`), giao thức cảnh báo lặp MQTT/FCM, đồng bộ lịch sử API EC2, cấu hình thông báo và build APK Android |

## Cấu trúc thư mục

```text
radar-fall-detection/
├── README.md                       Tài liệu tổng quan dự án
├── ai/                             Phân hệ xử lý dữ liệu, huấn luyện và đánh giá mô hình
│   ├── README.md                   Tài liệu kỹ thuật phân hệ AI
│   ├── requirements.txt            Thư viện Python cho môi trường phát triển/GPU
│   ├── src/                        Thu dữ liệu, DSP, PBC, tiền xử lý ảnh và báo cáo phiên thu
│   ├── notebooks/                  Notebook đánh giá (model_eval, postprocessing_eval) và scripts/
│   ├── data/                       Dữ liệu thô (.h5), dữ liệu đã xử lý (trials.csv, windows.csv, .npy)
│   └── outputs/                    Checkpoint, log huấn luyện và kết quả replay hậu xử lý
├── raspberry_pi/                   Phân hệ triển khai thời gian thực trên Raspberry Pi
│   ├── README.md                   Tài liệu kỹ thuật phân hệ Raspberry Pi và IoT
│   ├── requirements.txt            Thư viện Python cho Raspberry Pi OS 64-bit
│   ├── src/                        Runtime 3 core: sensor/, model/, alert/, tools/, config.py, main.py
│   ├── models/                     Checkpoint triển khai (.pt) và policy JSON đi kèm
│   ├── recordings/                 Nhãn thực tế (labels.json) và bản ghi phiên chạy thử
│   ├── deploy/                     Mẫu systemd service và file biến môi trường
│   └── tests/                      Unit test hồi quy cho runtime và IoT
├── mobile_app/                     Phân hệ ứng dụng giám sát di động
│   ├── README.md                   Tài liệu kỹ thuật phân hệ Mobile App
│   └── FallDetectApp/              Mã nguồn React Native, tài liệu giao thức (docs/) và test Jest
└── docs/                           Ghi chú làm việc nội bộ
```

## Kiểm thử tổng thể

Chạy kiểm thử tự động từ thư mục gốc repository (không yêu cầu phần cứng radar, GPIO hoặc modem SIM):

```bash
# 1. Unit test runtime và IoT phía Raspberry Pi (dùng backend giả và MQTT TCP loopback)
python -m unittest discover -s raspberry_pi/tests -v

# 2. Replay kiểm chứng độ khớp DSP giữa ai/ và raspberry_pi/ (yêu cầu dữ liệu trong ai/data/)
python -m raspberry_pi.src.tools.replay --all
```

Kiểm thử ứng dụng React Native (chạy tại `mobile_app/FallDetectApp/`, yêu cầu Node.js `>= 22.11.0`):

```bash
npm test
npm run lint
```

## Quy ước Git và giới hạn hiện tại

- **Đồng bộ DSP và model:** Các hàm DSP trong [ai/src/signal_processing.py](ai/src/signal_processing.py) phải khớp về mặt toán học với [raspberry_pi/src/sensor/dsp.py](raspberry_pi/src/sensor/dsp.py) và [raspberry_pi/src/model/spectrogram.py](raspberry_pi/src/model/spectrogram.py). Khi sửa bất kỳ bước tiền xử lý nào, cần cập nhật cả hai phía và xác nhận lại bằng `python -m raspberry_pi.src.tools.replay --all`. Khi cập nhật model triển khai trên Pi, luôn giữ cặp file `.pt` và `.policy.json` đi kèm.
- **Tệp bỏ qua trong `.gitignore`:** Repository không theo dõi cache notebook, hình ảnh PNG báo cáo sinh lại, `ai/data/processed_final/`, `ai/data/processed_live*/`, bản ghi chưa gán nhãn (`thu1`–`thu5`), `_training_windows/`, mã nguồn đối chiếu cũ `raspberry_pi/code_IOT/`, `raspberry_pi/outputs/`, file cấu hình cá nhân (`.env`, khóa bí mật, `CLAUDE.md`, `AGENTS.md`). Không dùng `git add -f` để đưa cache hoặc khóa riêng lên Git.
- **Giới hạn hiện tại:** Các chỉ số đánh giá chính trong `ai/` được tính trên tập dữ liệu nghiên cứu ngắn hạn gồm 3 người qua 7 phiên thu (`679 trial / 4392 window`, trong đó 3202 window `selected=1`, đánh giá offline bằng 5-fold CV theo trial). Bản checkpoint triển khai `mobilenet_v2_radar_final.pt` (`0.6 / K=3 / cooldown=3.0 s`) đã vượt qua các bài kiểm thử phần mềm và replay offline, nhưng độ ổn định chạy liên tục dài ngày và tỷ lệ báo nhầm theo giờ trên phần cứng Raspberry Pi, XM125 và SIM A7680C thật vẫn cần được nghiệm thu trực tiếp ngoài thực địa.
