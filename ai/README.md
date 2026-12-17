[← Quay lại README tổng](../README.md) | [Raspberry Pi Runtime](../raspberry_pi/README.md) | [Mobile App](../mobile_app/README.md)

# Phân hệ AI Xử lý tín hiệu và huấn luyện mô hình

Phân hệ `ai/` chịu trách nhiệm thu thập dữ liệu I/Q từ cảm biến radar XM125, chuyển đổi tín hiệu thành ảnh spectrogram micro-Doppler, chọn cửa sổ huấn luyện, huấn luyện mạng MobileNetV2 với kỹ thuật tăng cường dữ liệu `RadarSpecAugment`, đánh giá chéo 5-fold theo trial (CV), và xác định bộ tham số hậu xử lý phục vụ triển khai trên Raspberry Pi.

## Mục lục

- [Tổng quan và cấu trúc thư mục](#tổng-quan-và-cấu-trúc-thư-mục)
- [Cấu hình radar và xử lý tín hiệu](#cấu-hình-radar-và-xử-lý-tín-hiệu)
- [Cài đặt môi trường](#cài-đặt-môi-trường)
- [Quy trình xử lý dữ liệu và huấn luyện](#quy-trình-xử-lý-dữ-liệu-và-huấn-luyện)
- [Đánh giá và hậu xử lý](#đánh-giá-và-hậu-xử-lý)

## Tổng quan và cấu trúc thư mục

```text
ai/
├── README.md
├── requirements.txt                Danh sách thư viện Python cho PC/GPU
├── src/
│   ├── data_acquisition.py         Thu dữ liệu I/Q từ XM125 qua UART -> .h5 + metadata.csv
│   ├── recording_policy.py         Quy định thời lượng thu (12/30/60 s) và bước cắt non-fall dài (3.2 s)
│   ├── signal_processing.py        Thư viện DSP cốt lõi: DC removal -> FFT 64 -> cộng 3 bin -> dB -> 224×224
│   ├── pbc.py                      Thuật toán Power Burst Curve (PBC) chọn cửa sổ chứa cú ngã
│   ├── image_preprocessing.py      Bước 1: chuyển .h5 thành ảnh/mảng .npy và tạo trials.csv, windows.csv
│   ├── window_selection.py         Bước 2: lọc cửa sổ theo PBC + override tay -> cập nhật cột selected
│   └── session_report.py           Tạo báo cáo chất lượng phiên thu dữ liệu
├── notebooks/
│   ├── model_eval.ipynb            Đánh giá CNN ở mức cửa sổ trên 5-fold CV (Ablation, ROC/PR, Confusion Matrix, phân tích lỗi theo động tác)
│   ├── postprocessing_eval.ipynb   Đánh giá luật cảnh báo mức trial ở bước trượt 0.5 s của Pi
│   └── scripts/
│       ├── train_model.py          Huấn luyện MobileNetV2 (CV / LOSO / --final)
│       ├── splits.py               Tạo và kiểm tra bảng chia tập dữ liệu train/val/test
│       ├── spectrogram_dataset.py  PyTorch Dataset đọc windows.csv và chuẩn hóa ImageNet
│       ├── radar_augmentation.py   RadarSpecAugment (time shift, frequency disturbance, frequency shift)
│       ├── postprocessing.py       Tìm cặp threshold/consecutive trên tập validation và chấm trial
│       ├── deployment_eval.py      Replay ở nhịp 0.5 s sử dụng DSP/policy của raspberry_pi/
│       └── build_live_dataset.py   Gộp tập chuẩn p1–p7 (3 người / 7 phiên thu) với cửa sổ thực tế xuất từ Pi
├── data/
│   ├── raw/                        Dữ liệu thô theo từng người (person_<id>/<trial>.h5 + metadata.csv)
│   └── processed/                  dataset.json, trials.csv, windows.csv, exclude.csv, window_overrides.csv
└── outputs/
    ├── checkpoints/                Checkpoint từng fold và model triển khai cuối
    ├── logs/                       split.csv, fold_metrics, histories, stream_probs, summary JSON
    └── postprocessing/             Kết quả replay hậu xử lý ở nhịp 0.5 s
```

Liên kết nhanh tới các tệp chính:
- Thư viện DSP: [src/signal_processing.py](src/signal_processing.py)
- Script huấn luyện: [notebooks/scripts/train_model.py](notebooks/scripts/train_model.py)
- Notebook đánh giá mô hình: [notebooks/model_eval.ipynb](notebooks/model_eval.ipynb)
- Notebook đánh giá hậu xử lý: [notebooks/postprocessing_eval.ipynb](notebooks/postprocessing_eval.ipynb)

## Cấu hình radar và xử lý tín hiệu

### Thông số cảm biến XM125 / A121

| Tham số | Giá trị | Lý do kỹ thuật |
|---|---|---|
| `start_point`, `step_length`, `num_points` | `400`, `240`, `3` | Ba điểm cự ly xấp xỉ 1.0 m, 1.6 m và 2.2 m; phù hợp băng thông UART 115200 baud (`3 × 64 × 4 B × 10 Hz = 7680 B/s ≈ 67%`) |
| `sweeps_per_frame` | `64` | Giữ 64 điểm FFT để bảo toàn độ phân giải vận tốc `0.108 m/s` (không giảm xuống 32 để đổi lấy thêm range point) |
| `sweep_rate` | `2800 Hz` | Tần số lấy mẫu theo sweep; xác định trục tần số Doppler tối đa `±1400 Hz` |
| `frame_rate` | `10 Hz` | Bước thời gian mỗi cột Doppler là 0.1 s |
| `profile`, `hwaas` | `PROFILE_5`, `32` | Tham số phát xung và trung bình phần cứng cố định giữa bước thu dữ liệu và runtime trên Pi |

Ở tần số sóng mang 60.5 GHz (`λ ≈ 5 mm`), độ lớn dịch tần Doppler tuân theo `|f_d| = 2|v| / λ`, tương ứng `1 m/s ≈ 400 Hz`. Với lấy mẫu I/Q phức ở `2800 Hz` và `N_FFT = 64`, phạm vi vận tốc là `±3.47 m/s` và độ rộng 1 bin là `43.75 Hz ≈ 0.108 m/s`. Về chiều dấu, tín hiệu I/Q của cảm biến Acconeer A121 có pha tăng theo khoảng cách `R`, nên phép biến đổi FFT chuẩn không đổi dấu (nhất quán với thuật toán vận tốc trong `acconeer.exptool.a121.algo.speed`) biểu diễn trực tiếp vận tốc hướng tâm `v = dR/dt`: vận tốc âm ứng với chuyển động tiến lại gần radar và vận tốc dương ứng với chuyển động đi ra xa. Quy ước này ngược dấu so với định nghĩa tần số Doppler truyền thống (`f_d = -(2/λ)·(dR/dt)`) thường dùng trong các tài liệu radar CW/FMCW, vì vậy khi đối tượng đứng quay mặt về phía radar, cú ngã về trước tạo vệt năng lượng chủ đạo ở nửa âm còn ngã ngửa ra sau nằm ở nửa dương. Do cùng một quy ước và phép biến đổi được duy trì đồng nhất giữa pha huấn luyện (`ai/`) và pha suy luận (`raspberry_pi/`), sự khác biệt chiều dấu này không ảnh hưởng đến hiệu năng phân loại của mô hình CNN.

### Chuỗi xử lý tín hiệu (DSP)

Mỗi frame I/Q kích thước `(64, 3)` đi qua chuỗi hàm trong [src/signal_processing.py](src/signal_processing.py):

1. **Khử DC (`remove_dc`):** Trừ trung bình theo trục sweep cho từng range bin để loại bỏ phản xạ từ vật thể tĩnh.
2. **Biến đổi Doppler (`fft_per_frame`):** Nhân cửa sổ Hamming, tính FFT 64 điểm theo trục sweep, `fftshift` và bình phương biên độ `|X|^2`.
3. **Cộng hợp cự ly (`aggregate_range`):** Cộng năng lượng trên cả 3 range bin để thu về 1 cột phổ Doppler 64 phần tử cho mỗi frame (0.1 s).
4. **Tạo cửa sổ ảnh (`window_to_image`):** Ghép 64 cột liên tiếp (6.4 s), lấy logarit decibel (`10 * log10(power + 1e-12)`), cắt ngưỡng phân vị 1%–99%, chuẩn hóa min-max từng cửa sổ về `[0, 1]`, lật dọc để vận tốc dương nằm ở phía trên, sau đó resize nội suy bicubic về `224×224` (float32).

### Chọn cửa sổ và chính sách dữ liệu

- **Thời lượng thu (`src/recording_policy.py`):** Phiên `fall` thu 12 s (bước cắt cửa sổ `1.0 s`); phiên `non-fall` thu 12 s (bước cắt `1.0 s`) hoặc 30 s / 60 s (bước cắt `3.2 s`).
- **Thuật toán PBC (`src/pbc.py`):** Tính tổng công suất ngoài vùng vận tốc sát 0 (`|v| <= 0.11 m/s`, bỏ ±1 bin quanh DC), làm mượt bằng trung bình trượt `w = 5` mẫu, đặt ngưỡng `min + 3% × (max - min)` và tìm đỉnh hoạt động trong 5 s sau tiếng bíp hiệu lệnh (`action_cue_sec`).
- **Gán nhãn `selected` (`src/window_selection.py`):** Đối với trial `fall`, chỉ các cửa sổ chứa trọn đoạn ngã theo PBC (hoặc chỉnh tay trong `window_overrides.csv`) được đánh dấu `selected = 1`; đối với trial `non-fall`, toàn bộ cửa sổ đều có `selected = 1`.
- **Quy ước định danh:** `trial_id` gốc chỉ duy nhất trong phạm vi một người, do đó toàn bộ pipeline huấn luyện sử dụng khóa ghép `p<person>_<trial>`. Thư mục `person_0` (thu theo quy trình cũ không có `action_cue_sec`) bị bỏ qua.

## Cài đặt môi trường

Sử dụng Python 3.12 trong môi trường ảo riêng:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
python -m pip install -r ai/requirements.txt
```

Trên máy có GPU NVIDIA (ví dụ CUDA 12.6), cài PyTorch hỗ trợ CUDA trước khi cài phần còn lại trong [requirements.txt](requirements.txt):

```bash
python -m pip install torch==2.14.0 torchvision==0.29.0 --index-url https://download.pytorch.org/whl/cu126
python -m pip install -r ai/requirements.txt
python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0), torch.version.cuda)"
```

## Quy trình xử lý dữ liệu và huấn luyện

Tất cả lệnh dưới đây chạy từ **thư mục gốc của repository**.

### Bước 1 Thu thập và tiền xử lý dữ liệu

Chỉ chạy bước tiền xử lý và chọn cửa sổ khi thêm dữ liệu thô mới hoặc thay đổi quy tắc chọn cửa sổ:

```bash
python ai/src/data_acquisition.py
python ai/src/session_report.py --person N
python ai/src/image_preprocessing.py
python ai/src/window_selection.py
```

### Bước 2 Huấn luyện đánh giá 5-fold CV

Cấu hình chuẩn sử dụng MobileNetV2 (khởi tạo trọng số ImageNet), hàm tối ưu AdamW (`lr=1e-4`, `weight_decay=1e-4`, `batch_size=32`, tối đa `40` epoch, early stopping `patience=8` trên 20% validation theo trial). Hai cấu hình so sánh là `baseline` (không augmentation) và `radar_specaug` (`RadarSpecAugment` trên lưới `64×64`: time shift tối đa 0.5 s giữ nguyên vùng ngã PBC, frequency disturbance và frequency shift).

```bash
# Đánh giá Cross-Validation 5 fold (3 người / 7 phiên thu, fine-tune toàn bộ 19 block MobileNetV2, 3 seed)
python ai/notebooks/scripts/train_model.py --device cuda --split cv --unfreeze-last 19 --out-name cv_5fold --seeds 0 1 2
```

Khi thay đổi cách chia dữ liệu hoặc cấu hình thử nghiệm, luôn truyền tên thư mục mới qua `--out-name` để không ghi đè log cũ.

### Bước 3 Huấn luyện model cuối và tích hợp dữ liệu thực tế từ Pi

Để huấn luyện mô hình triển khai trên toàn bộ tập dữ liệu chuẩn:

```bash
python ai/notebooks/scripts/train_model.py --device cuda --unfreeze-last 19 --final radar_specaug
```

Khi cần bổ sung các cửa sổ ngã và mẫu âm khó (hard negative) xuất từ các phiên chạy thật trên Raspberry Pi (`raspberry_pi/recordings/labels.json`), sử dụng [build_live_dataset.py](notebooks/scripts/build_live_dataset.py) để tạo bộ dữ liệu tách biệt (không làm thay đổi `ai/data/processed/`) và huấn luyện có trọng số mẫu:

```bash
python ai/notebooks/scripts/build_live_dataset.py --export --hard-stride 0.5 --fall-stride 1.0 --nonfall-stride 6.4 --out ai/data/processed_live_final
python ai/notebooks/scripts/train_model.py --device cuda --processed ai/data/processed_live_final --unfreeze-last 19 --final radar_specaug --live-weight 2.0 --final-name mobilenet_v2_radar_final.pt
```

Toàn bộ cửa sổ `_live_` được giữ trong tập train; tập validation (20%) chỉ tách từ dữ liệu chuẩn `p1`–`p7`.

## Đánh giá và hậu xử lý

- **Đánh giá mức cửa sổ ([notebooks/model_eval.ipynb](notebooks/model_eval.ipynb)):** Tổng hợp kết quả trên tập dữ liệu 3 người qua 7 phiên thu (`679 trial`, `3202 cửa sổ` có `selected=1`, tỷ lệ `31.2%` ngã) qua 3 seed `0, 1, 2` trên `cv_5fold`. Bao gồm kiểm tra hội tụ, bảng ablation `baseline` so với `radar_specaug` (Macro 5-fold và Pooled 3 seed), đường cong ROC/PR kèm độ lệch chuẩn ± 1 SD theo fold, bảng kết quả 5 fold và ma trận nhầm lẫn trên `seed 1`, phân tích lỗi theo từng nhóm `activity_type` và giới hạn. Kết quả thực nghiệm của `radar_specaug` tại ngưỡng `0.5` đạt Macro 5-fold `F1 = 0.9191 ± 0.0354`, `ROC-AUC = 0.9843 ± 0.0106`, `AP = 0.9716 ± 0.0169`; Pooled 3 seed `F1 = 0.9184 ± 0.0072`.
- **Replay và chọn luật hậu xử lý ([notebooks/postprocessing_eval.ipynb](notebooks/postprocessing_eval.ipynb)):** Kết hợp với [deployment_eval.py](notebooks/scripts/deployment_eval.py) để chạy replay toàn bộ trial `cv_5fold` ở đúng nhịp trượt `0.5 s` của Raspberry Pi (dùng chung code DSP và `EventAlarm` của `raspberry_pi/`). Mỗi fold khóa cặp tham số `(threshold, consecutive, cooldown_sec)` theo `trial_f1` trên tập validation rồi chấm điểm trên tập test (cache tại `ai/outputs/postprocessing/cv_5fold_radar_specaug_s1_f1/`). Trên `seed 1`, hậu xử lý `trial_f1` đạt `Event Recall = 0.8986` (`328/365`), `Event F1 = 0.9213`, giảm báo nhầm từ `52/314` (`81` lần) ở `0.5 / K=1` xuống `19/314` (`23` lần), độ trễ trung vị `2.6 s`.

Sau khi chọn được checkpoint và tệp `.policy.json`, sao chép cả hai tệp vào `raspberry_pi/models/` và cấu hình tại `raspberry_pi/src/config.py` theo hướng dẫn ở [phân hệ Raspberry Pi](../raspberry_pi/README.md).
