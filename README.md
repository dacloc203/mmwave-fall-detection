# Radar fall detection

Dự án phát hiện ngã từ radar XM125/A121: thu dữ liệu I/Q, tạo spectrogram
micro-Doppler, huấn luyện MobileNetV2 và triển khai cảnh báo trên Raspberry Pi.
Ứng dụng React Native nhận trạng thái/cảnh báo qua MQTT.

| Thư mục | Nội dung |
|---|---|
| `ai/src/` | Thu dữ liệu, tiền xử lý, chọn window và báo cáo chất lượng |
| `ai/notebooks/` | Notebook đánh giá model và chọn policy trên validation |
| `ai/notebooks/scripts/` | Script huấn luyện và các hàm dùng chung của notebook |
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
`window_selection.py` → `train_model.py`. Chạy các script từ repository root,
ví dụ `python ai/src/image_preprocessing.py` hoặc `python ai/notebooks/scripts/train_model.py --help`.
Tiền xử lý/chọn window sẽ cập nhật dataset; chỉ chạy khi chủ động thêm hoặc duyệt dữ liệu.

- [model_eval.ipynb](ai/notebooks/model_eval.ipynb) tổng hợp cả ba seed của
  `loso_p7_full` và `cv_p7_full` từ xác suất đã lưu. Phần replay chi tiết vẽ
  train/validation loss, tính ROC-AUC và PR-AUC, rồi báo cáo ma trận nhầm lẫn theo window.
- [postprocessing_eval.ipynb](ai/notebooks/postprocessing_eval.ipynb) trình bày
  từng bước chọn `threshold` và `consecutive`. Mỗi fold suy ra các cặp ứng viên
  từ xác suất và độ dài chuỗi validation, chọn theo F1 rồi khóa cặp trước khi chấm test.
  Chỉ số cảnh báo tính theo trial với thời lượng thu đầy đủ.
  Hai notebook dùng chung kết quả replay tại
  `ai/outputs/postprocessing/loso_p7_full_radar_specaug_s1_f1/`.
- Chạy notebook từ repository root hoặc `ai/notebooks/`. Hai script
  `postprocessing.py` và `deployment_eval.py` trong `ai/notebooks/scripts/`
  dùng chung code policy/DSP của Pi.

Các chỉ số báo động trong `summary*.json` mới dùng policy tối ưu F1 trên validation
của từng fold. Mục `alarm_policy` ghi các cặp đã chọn. Notebook tính lại từ xác suất
validation và test, kể cả với các summary được tạo trước thay đổi này.
Dùng `--out-name` mới nếu đổi split của một bộ kết quả, kể cả khi dùng `--overwrite`.

Cấu hình `radar_specaug` áp dụng `time shift` tối đa 0,5 s, `frequency disturbance`
và `frequency shift` trong lúc train. Khoảng dịch thời gian của mẫu `fall` dựa trên
mốc PBC để giữ trọn đoạn ngã trong window. Checkpoint lưu các tham số trong
`augmentation_policy`.

Window dài 6.4 s. Fall thu 12 s và dùng stride 1 s. Sau khi chọn hoạt động
non-fall, chọn thời lượng thu 12, 30 hoặc 60 s. Bước tiền xử lý mặc định dùng
stride 1 s cho non-fall 12 s và stride 3.2 s cho non-fall 30/60 s.
Việc đổi dataset cần train/đánh giá lại, không ghép log cũ với metadata mới.

### Train LOSO 6 người trên CUDA

Trên máy NVIDIA, dùng môi trường Python 3.12 riêng và cài bản PyTorch CUDA phù hợp
với GPU và driver. Ví dụ với bản CUDA 12.6. [Các bộ cài PyTorch 2.14](https://pytorch.org/get-started/previous-versions/#v2140)

```bash
python -m pip install torch==2.14.0 torchvision==0.29.0 --index-url https://download.pytorch.org/whl/cu126
python -m pip install -r ai/requirements.txt
python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0), torch.version.cuda)"
```

Sau khi pull, chạy từ repository root. Dataset đã có `windows.csv` và các ảnh `.npy`
đầu vào. Lần đầu train, TorchVision tải trọng số ImageNet nếu cache chưa có.

```bash
python ai/notebooks/scripts/train_model.py --device cuda --split loso --unfreeze-last 19 --out-name loso_p6_full --seeds 0
```

Lệnh này tạo split mới với 6 fold và chạy cả `baseline` lẫn `radar_specaug`.
`--device cuda` yêu cầu PyTorch nhận GPU trước khi bắt đầu.

## Raspberry Pi

Từ thư mục `raspberry_pi/`, cài `requirements.txt` rồi chạy:

```bash
python -m src.main --radar --port /dev/ttyUSB0 --multiprocess --gpio --leds --mqtt
```

Model mặc định là `models/mobilenet_v2_radar_final.pt` cùng `.policy.json`.
Với checkpoint mới từ `--final`, cần policy chọn trên validation ở đúng nhịp Pi
hoặc truyền cặp đã chọn qua `--threshold` và `--consecutive` khi replay.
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
