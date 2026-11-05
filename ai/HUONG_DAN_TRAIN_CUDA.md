# Train trên PC Windows với NVIDIA GeForce RTX 3050

Thực hiện trong PowerShell tại **thư mục gốc repository**, nơi chứa `ai/`, `raspberry_pi/` và `mobile_app/`. Dùng Python **3.12 64-bit** như máy tạo dữ liệu.

## 1. Tải code và dataset

Nếu đã có repository:

```powershell
git pull --ff-only origin main
```

Nếu máy chưa có repository:

```powershell
git clone https://github.com/dacloc203/radar-fall-detection.git
cd radar-fall-detection
```

Git chứa metadata và toàn bộ **3.120 ảnh đầu vào `.npy`** của dataset 5 người, cửa sổ 6,4 giây, stride 1 giây. Snapshot bàn giao hiện tại có **520 trial / 2.588 window được chọn** (1.010 fall / 1.578 non-fall), sau các lựa chọn tay hiện tại. Một số trial vẫn mang cờ cần duyệt; đây là bản người tạo dữ liệu đã yêu cầu chuyển sang PC train, không phải xác nhận rằng mọi đề xuất tự động đã được duyệt.

PNG, phổ `FULLTRIAL`, log tạm và bản lưu `processed_05s` không đi kèm bản tải train. Chúng không cần cho `train_model.py`. Các đường dẫn ảnh train trong `windows.csv` là đường dẫn tương đối, dùng được trên PC khác.

Để dùng đúng snapshot đã bàn giao, bắt đầu train trực tiếp từ `processed`, không chạy lại bước tạo ảnh hoặc chọn window trên PC này. Các lệnh dựng lại dữ liệu nằm trong `HUONG_DAN_TAO_DATASET.md` khi cần tạo một phiên bản dataset mới.

## 2. Tạo môi trường Python

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Nếu PowerShell không cho activate, có thể thay `python` trong các lệnh bên dưới bằng `.\.venv\Scripts\python.exe`, không cần đổi execution policy.

## 3. Cài driver và PyTorch CUDA

Kiểm tra driver NVIDIA:

```powershell
nvidia-smi
```

Cài PyTorch 2.14.0 và torchvision 0.29.0 bản **CUDA 12.6**, cùng phiên bản thư viện với máy tạo dữ liệu:

```powershell
python -m pip install torch==2.14.0 torchvision==0.29.0 --index-url https://download.pytorch.org/whl/cu126
python -m pip install -r ai/requirements-train.txt
```

Cặp phiên bản và wheel CUDA theo [hướng dẫn chính thức của PyTorch, mục v2.14.0](https://pytorch.org/get-started/previous-versions/#v2140). Driver NVIDIA phải tương thích; nếu CUDA không hoạt động, kiểm tra/cập nhật driver rồi chạy lại bước kiểm tra bên dưới. Xem thêm [cách kiểm tra CUDA của PyTorch](https://pytorch.org/get-started/locally/).

`requirements-train.txt` chứa các thư viện cho train, không cài lại torch CPU và không yêu cầu thư viện giao tiếp radar. Nếu môi trường đang có torch bản CPU cùng phiên bản và pip báo đã cài sẵn, dùng thêm `--force-reinstall` với lệnh cài torch ở trên.

## 4. Kiểm tra GPU thực sự thực thi được phép tính

```powershell
python -c "import torch; print('PyTorch:', torch.__version__, '| CUDA:', torch.version.cuda); assert torch.cuda.is_available(), 'CUDA chua kha dung'; print('GPU:', torch.cuda.get_device_name(0)); x=torch.randn(32,32,device='cuda'); print('CUDA tensor:', (x @ x).device)"
```

Kết quả cần hiện tên **RTX 3050** và `CUDA tensor: cuda:0`. Nếu lệnh báo lỗi, xử lý môi trường trước khi train.

## 5. Kiểm tra bảng chia rồi bắt đầu train

Chỉ tạo bảng LOSO, chưa huấn luyện:

```powershell
python ai/notebooks/train_model.py --processed ai/data/processed --split loso --split-only --out-name loso_1s_p5 --device cuda
```

Train baseline và RadarSpecAugment trên 5 fold:

```powershell
python ai/notebooks/train_model.py --processed ai/data/processed --split loso --experiments baseline radar_specaug --out-name loso_1s_p5 --device cuda
```

Đầu log phải hiện `Thiết bị: cuda` và tên GPU. `--device cuda` sẽ báo lỗi nếu không nhận GPU, thay vì chuyển sang CPU. Mặc định batch size 32, tối đa 40 epoch, patience 8, chạy một seed; các lựa chọn huấn luyện khác giữ nguyên như máy tạo dữ liệu.

Kết quả ghi vào `ai/outputs/logs/loso_1s_p5/`. Checkpoint từng fold ghi vào `ai/outputs/checkpoints/loso_1s_p5/` (đang được Git bỏ qua). Lần đầu train cần mạng để torchvision tải trọng số ImageNet MobileNetV2, nếu chưa có trong cache.

Lệnh có thể bỏ qua cấu hình đã có file metrics hoàn chỉnh. Đây không phải cơ chế tiếp tục từ epoch đang dở: nếu bị ngắt giữa một cấu hình, cấu hình đó sẽ chạy lại. Dùng tên `--out-name` khác khi muốn một lần thử độc lập.

## 6. Xem kết quả

Nếu muốn chạy notebook trên PC này:

```powershell
python -m pip install jupyterlab==4.4.9 ipykernel==6.30.1
python -m jupyterlab
```

Mở `ai/notebooks/review_model.ipynb`, đặt `DATASET = 'processed'`, `OUT = 'loso_1s_p5'`, `SEED = None`. Notebook dùng checkpoint fold để xem Grad-CAM. GPU không bảo đảm cho kết quả số giống hệt CPU; dùng cùng cách chia và seed để so sánh có kiểm soát.
