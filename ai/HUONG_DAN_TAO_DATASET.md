# Tạo dataset 5 người với stride 1 giây

Cửa sổ vẫn dài **6,4 giây** (64 frame ở 10 Hz). Chỉ đổi bước trượt khi tạo dataset thành **1 giây** (10 frame). Raspberry Pi vẫn tạo ảnh suy luận mỗi **0,5 giây**.

Chạy các lệnh PowerShell bên dưới từ thư mục gốc project:

```powershell
cd D:\Project\capstone_project
```

## 1. Giữ lại bộ dữ liệu 0,5 giây

Đã đổi tên `ai/data/processed` cũ thành `ai/data/processed_05s`. Bản lưu này chứa **4 người, 419 trial, 5.028 window**, chưa có person_5. Không chạy đổi tên lần nữa và không xóa thư mục này.

`processed` mới dùng để tạo dataset 1 giây của cả 5 người. Các file `exclude.csv` đã được sao chép nguyên vẹn. Các file `window_overrides.csv` đã được chuyển theo **thời điểm bắt đầu**, không dùng lại nguyên số thứ tự window cũ:

- 0,5 giây: window `6;7;8;9;10` bắt đầu tại `3;3,5;4;4,5;5` giây.
- 1 giây: giữ các mốc `3;4;5` giây, tương ứng window `3;4;5`.
- Dòng override rỗng vẫn rỗng, giữ quyết định bỏ trial khỏi tập window được chọn.

Các lựa chọn tay phải phù hợp với stride của từng dataset. Không chép trực tiếp `window_overrides.csv` từ `processed_05s` sang `processed`.

## 2. Tạo ảnh cho cả 5 người

```powershell
python ai/src/image_preprocessing.py --persons 1 2 3 4 5 --stride-sec 1
```

Script đọc `.h5` và metadata từ `ai/data/raw`, áp dụng `exclude.csv`, rồi ghi vào `ai/data/processed`:

- `trials.csv`: danh sách trial dùng được.
- `windows.csv`: mọi window, có `window_id` và `start_frame`; chưa chọn window ngã.
- `dataset.json`: thông số cửa sổ, stride và số lượng dữ liệu.
- `person_N/<trial>/`: ảnh `.npy` và `.png`, cùng phổ toàn trial.

Dữ liệu hiện tại tạo **520 trial / 3.120 window**, mỗi trial có 6 window bắt đầu tại 0, 1, 2, 3, 4, 5 giây. Không thay đổi dữ liệu raw.

Nếu chạy lại, luôn dùng đủ `--persons 1 2 3 4 5`: chạy riêng một người sẽ ghi lại bảng tổng chỉ còn người đó.

## 3. Chọn window ngã và tạo ảnh duyệt

```powershell
python ai/src/window_selection.py --processed ai/data/processed --fig-dir ai/outputs/figures/window_selection_1s
```

Fall: chọn bằng PBC, sau đó áp dụng lựa chọn tay. Non-fall: chọn mọi window. `windows.csv` được bổ sung `selected`, `reason` và thời điểm sự kiện; ảnh đầu vào không được tạo lại.

Xem danh sách `DUYỆT TAY` ở cuối lệnh và ảnh trong `ai/outputs/figures/window_selection_1s/person_N/`. Chỉnh `ai/data/processed/person_N/window_overrides.csv` nếu cần, rồi chạy lại bước 3. Số window được chọn có thể thay đổi sau khi duyệt; không coi các đề xuất tự động là đã được xác nhận.

Nếu chỉ vừa sửa lựa chọn tay, có thể cập nhật CSV nhanh từ `ai/src` mà không tạo lại ảnh duyệt:

```powershell
python window_selection.py --processed ../data/processed --no-figures
```

Muốn cập nhật cả ảnh từ `ai/src`, dùng `--fig-dir ../outputs/figures/window_selection_1s`. Nếu một ảnh không lưu được, script cảnh báo và liệt kê ở cuối, nhưng vẫn hoàn tất `windows.csv`; ảnh lỗi có thể vẫn là bản cũ. Mỗi trial chỉ nên xuất hiện một dòng trong file override; nếu trùng, script cảnh báo và dùng dòng cuối.

Kết quả lần tạo ban đầu, trước khi duyệt bổ sung: **2.551 window được chọn** (973 fall / 1.578 non-fall), **18 trial cần duyệt tay**. Kết quả mới nhất sau mỗi lần sửa override nằm trong `ai/data/processed/window_selection.log` nếu lưu log khi chạy. Ở lần tạo ban đầu, hai trial fall không có window được chọn: một trial đã được bỏ bằng override rỗng, một trial person_5 không vượt ngưỡng PBC và nằm trong danh sách cần duyệt.

## 4. Kiểm tra ảnh dataset khớp DSP trên Pi

```powershell
python raspberry_pi/src/replay.py --all --processed ai/data/processed
```

Kỳ vọng: **520 trial, 3.120 window, sai lệch lớn nhất bằng 0**. Lệnh đọc stride từ dataset để so đúng từng ảnh; không đổi stride mặc định khi Pi chạy thực tế.

Có thể kiểm tra riêng bản lưu 0,5 giây:

```powershell
python raspberry_pi/src/replay.py --all --processed ai/data/processed_05s
```

## 5. Kiểm tra chia LOSO trước khi train

```powershell
python ai/notebooks/train_model.py --processed ai/data/processed --split loso --split-only --out-name loso_1s_p5
```

Lệnh này chỉ ghi `ai/outputs/logs/loso_1s_p5/split.csv`, không huấn luyện. Mỗi fold test một người; trong bốn người còn lại, lấy 20% trial làm validation. Tỉ lệ trial xấp xỉ 64% train / 16% val / 20% test.

Khi đã duyệt xong dữ liệu, bắt đầu huấn luyện bằng lệnh riêng:

```powershell
python ai/notebooks/train_model.py --processed ai/data/processed --split loso --experiments radar_specaug --out-name loso_1s_p5
```

Notebook `review_model.ipynb` đã đặt `DATASET = 'processed'`, `OUT = 'loso_1s_p5'`, `SEED = None` cho lệnh này. Kết quả `outputs/logs/loso` cũ là của bộ 4 người stride 0,5 giây, không ghép với metadata bộ mới. Các output đang lưu trong notebook cũng là kết quả cũ cho tới khi chạy lại.

Huấn luyện không tự chạy khi tạo dataset. Đánh giá luật báo động cho Pi stride 0,5 giây là bước riêng sau khi có checkpoint mới; không suy ra trực tiếp từ chuỗi dự đoán stride 1 giây.

## 6. Pull dataset sang PC CUDA để train

Dataset đầu vào `.npy`, metadata và các lựa chọn tay được đưa vào Git để PC khác pull về train trực tiếp. Xem [HUONG_DAN_TRAIN_CUDA.md](HUONG_DAN_TRAIN_CUDA.md) cho Windows và NVIDIA RTX 3050, gồm cài môi trường, kiểm tra GPU và lệnh `--device cuda`.
