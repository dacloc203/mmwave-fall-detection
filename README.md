# Radar fall detection

Dự án phát hiện ngã từ radar XM125/A121: thu dữ liệu I/Q, tạo spectrogram
micro-Doppler, huấn luyện MobileNetV2 và triển khai cảnh báo trên Raspberry Pi.
Ứng dụng React Native nhận trạng thái/cảnh báo qua MQTT.

| Thư mục | Nội dung |
|---|---|
| `ai/src/` | Thu dữ liệu, tiền xử lý, chọn window và báo cáo chất lượng |
| `ai/notebooks/` | Train, xem các bộ model còn giữ và chọn policy trên validation |
| `ai/data/` | Dữ liệu radar, ảnh đầu vào và metadata/override |
| `ai/outputs/` | Checkpoint, log huấn luyện và kết quả đánh giá |
| `raspberry_pi/` | Runtime ba process, GPIO, MQTT và SIM; xem [hướng dẫn triển khai](raspberry_pi/README.md) |
| `mobile_app/FallDetectApp/` | Ứng dụng React Native |

## AI trên máy phát triển

Dùng Python 3.12 và cài dependencies trong môi trường riêng:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r ai/requirements.txt
```

Quy trình dữ liệu: `data_acquisition.py` → `image_preprocessing.py` →
`window_selection.py` → `train_model.py`. Chạy các script dữ liệu từ repository
root, ví dụ `python ai/src/image_preprocessing.py`. Tiền xử lý/chọn window sẽ cập
nhật dataset; chỉ chạy khi chủ động thêm hoặc duyệt dữ liệu.

- `review_model.ipynb`: đọc các cặp logs/checkpoints còn đầy đủ, so sánh CV/LOSO
  và baseline/RadarSpecAugment; mặc định xem `loso_p5_full`, seed 0.
- `postprocessing_eval.ipynb`: giữ nguyên CNN, replay ở stride 0.5 s và tìm
  63 tổ hợp threshold/consecutive/cooldown mỗi fold trên validation. Khóa policy
  trước khi chấm test. Kết quả fold không phải policy để xuất trực tiếp lên Pi.
- Chạy notebook từ repository root hoặc `ai/notebooks/`. Hai helper
  `postprocessing.py` và `deployment_eval.py` dùng chung code policy/DSP của Pi.

Code train hiện có thêm time shift trong RadarSpecAugment. Các checkpoint lịch sử
chưa lưu `augmentation_policy`; không dùng kết quả cũ để kết luận hiệu quả của
phép time shift mới. Checkpoint được train lại bằng code hiện tại sẽ lưu policy này.

Dataset hiện có dùng window 6.4 s, stride 1 s. Giao thức thu mới dùng fall 12 s và
non-fall liên tục 30 s; non-fall 30 s được cắt stride 3 s khi dùng chế độ tự chọn.
Việc đổi dataset cần train/đánh giá lại, không ghép log cũ với metadata mới.

## Raspberry Pi

Từ thư mục `raspberry_pi/`, cài `requirements.txt` rồi chạy:

```bash
python -m src.main --radar --port /dev/ttyUSB0 --multiprocess --gpio --leds --mqtt
```

Model mặc định là `models/mobilenet_v2_radar_final.pt` cùng `.policy.json`.
GPIO, MQTT và SMS/gọi SIM chỉ bật bằng các cờ tương ứng. Không có cờ phần cứng/mạng
thì replay chỉ dùng console. Runtime đã có heartbeat, cảnh báo QoS 1 và dự phòng
A7680C khi MQTT chưa xác nhận. Cấu trúc IoT, cách chạy và các bước **nghiệm thu
Pi thật còn chờ phần cứng** được ghi trong [README của Pi](raspberry_pi/README.md).

## Kiểm tra

```bash
python -m unittest discover -s raspberry_pi/tests -v
python -m raspberry_pi.src.tools.replay --all
```

Lệnh replay cần dữ liệu gốc và ảnh NPY trong `ai/data/`; không cần phần cứng.
Các test runtime gồm backend giả và MQTT TCP loopback bằng Paho thật; không xác
nhận GPIO/SMS/cuộc gọi thật. App có test giao thức không cần dependencies React
Native: chạy `npm run test:iot` trong `mobile_app/FallDetectApp/` với Node >=22.11.

## Nội dung đưa lên Git

Source, notebook, metadata, log và các dataset/checkpoint đã được theo dõi được
giữ lại để các máy có thể xem và tái lập kết quả. Vì vậy repository hiện còn lớn;
`.gitignore` không tự bỏ theo dõi những model/dữ liệu đã commit từ trước.

Cache, ảnh báo cáo mới sinh, bản ghi Pi, cấu hình cá nhân, `.env` và khóa riêng
được bỏ qua. Không thêm thủ công cache bằng `git add -f`. Giữ cả model final và
policy JSON đi kèm trong cùng commit khi cập nhật model triển khai.

Các kết quả hiện có là đánh giá nghiên cứu trên trial ngắn; chưa xác nhận độ ổn
định chạy dài hoặc tỷ lệ cảnh báo sai theo giờ trên Pi thực tế.
