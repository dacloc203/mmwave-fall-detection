# CLAUDE.md — ngữ cảnh cho các phiên Claude Code

File này được Claude Code tự đọc khi mở hội thoại mới trong `raspberry_pi/`.
Phần đầu là thông tin cố định của project; phần **Nhật ký** ghi lại thay đổi và kiểm tra của từng cuộc trò chuyện.

## Quy tắc cập nhật file này (Claude phải làm)

- Cuối mỗi cuộc trò chuyện có sửa code, chạy kiểm tra, hoặc chốt một quyết định: **thêm một mục mới vào đầu phần Nhật ký** (mới nhất ở trên), ghi ngày tuyệt đối (YYYY-MM-DD).
- Mỗi mục gồm: yêu cầu của người dùng, file đã sửa, kiểm tra đã chạy + kết quả thật (đạt/lỗi), việc còn dở hoặc chưa kiểm chứng.
- Chỉ ghi điều đã xảy ra thật; chưa test trên phần cứng thật thì ghi rõ "chưa thử".
- Nếu thông tin ở phần cố định (lệnh chạy, cấu hình, quy ước) thay đổi thì sửa luôn phần đó, không chỉ ghi vào nhật ký.
- Giữ ngắn gọn: mỗi mục khoảng 5–15 dòng. Trả lời bằng tiếng Việt.

## Tổng quan project

Phát hiện té ngã bằng radar Acconeer **XM125** (A121) + model **MobileNetV2** trên Raspberry Pi 4 (Pi OS 64-bit, Python 3.13, venv `raspberry_pi/.venv`). Repo gốc: `/home/pi/Desktop/radar-fall-detection`.

Runtime duy nhất là **`src/`** (từ 2026-11-29). Chỉ chạy MỘT chương trình điều khiển GPIO cùng lúc.

| Thư mục | Vai trò |
|---|---|
| `src/` | **Runtime đang dùng**, 3 process ghim core. Điểm vào `python -m src.main`; cấu hình tập trung `src/config.py`. Tài liệu: `README.md` |
| `src/sensor/` | Core 0: XM125 (`xm125.py`), DSP cột Doppler, `Recorder` ghi frame thô |
| `src/model/` | Core 1: spectrogram 6.4 s, MobileNetV2, policy |
| `src/alert/` | Core 2: `manager.py` (dispatcher) + thread actuator `gpio.py` (relay BCM24, nút BCM16, PWR_EN_SIM BCM23) + thread network `network.py` (→ `wifi_monitor.py`, `mqtt/{client,bridge_ack,alert_delivery}.py`, `sim/{modem,internet,sms_network,sms_alert}.py`); `keyboard.py` đọc ở main process |
| `src/tools/` | plot_recording, replay, hardware_check, `setup_sim_ppp.py`, `setup_wifi_probe.py`, `export_windows.py` (xuất cửa sổ có nhãn từ `recordings/labels.json` → `recordings/_training_windows/`) |
| `code_IOT/` | **Chỉ để đối chiếu trên máy**, không dùng nữa; đã `git rm --cached` + `.gitignore` (không lên GitHub) |
| `models/` | Checkpoint `.pt` (+ `.policy.json` cho model `_final`) |
| `recordings/` | Bản ghi radar: `<tên>/<tên>.npy` (frame I/Q `(N,64,3)` complex64), `.csv`, `.png`, `.json`. **Có thêm `<tên>_perf.csv` + `<tên>_events.csv` (hiệu năng giữa các core, `src/perf.py`, từ 2026-12-10). `recordings/labels.json` = nhãn thật (ngã/không ngã, thời điểm ngã, báo nhầm) — cập nhật mỗi khi người dùng mô tả một lần test** |
| `deploy/` | Mẫu systemd `radar-fall.service` (`python -m src.main --port ...`) + `radar-fall.env.example` |
| `tests/` | Test của `src/` |

## Lệnh thường dùng (chạy từ `raspberry_pi/`)

```bash
source .venv/bin/activate
python -m src.main --keyboard              # chạy thật; q+Enter thoát (lưu bản ghi), s = tắt còi/ACK, r = Wi-Fi thật
python -m src.main --keyboard --mock       # radar giả của exptool, không cần XM125
python -m src.main --console --mock        # không mở GPIO/MQTT/SIM (thử an toàn)
python -m src.main --record thu6 / --no-record
python -m src.main <tên> --multiprocess    # phát lại bản ghi
python -m src.tools.plot_recording <tên>   # vẽ lại png của bản ghi
cd .. && raspberry_pi/.venv/bin/python -m unittest discover -s raspberry_pi/tests   # test src (~9 s, 91 test)
```

## Cấu hình hiện tại (`src/config.py`)

- `SIMULATION_MODE = False` → radar + model thật; phím `f`/`w` bị khóa, `q`/`s`/`r` dùng được (cần `--keyboard`). `True` → chỉ core 2, ngã bằng `f`, relay/MQTT/SIM vẫn THẬT.
- `SIM_MODE = "internet"`, `SIM_ALERT_ENABLED = False`; `DEVICE_ID` mặc định `pi-01`; broker `15.134.228.181:1883` (env `MQTT_HOST`).
- GPIO BCM: `RELAY_PIN=24`, `BUTTON_PIN=16`, `PWR_EN_SIM=23`, LED chưa nối (`None`).
- `RADAR_PORT=/dev/ttyUSB0`, `MODEL_PATH="models/mobilenet_v2_radar_final.pt"` (đổi tên từ `live_v3` ngày 2026-12-15, thay thế bản `_final` cũ `unfreeze_last=4`; giữ `mobilenet_v2_radar.pt` làm backup gốc), `FALL_THRESHOLD=0.6`, `CONFIRM_WINDOWS=3`, `COOLDOWN_SECONDS=10.0` (từ 2026-12-11, ghi đè mức `3.0` trong `.policy.json`), `PRE_ALARM_SECONDS=10.0`.
- `HEARTBEAT_SECONDS=5`, `MQTT_ACK_TIMEOUT=10` (chỉ log, không tự SMS), `RECORD_ENABLED=True`, `RADAR_RETRY_SECONDS=5` (mất radar: thử lại mãi).

## Quy ước quan trọng

- Mỗi chức năng nằm đúng core: radar/DSP ở `sensor/`, model ở `model/`, mọi thứ IoT ở `alert/`.
- Chỉ thread actuator (`gpio.py`) mở/ghi GPIO, kể cả PWR_EN_SIM; thread network chỉ gửi lệnh `sim_power_on/off`. Chỉ `AlertManager` đổi trạng thái. Khi dừng: tắt còi → đóng network (dừng PPP/SMS) → đóng actuator (hạ PWR_EN_SIM).
- Stdin chỉ có ở main process: bàn phím gửi lệnh sang core 2 qua `control_q`.
- Cấu hình radar (`RADAR_SENSOR`, `RADAR_PROFILE`, `RADAR_PRF`) và quy ước dấu vận tốc A121 (`v = dR/dt`: âm = tiến lại gần, dương = ra xa, ngược dấu Doppler CW/FMCW cổ điển) phải giữ đồng nhất tuyệt đối với `ai/` lúc thu và huấn luyện.
- Radar và modem SIM không được dùng chung cổng UART.
- Bản ghi trong `recordings/` không được ghi đè (trùng tên → báo lỗi).
- Chỉ commit khi người dùng yêu cầu.
- Commit/PR **không** thêm `Co-Authored-By: Claude` hay dòng ghi công Claude nào: chỉ tên tài khoản người dùng (yêu cầu 2026-12-08).

---

## Nhật ký các cuộc trò chuyện

### 2026-12-17 — Tinh gọn, sắp xếp lại trình tự và chuẩn hóa nhãn tiếng Anh trong `ai/notebooks/model_eval.ipynb`

**Yêu cầu:** Cắt bỏ phần thừa, văn bản dài dòng và các cell không thuộc trọng tâm đánh giá mô hình trong `ai/notebooks/model_eval.ipynb`, sắp xếp lại theo đúng trình tự (có minh họa biến thể `RadarSpecAugment` và `Grad-CAM++`); đổi tên mức mở khóa thành `full`, hai chế độ thành `baseline` và `radar_specaug`, dùng từ `threshold`, và rút gọn toàn bộ chú thích trong ảnh sang tiếng Anh.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: rút gọn từ `26` xuống còn `17` cell (`8` markdown + `9` code) theo 7 mục tuần tự: (1) `RadarSpecAugment` `2 × 4` (ảnh gốc, 3 phép đơn lẻ trên mẫu `person_6/fall_standing_forward_006_spec_0004.npy` có `fall_time_shift_bounds = (-9, 20)` và 4 biến thể kết hợp ngẫu nhiên), (2) hội tụ, (3) ablation `u0/u5/u8/full × baseline/radar_specaug`, (4) ROC & PR, (5) chi tiết 5 fold & ma trận nhầm lẫn, (6) lỗi theo động tác, (7) Grad-CAM++ (`917` cửa sổ `TP` + 4 ca CV + 4 bản ghi Pi kiểm chứng học tắt). Chuẩn hóa toàn bộ thuật ngữ `full`, `baseline`, `radar_specaug`, `threshold` và nhãn `Fig 1`–`Fig 8` sang tiếng Anh ngắn gọn; loại bỏ mục tường thuật KLTN, cell trùng ma trận nhầm lẫn, các bảng/hình lặp và cell xuất hình Chương 3 (`dataset_10actions`, `dsp_stages`, `pbc_demo`); bỏ `fig.savefig` để không ghi đè PNG báo cáo.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Chạy `python -m nbconvert --to notebook --execute --inplace ai/notebooks/model_eval.ipynb` đạt mã thoát `0` (`2m32s`); kiểm tra tự động xác nhận `17` cell, `execution_count` `1..9`, `0` lỗi, không sót `Full`/`RadarSpecAug`/`ngưỡng` và không ghi đè `ai/outputs/figures/*.png`; kiểm tra trực quan ảnh xem trước `Fig 2`, `Fig 4`, `Fig 7`, `Fig 8` xác nhận chữ rõ, không chồng chéo. Chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push Git.

### 2026-12-17 — Đồng bộ `docs/REFERENCES.md` theo 29 nguồn thực tế của báo cáo

**Yêu cầu:** Rà soát bản PDF/DOCX mới nhất (`89` trang), phân tích khả năng viết bài báo khoa học trẻ IUH, làm rõ việc chỉ giữ trích dẫn Grad-CAM++ cho phần phân tích *shortcut learning* và cập nhật `docs/REFERENCES.md` kèm mô tả ngắn vai trò từng tài liệu trong đồ án.
**Thay đổi:**
- `docs/REFERENCES.md`: rút gọn từ `31` xuống đúng `29` nguồn khớp 1-1 với `de-cuong-kltn.docx` (gỡ `geirhos2020shortcut` và `ti2010uart`), cập nhật siêu dữ liệu xuất bản (`CVPR 2018` cho `sandler2018mobilenetv2`, `WACV 2018` cho `chattopadhyay2018gradcampp`, tên *Tạp chí Khoa học Đại học Khánh Hòa* cho `binh2025microdoppler`, liên kết Mouser cho `acconeer2023xm125ds`), bổ sung số thứ tự `[1]`–`[29]`, cột `Mục dùng` và dòng `Áp dụng trong dự án` cho đủ cả `29` mục.
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Quét trực tiếp `docs/de-cuong-kltn.docx` và `docs/de-cuong-kltn.pdf` đối chiếu đủ `29/29` nguồn; chạy script Python kiểm chứng `docs/REFERENCES.md` đạt `29/29` bảng tra cứu nhanh, mục chi tiết, khối BibTeX và dòng vai trò khớp 1-1 (`0` khóa cũ sót, `0` đường dẫn cục bộ). Không sửa `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng cân nhắc diễn đạt lại cụm *"học tắt (shortcut learning)"* ở mục `4.2.2` (hoặc giữ thêm nguồn Geirhos 2020 nếu giữ nguyên thuật ngữ) và sửa `2` lỗi chính tả/dấu câu nhỏ đã chỉ ra trong PDF trước khi nộp.

### 2026-12-16 — Chuẩn hóa 4 hình báo cáo về nhãn tối giản `(a)–(d)` và Việt hóa ảnh PBC

**Yêu cầu:** Rà soát và tinh gọn bản `.docx` (Mục 3.1.2, 3.3.1, 3.3.2, 3.4.3–3.4.4), đồng thời chuẩn hóa 4 hình (`spectrogram_norm_demo.png`, `radarspecaugment_demo.png`, `dsp_doppler_opt2_2d_ablation.png` và hình PBC) để trên đầu mỗi khung con chỉ còn nhãn `(a)`, `(b)`, `(c)`, `(d)`.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: cập nhật cell `radarspecaug_code`, `dsp_stages_code` (bổ sung `dsp_doppler_opt2_2d_ablation.png`, bỏ chữ trên mũi tên ở `spectrogram_norm_demo.png`), thêm cặp cell `pbc_demo_md`/`pbc_demo_code` cho `person_6/fall_standing_backward_009.h5` và nhúng lại toàn bộ output PNG.
- `ai/outputs/figures/{radarspecaugment_demo,dsp_doppler_opt2_2d_ablation,spectrogram_norm_demo,pbc_selection_demo}.png`: xuất lại chuẩn 300 DPI với nhãn đầu khung chỉ `(a)–(d)`, tiếng Việt và dấu phẩy thập phân.
**Kiểm tra:** Thực thi trực tiếp cả 3 cell đạt `0` lỗi (`assert np.allclose` khớp `.h5`/`.npy` với `max_diff = 0.00e+00`, PBC khớp `selected = [2, 3, 4]`, `onset = 5,1 s`, `offset = 6,5 s`, `peak = 5,6 s`); kiểm tra trực quan toàn bộ 4 tệp PNG xác nhận không chồng/cắt chữ. Không sửa `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng cập nhật 4 ảnh mới vào Chương 3 trong Word.

### 2026-12-16 — Làm lại `spectrogram_norm_demo.png` theo sơ đồ 3 bước nối tiếp bằng mũi tên

**Yêu cầu:** Làm lại `spectrogram_norm_demo.png` thành 3 tấm vuông nối tiếp bằng mũi tên (`64 × 64` thô → `64 × 64` cắt phân vị & min-max → `224 × 224` nội suy bicubic, hai tấm đầu nhỏ hơn tấm cuối) và giải đáp cơ chế percentile clipping đối với CNN.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb` (cell `dsp_stages_code`): cập nhật phần Hình 3 sang sơ đồ 3 tấm vuông `1:1` nối tiếp bằng mũi tên (`figsize=(11.2, 4.2)`, dùng `normalize_window`), bỏ trục/thanh màu và chạy lại cập nhật output nhúng.
- `ai/outputs/figures/spectrogram_norm_demo.png`: xuất lại ảnh 300 DPI minh họa đủ 3 giai đoạn `(a)` phổ dB thô `64 × 64`, `(b)` cắt phân vị `1–99%` & min-max `[0, 1]` `64 × 64`, `(c)` nội suy bicubic `224 × 224`.
**Kiểm tra:** Chạy trực tiếp code cell `dsp_stages_code` đạt `0` lỗi (`assert np.allclose` giữa `.h5` và `.npy` đạt `max_diff = 0.00e+00`) và đối chiếu giá trị mẫu `fall_standing_forward_006_spec_0005` (`33,50–78,59 dB` thu gọn về `38,70–65,80 dB`, kéo giãn `1,66×`). Kiểm tra trực quan `spectrogram_norm_demo.png` đạt tỉ lệ vuông `1:1`, mũi tên/chữ cân đối, không cắt chữ. Không sửa mã nguồn runtime hay `.docx`, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng cập nhật ảnh `spectrogram_norm_demo.png` mới vào Mục 3.4.4 trong Word.

### 2026-12-16 — Tách cột phổ Doppler khỏi `dsp_dc_removal_demo.png` thành hình 3 bước (Hamming → FFT tuyến tính → dB)

**Yêu cầu:** Tách phần cột phổ Doppler ra khỏi `dsp_dc_removal_demo.png` thành một hình độc lập và thiết kế lại để nhìn thấy rõ 3 bước nhân cửa sổ Hamming, biến đổi FFT thang tuyến tính và chuyển thang logarit dB.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb` (cell `dsp_stages_md`, `dsp_stages_code`): tách phần xuất hình mục `3.4.3` thành 2 hình riêng và giữ nguyên hình mục `3.4.4`, đồng thời thực thi và nhúng sẵn cả 3 ảnh output vào notebook.
- `ai/outputs/figures/dsp_dc_removal_demo.png`: thu gọn thành `1 × 2` (`Biên độ Sparse IQ thô` → `Biên độ RMS sau khử DC`, đánh dấu mốc `t = 0,5 s` và `t = 3,2 s`).
- `ai/outputs/figures/dsp_doppler_stages_demo.png`: tạo mới `1 × 3` trên khung đỉnh ngã (`person_4/fall_standing_forward_006.h5`, `t = 3,2 s`): `(a)` nhân cửa sổ Hamming (bin `1,0 m`, trước/sau + `w[n]`), `(b)` phổ công suất FFT 64 điểm thang tuyến tính (đỉnh phụ `≤ 5,4%` bị ép sát đáy), `(c)` thang logarit dB (đối chiếu có/không Hamming và nền tĩnh `0,5 s`).
**Kiểm tra:** Chạy trực tiếp code cell `dsp_stages_code` đạt `0` lỗi (`assert np.allclose` giữa `.h5` và `.npy` đạt `max_diff = 0.00e+00`; biên `|x_dc[0]| = 301,7 -> 24,1`, `|x_dc[63]| = 667,3 -> 53,4`; tỷ số `max/median` tuyến tính `734,3×`; thung lũng `−1,19 m/s` giảm rò phổ `63,44 -> 44,22 dB`); kiểm tra trực quan cả 2 ảnh (`dsp_dc_removal_demo.png`, `dsp_doppler_stages_demo.png`) xác nhận không đè chữ/nhãn. Không sửa mã nguồn runtime hay `.docx`, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng cập nhật hai hình mới vào mục `3.4.3` trong Word.

### 2026-12-15 — Đổi tên `live_v3` → `final`, tạo `docs/CHECKLIST_KLTN.md`, chốt sửa Mục 1 và tái tạo Hình 4.4–4.5 tiếng Việt

**Yêu cầu:** Phân tích chi tiết nhận xét của GVHD trong `docs/DanhGia_Loc_Bao_KLTN.docx`, sửa lỗi mâu thuẫn giữa Mục 3.1 / Bảng 4.3 / Kết luận (Mục 1), giải trình số liệu Hình 4.3 & bảng 10 hành động (Mục 3–4), sửa Hình 4.4–4.5 (Mục 5) sang tiếng Việt chuẩn, đổi tên thống nhất `live_v3` → `final` trong toàn dự án, và tạo checklist theo dõi đánh giá của GVHD.
**Thay đổi:**
- Đổi tên checkpoint & policy: `raspberry_pi/models/mobilenet_v2_radar_live_v3.{pt,policy.json}` → `mobilenet_v2_radar_final.{pt,policy.json}` (thay bản `_final` cũ `unfreeze_last=4`); `ai/outputs/checkpoints/mobilenet_v2_radar_live_v3.pt` → `mobilenet_v2_radar_final.pt` (SHA256 `f3854a30...`).
- Cập nhật tham chiếu `final`: `raspberry_pi/src/config.py`, `README.md`, `ai/README.md`, `raspberry_pi/README.md`, `ai/notebooks/postprocessing_eval.ipynb`, `ai/notebooks/model_eval.ipynb` (cell `57f93986`, `c6e1480b`, `f82c4a73`), và mục cấu hình cố định trong `raspberry_pi/CLAUDE.md`.
- `ai/notebooks/model_eval.ipynb` & `ai/notebooks/postprocessing_eval.ipynb`: sửa cell `cefce037` và `policy-ablation` xuất `gradcam_cv5fold.png` và `postprocessing_tradeoff.png` (300 DPI, 100% tiếng Việt, dấu phẩy thập phân).
- `docs/CHECKLIST_KLTN.md`: tạo mới checklist theo dõi toàn bộ 8 mục lỗi kết quả, lỗi trình bày, phần lược bỏ và 4 đầu việc bắt buộc trích nguyên văn từ `DanhGia_Loc_Bao_KLTN.docx`.
**Kiểm tra:** Chạy `python -m unittest discover -s raspberry_pi/tests -v` đạt `106/106` test (`OK`, `8,342 s`); `resolve_runtime_settings` trên `mobilenet_v2_radar_final.pt` trả về `threshold=0.6`, `consecutive=3`, `cooldown_sec=3.0`; chạy lại `jupyter nbconvert --execute --inplace` cho `postprocessing_eval.ipynb` và `model_eval.ipynb` đạt mã thoát `0`; kiểm tra trực quan `gradcam_cv5fold.png` và `postprocessing_tradeoff.png`; quét toàn repo không còn sót `live_v3` ngoài lịch sử và thư mục cục bộ `processed_live_v3`. Chưa sửa trực tiếp `.docx`, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; tiếp theo xử lý Mục 2 trong `docs/CHECKLIST_KLTN.md` (chạy đối chứng mô hình gốc và `final` trên cùng tập kiểm thử độc lập, lập bảng tổng hợp các phiên bản mô hình) cùng các mục trình bày/TLTK và đo kiểm bổ sung.

### 2026-12-15 — Bổ sung cell phổ 10 hành động (`person_6`), tiến trình DSP 3 bước và lưu đồ mục 3.4.3

**Yêu cầu:** Bổ sung ảnh phổ micro-Doppler thực tế của 10 nhóm hành động và tiến trình xử lý tín hiệu số (DSP) từ dữ liệu `.h5` thô trong `ai/notebooks/model_eval.ipynb` (đổi sang dữ liệu `person_6`), vẽ lưu đồ giải thuật cho khối DSP (`3.4.3`), mở rộng hình `dsp_dc_removal_demo.png` từ `1 × 2` sang `1 × 3` (thêm cột phổ Doppler 1D thang dB), và hướng dẫn vị trí/nội dung chèn vào báo cáo KLTN.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: cập nhật Mục 8 (`radarspecaug_code`) sang mẫu `person_6/fall_standing_backward_011_spec_0003.npy`, thêm Mục 9 (`dataset_10actions_md` + `dataset_10actions_code`, dùng `person_6` cho `(a)–(f)` và `person_2` cho `(g)–(j)`) và Mục 10 (`dsp_stages_md` + `dsp_stages_code`, tổng `24` cell), nhúng sẵn output PNG và stdout vào notebook.
- `ai/outputs/figures/radarspecaugment_demo.png` (`person_6`), `dataset_10actions_spectrograms.png` (`person_6` + `person_2`), `dsp_dc_removal_demo.png` (`1 × 3` cho `3.4.3`: Sparse IQ thô → RMS sau khử DC → cột phổ Doppler 1D thang dB tại `t = 3,2 s` đối chiếu nền `t = 0,5 s`) và `spectrogram_norm_demo.png` (`1 × 2` cho `3.4.4`, từ `person_4/fall_standing_forward_006.h5`): xuất 300 DPI từ dữ liệu thật.
- `ai/outputs/figures/flowchart_dsp.png`: tạo mới lưu đồ giải thuật khối xử lý tín hiệu số (300 DPI, Times New Roman, STIX math) cho mục `3.4.3`.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Thực thi trực tiếp cả 3 cell (`radarspecaug_code`, `dataset_10actions_code`, `dsp_stages_code`) đạt `0` lỗi (`np.allclose` giữa `fall_standing_forward_006.h5` và `.npy` đạt `max_diff = 0.00e+00`); trên `dsp_dc_removal_demo.png` (`1 × 3`) ghi nhận đỉnh ngã tại `t = 3,2 s` đạt `78,59 dB` ở `v = −1,95 m/s` (công suất tại `v ≈ 0 m/s` còn `46,59 dB`, nền tĩnh `t = 0,5 s` trung bình `46,31 dB`); kiểm định tự động không tràn khung trên `flowchart_dsp.png` và kiểm tra trực quan toàn bộ ảnh PNG. Không sửa `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng chèn `dsp_dc_removal_demo.png` (`1 × 3`), `spectrogram_norm_demo.png` (`1 × 2`) vào mục `3.4.3`–`3.4.4` trong Word rồi nhấn `Ctrl + A` → `F9` cập nhật danh mục.

### 2026-12-14 — Rút gọn Chương 3, đề xuất gọt gộp mục 4.3.3–4.3.4 và vẽ lưu đồ mục 3.4.6

**Yêu cầu:** Rà soát và rút gọn các mục `3.1`–`3.5` trong báo cáo KLTN kèm nguồn trích dẫn đồng bộ với `docs/REFERENCES.md`; đánh giá phương án gộp `4.3.3`–`4.3.4` và vẽ bổ sung một lưu đồ giải thuật cho khối quản lý cảnh báo (`3.4.6`) theo đúng phong cách các lưu đồ có sẵn.
**Thay đổi:**
- `ai/outputs/figures/flowchart_alert_manager.png`: tạo mới lưu đồ hai nhánh song song `(a)` xác nhận sự kiện (`EventAlarm`, tham số hóa `θ, K, T_cd`) và `(b)` cảnh báo hai giai đoạn + truyền tin (`AlertManager`) ở 300 DPI với phông Times New Roman.
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Kiểm tra phông `times.ttf`, kiểm định tự động tràn khung chữ trong từng khối và xác nhận trực quan ảnh `flowchart_alert_manager.png` (không cắt đường, không đè nhãn); đối chiếu nội dung `de-cuong-kltn.docx` qua bản sao tạm trong `scratch/` và `src/config.py`, `src/alert/{alarm_rules,manager,network}.py`, `2026-12-10_14-33-28.json`. Không sửa tệp `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; chờ người dùng dán nội dung Chương 3, lưu đồ `3.4.6` và mục `4.3.3` gộp vào Word để rà soát đồng bộ toàn bộ báo cáo trước khi nộp.

### 2026-12-14 — Bổ sung mục 3.3 rút gọn, cell RadarSpecAugment và ma trận nhầm lẫn `cv_5fold` trong `model_eval.ipynb`

**Yêu cầu:** Kiểm tra số liệu/mã huấn luyện viết bản nháp mục 3.3 (`3.3.1`, `3.3.2`) và mục 4.2–4.3 (rút gọn 4.2.2 tập trung vào mô hình chính mở khóa toàn bộ); thêm cell tự chạy trong `ai/notebooks/model_eval.ipynb` minh họa `RadarSpecAugment` và cell riêng vẽ ma trận nhầm lẫn cho cấu hình chính `cv_5fold · radar_specaug`.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: thêm Mục 8 (`radarspecaug_md` + `radarspecaug_code`) minh họa `RadarSpecAugment` trên lưới `64 × 64` và chèn cell độc lập `cm_cv5fold_only` sau cell `[10]` vẽ ma trận nhầm lẫn tối giản (bỏ tiêu đề thừa trên ảnh, thanh màu `%`) của `cv_5fold · radar_specaug` (`seed 1`, `n = 3 202` cửa sổ, tổng `20` cell).
- `ai/outputs/figures/radarspecaugment_demo.png` và `ai/outputs/figures/confusion_matrix_cv5fold.png`: xuất ảnh 300 DPI và nhúng sẵn output PNG vào `model_eval.ipynb`.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Thực thi trực tiếp cả hai cell mới (`radarspecaug_code`, `cm_cv5fold_only`) qua Python thành công; kiểm tra trực quan cả hai tệp ảnh (`confusion_matrix_cv5fold.png` xác nhận `TN=2132 [96,8%]`, `FP=70 [3,2%]`, `FN=82 [8,2%]`, `TP=918 [91,8%]`) và trích xuất số liệu trực tiếp từ `model_eval.ipynb`, `postprocessing_eval.ipynb`, `2026-12-10_14-33-28`. Không sửa tệp `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; người dùng cập nhật mục 4.2–4.3 (và bổ sung số TP/FN/FP phiên 1 giờ từ phiếu chấm vào 4.3.1–4.3.2) vào Word rồi hoàn thiện mục 4.3.4/Kết luận.

### 2026-12-14 — Rà soát phân bổ trang báo cáo KLTN, soạn gọn mục 2.5–2.7 và thay nguồn UART sang `ti2010uart`

**Yêu cầu:** Phân tích nguyên nhân báo cáo `docs/de-cuong-kltn.docx` tăng lên 95 trang so với giới hạn 100 trang, đề xuất gọt Chương 2 (công thức/hình/mục 2.5–2.7), và thay nguồn UART bị Access Denied (`pena2020uart` trên `analog.com`) bằng tài liệu chính hãng truy cập được.
**Thay đổi:**
- `docs/REFERENCES.md`: thay `pena2020uart` bằng `ti2010uart` (Texas Instruments, *KeyStone Architecture UART User Guide*, `SPRUGP1`, Nov. 2010, PDF trực tiếp), giữ tổng **31 mục cốt lõi**.
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Chạy script Python kiểm chứng `docs/REFERENCES.md` đạt `31/31` khóa tra cứu nhanh, `31/31` mục chi tiết, `31/31` khối BibTeX khớp 1-1, `0` tham chiếu `pena2020uart` / `analog.com`, `0` đường dẫn cục bộ. Không sửa tệp `.docx` hay mã nguồn runtime, chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; chờ người dùng gọt xong Chương 2 (`2.4`–`2.7`) trong Word để chuyển sang viết mục 3.3.

### 2026-12-13 — Rà soát nguồn phần cứng/giao thức/app, sàng lọc `docs/REFERENCES.md` còn 31 mục và kiểm tra mục 2.4–2.7

**Yêu cầu:** Rà soát các nguồn mới (từ Raspberry Pi trở xuống, giao thức và app) trong `docs/Baocao_KLTN.docx` bản 18:21, sàng lọc gọn bộ nguồn cốt lõi (gỡ thêm `long2024tinyml`, `okusa2026sim2real`, bổ sung `minh2024iot` và `simcom2024a7680c`), đồng thời rà soát và soạn lại mục 2.4 theo `docs/de-cuong-kltn.docx` kèm trích dẫn đúng nguồn.
**Thay đổi:**
- `docs/REFERENCES.md`: bổ sung các nguồn phần cứng/giao thức/app đạt chuẩn, sàng lọc 15 mục trùng/cũ/vụn và bổ sung `minh2024iot` (Mục 8), `simcom2024a7680c` (Mục 9) → tổng **31 mục cốt lõi** (`19` bài khoa học ở Mục 1–8 + `6` phần cứng/datasheet ở Mục 9 + `4` chuẩn giao thức ở Mục 10 + `2` nền tảng app ở Mục 11).
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Chạy script Python kiểm chứng `docs/REFERENCES.md` đạt `31/31` khóa tra cứu nhanh, `31/31` mục chi tiết, `31/31` khối BibTeX khớp 1-1, `0` khóa đã gỡ còn sót và `0` đường dẫn cục bộ (`docs/`, `d:/`, `D:\`); đối chiếu trực tiếp mục 2.4–2.7 trong `docs/de-cuong-kltn.docx` với `RP-008344-DS-7`, `XM125-datasheet.pdf`, `lm2596.pdf`. Không sửa tệp `.docx` hay mã nguồn runtime, chưa thử trên Pi/radar thật.
**Còn dở:** Chưa commit/push; chờ người dùng cập nhật mục 2.4 vào Word, rà tiếp 2.5–2.7 và tải bản PDF `A7680C Hardware Design Manual` lưu dự phòng vào `docs/datasheet/`.

### 2026-12-13 — Bổ sung quy ước dấu trục vận tốc micro-Doppler chuẩn A121 vào các tài liệu `.md`

**Yêu cầu:** Làm rõ và ghi nhận vào các tệp tài liệu `.md` nguyên nhân chiều vận tốc trên spectrogram của dự án (ngã về trước ở nửa âm, ngã ra sau ở nửa dương) ngược dấu với đa số bài báo radar truyền thống nhưng vẫn phát hiện ngã chính xác.
**Thay đổi:**
- `README.md`, `ai/README.md`, `raspberry_pi/README.md`, `CLAUDE.md`, `raspberry_pi/CLAUDE.md`: tích hợp giải thích quy ước pha I/Q của Acconeer A121 (`v = dR/dt`: âm = tiến lại gần, dương = ra xa, nhất quán với `acconeer.exptool.a121.algo.speed`) đối chiếu với quy ước Doppler CW/FMCW cổ điển (`f_d = -(2/λ)·(dR/dt)`), và lưu ý tính đồng nhất giữa `ai/` với `raspberry_pi/`.
- `raspberry_pi/CLAUDE.md`: cập nhật mục `## Quy ước quan trọng` và thêm nhật ký phiên.
**Kiểm tra:** Kiểm tra `git diff` trên cả 5 tệp `.md` xác nhận nội dung chính xác, liền mạch, không vỡ bảng Markdown hay chứa ký tự cảm thán/emoji. Không sửa mã nguồn runtime và chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chưa commit/push Git.

### 2026-12-12 — Mở rộng `ai/notebooks/model_eval.ipynb` đánh giá đồng bộ `u0`, `u5`, `u8` và `Full` backbone

**Yêu cầu:** Điều chỉnh `ai/notebooks/model_eval.ipynb` để đánh giá chung 4 mức mở khóa backbone đã train (`u0`, `u5`, `u8`, `Full`) làm bằng chứng phục vụ viết báo cáo KLTN.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: cập nhật thành 17 cell (thêm cell `ablation-plot`), kiểm tra khớp `split.csv` giữa `cv_5fold_u0`, `cv_5fold_u5`, `cv_5fold_u8` và `cv_5fold`; bổ sung bảng/lưới hội tụ `2×4`, bảng ablation `4 mức × 2 chế độ` (Macro 5 fold, hiệu quả `Δ RadarSpecAug`, Pooled 3 seed), biểu đồ xu hướng `F1/ROC-AUC/AP` kèm `±1 SD`, đường cong ROC/PR chồng 4 mức có khung phóng to, đối chiếu F1 từng fold + 4 ma trận nhầm lẫn cạnh nhau, bảng tỷ lệ lỗi theo 10 động tác qua `u0 → Full`, và tổng hợp nhận định transfer learning; giữ nguyên toàn bộ Grad-CAM++ và kiểm chứng học tắt của mô hình chính.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Thực thi lại toàn bộ `ai/notebooks/model_eval.ipynb` bằng `jupyter nbconvert --execute --inplace` trên CPU (1m49s) đạt `17/17` cell (`execution_count` `1..9`, `0` lỗi); đối chiếu khớp số liệu Macro 5 fold (`F1`: `u0` `0,7492/0,7389`, `u5` `0,9023/0,9033`, `u8` `0,8909/0,9161`, `Full` `0,8583/0,9191`). Không sửa runtime hay thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push Git; sẵn sàng trích bảng và hình từ `model_eval.ipynb` sang báo cáo KLTN.

### 2026-12-12 — Đồng bộ `docs/REFERENCES.md` (bỏ 3 PDF, thêm 3 datasheet) và rà soát vai trò 3 bài báo chính

**Yêu cầu:** Gỡ 3 tài liệu đã xóa PDF, bổ sung thư mục `docs/datasheet/` vào `docs/REFERENCES.md`, và xác minh vai trò trích dẫn của `seflek2026yolo`, `cho2025bnn`, `gianoglio2023onedge`.
**Thay đổi:**
- `docs/REFERENCES.md`: gỡ `howard2017mobilenets`, `selvaraju2016gradcam`, `tan2024har` khỏi bảng tra cứu nhanh và các mục 5, 7; bổ sung mục `9. Datasheet & Tài liệu kỹ thuật phần cứng` (`acconeer2023xm125ds`, `raspberrypi2024pi4ds`, `acconeer2026xm125guide`) cùng bảng tra cứu tương ứng.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Kiểm tra tự động trên `docs/REFERENCES.md` đạt `27/27` mục, `27/27` khối BibTeX và `27/27` liên kết tra cứu nhanh khớp đúng thứ tự; `0` tham chiếu tới 3 khóa đã xóa và `0` đường dẫn cục bộ (`docs/`, `d:/`, `.pdf`). Đối chiếu trực tiếp nội dung 3 bài PDF (`seflek2026yolo`, `cho2025bnn`, `gianoglio2023onedge`). Không sửa mã nguồn runtime hay thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push; chờ người dùng chốt phạm vi trích dẫn 3 bài chính trong `Baocao_KLTN.docx`.

### 2026-12-11 — Gom kết quả LOSO vào `ai/outputs/test_loso/` và chuẩn bị lệnh train CV (`u0`, `u5`, `u8`)

**Yêu cầu:** Gom toàn bộ kết quả/log liên quan tới `loso` vào một thư mục riêng (`test_loso`), ignore để không push lên GitHub (chỉ giữ `cv_5fold`), đồng thời cung cấp 3 lệnh train `u0`, `u5`, `u8` (3 seed) và lệnh push thay đổi hiện tại.
**Thay đổi:**
- Di chuyển 18 thư mục `loso_*` (6 `checkpoints/`, 6 `logs/`, 6 `postprocessing/`) và 3 mục cache replay LOSO trong `ai/outputs/postprocessing/.cache/` vào `ai/outputs/test_loso/`.
- `.gitignore`: thêm `ai/outputs/test_loso/` để bỏ qua lưu trữ cục bộ và gỡ các bản `loso_*` cũ khỏi GitHub khi push.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Kiểm tra không còn mục tên `loso` nào trong `ai/outputs/` ngoài `test_loso/`, `git check-ignore -v ai/outputs/test_loso/` khớp `.gitignore`, `git status` chỉ đánh dấu xóa các file `loso_*` cũ trên Git và giữ nguyên `cv_5fold` cùng các thay đổi Pi trước đó. Chưa chạy train `u0`/`u5`/`u8` hay thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa commit/push (để người dùng tự chạy bằng lệnh cung cấp); chờ kết quả train `cv_5fold_u0`, `cv_5fold_u5`, `cv_5fold_u8` (3 seed).

### 2026-12-11 — Tăng `COOLDOWN_SECONDS` lên `10.0 s` và rà soát tối ưu runtime Pi

**Yêu cầu:** Tăng `COOLDOWN_SECONDS` từ `3,0 s` lên `10,0 s` (khớp `PRE_ALARM_SECONDS=10.0` để chống báo đúp sau khi bấm nút hủy hoặc cử động hậu té ngã) và kiểm tra xem code Raspberry Pi có cần tối ưu/sửa thêm gì không.
**Thay đổi:**
- `src/config.py`: đổi `COOLDOWN_SECONDS = 10.0` và ghi chú rõ ghi đè mức `3.0` của `mobilenet_v2_radar_live_v3.policy.json` (giữ nguyên file `.policy.json` vì là hồ sơ validation).
- `README.md` và `CLAUDE.md`: đồng bộ `COOLDOWN_SECONDS = 10.0` vào cấu hình hiện tại.
**Kiểm tra:** Kiểm tra `resolve_runtime_settings()` trả đúng `{'threshold': 0.6, 'consecutive': 3, 'cooldown_sec': 10.0}`; chạy `python -m unittest discover -s raspberry_pi/tests` đạt `105/106` trong `8,234 s` (chỉ còn 1 lỗi có sẵn từ trước là `test_policy_and_model_paths_survive_package_move` do thiếu `mobilenet_v2_radar_final.policy.json`). Chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chưa commit/push (chỉ commit khi người dùng yêu cầu); cần cập nhật code mới lên Raspberry Pi trước phiên thực nghiệm 1 tiếng tiếp theo (lưu ý nghỉ tối thiểu 12–15 s sau mỗi lần báo/hủy trước lượt ngã kế tiếp).

### 2026-12-10 — Tạo hồ sơ Excel chấm điểm thực nghiệm 1 giờ theo 4 chu kỳ xen kẽ

**Yêu cầu:** Thiết kế kịch bản đánh giá thực nghiệm 1 giờ ngoài thực tế (4 chu kỳ xen kẽ 7 hành động non-fall + sinh hoạt tự nhiên + 5 tư thế ngã có xáo trộn thứ tự và nghỉ ngắn giữa chu kỳ; ưu tiên người mới thứ 4; tách riêng phiên sự cố IoT) và tạo tệp Excel trực quan để chấm điểm.
**Thay đổi:**
- Tạo mới `docs/danh-gia-thuc-nghiem-1h-chu-ky.xlsx` (6 sheet, giữ nguyên bản cũ `docs/danh-gia-thuc-nghiem.xlsx`): `1_Tong_Quan_1h` (tổng hợp tự động Event Recall, 95% Wilson CI, tầng App/Cancel, FAR theo `T_nonfall` và toàn phiên, phân rã 5 tư thế ngã và 9 nhóm non-fall), `2_Cham_Diem_60p` (57 dòng kịch bản: 2 phút đầu tĩnh + 4 chu kỳ × 14,5 phút gồm 28 lượt non-fall xáo trộn, 4 đoạn tự nhiên 4 phút, 6 `Fall_App` + 14 `Fall_Cancel` xáo trộn đủ 5 tư thế, 4 khoảng nghỉ 2 phút; tô màu điều kiện & dropdown), `3_DSP_va_Suy_Luan`, `4_Tai_Nguyen_Pi4` (kèm 2 biểu đồ đường CPU/nhiệt độ và RAM), `5_Mang_IoT_va_SIM` và `6_Huong_Dan_Lenh_Pi` (đã sửa lệnh log CPU dùng `top -bn2 -d 1` kèm `ps`).
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Chạy `build_exp_1h_xlsx.py` tạo file thành công (37 210 bytes); chạy `audit_xlsx.py` và script kiểm chứng XML xác nhận đủ 6 sheet, 57 dòng kịch bản (`Static=5, NonFall_Script=28, NonFall_Free=4, Fall_App=6, Fall_Cancel=14`), 4 thứ tự xáo trộn khác nhau giữa các chu kỳ, `Fall_App` phủ đủ 5 tư thế và 266 công thức hợp lệ cú pháp/tham chiếu liên sheet (Excel COM bị chặn quyền truy cập trong sandbox; chưa thử nghiệm thực tế trên Raspberry Pi/radar thật).
**Còn dở:** Chờ thực nghiệm 60 phút trên người mới thứ 4 và phiên phụ IoT với Raspberry Pi + XM125 thật; chưa commit/push.

### 2026-12-10 — Push code ghi hiệu năng + chỉ bản ghi `2026-12-10_14-33-28`

**Yêu cầu:** push project; trong các bản ghi mới chỉ push `2026-12-10_14-33-28` (npy 55 MB, kèm `_perf.csv`, `_events.csv`; `.png` bị ignore), bản cũ giữ nguyên. **Không push:** `2026-12-10_10-54-48`, `11-06-55`, `12-13-47_huy`, `14-16-55`, thư mục `2026-12-01_22-52-16_kote` (và việc xóa tên gốc `22-52-16` trên GitHub), `recordings/labels.json` (chỉ có nhãn của 3 bản ghi chưa push). Rebase lên `origin/main` (d45bb15: `CLAUDE.md`, `plot_recording.py` ngưỡng mặc định theo config). Commit không ghi công Claude.

### 2026-12-10 — Ghi mốc gửi cảnh báo lên server (MQTT/bridge/app/SIM) vào `<tên>_events.csv`

**Yêu cầu:** có thời điểm gửi tín hiệu lên server để so với log trên app. Mới `src/alert/perf_hook.py` (`emit()` không làm gì nếu không ghi bản ghi; `AlertManager` đặt sink khi `perf_events=True`). Mốc: `mqtt_publish_fall` (`mqtt/client.py`, kèm event_id/mid/rc), `mqtt_puback_fall` + `sim_fallback` (`alert_delivery.py`), `bridge_state` / `mqtt_publish_hw_ack` / `bridge_ack_confirmed` (`bridge_ack.py`), `app_dismiss_received` (`client.py`), `sim_sms_sent/failed`, `sim_call_done` (`sim/sms_alert.py`). `events.csv` thêm cột `epoch_ms`; `time` có múi giờ (+07:00), lấy `time.time()` tại nơi xảy ra; `.json` `perf.clock` = trạng thái NTP (Pi hiện: đồng bộ, Asia/Ho_Chi_Minh). Payload `radar/fall_alert` vẫn là `'1'` (không có ID/giờ) → so với app theo thời gian hoặc `alert_id` của `bridge_state`.
**Kiểm tra:** `tests/` 105/106 (lỗi cũ `..._final.policy.json`); test mới: PUBACK/fallback/bridge_state marks + `test_real_publish_and_puback_marks_for_events_csv` (Paho thật qua broker loopback). Phát lại 17-12-14 (console, pre-alarm 1 s): events.csv đúng định dạng. **Chưa thử với broker/app thật** (không gửi cảnh báo thật để tránh FCM tới app). Chưa commit.

### 2026-12-10 — Ghi hiệu năng giữa các core vào bản ghi (`src/perf.py`)

**Yêu cầu:** lưu (không phải in terminal) hiệu năng giữa các core trong lúc chạy. Trước đây chỉ có `ms_img`/`ms_model` trong `.csv`, ghi lúc thoát.
**Thay đổi:** mới `src/perf.py` (`PerfRecorder`, `SystemSampler`). Tin core 0→1 thêm phần tử 3 `dict(t_rx, ms_col, dropped, missed)`; core 1 thêm `t_get, t_out, q_depth` vào `window` (phần tử 7); `AlertManager` thêm `t_in, t_dec` (phần tử 8 của report) và khi `perf_events=True` gửi `('event', tên, monotonic, chi tiết)` (fall_detected, alarm/pre_alarm_start, gpio:fall, escalate_network, network:fall, silence/pre_alarm_cancelled, gap, watchdog). Tin cũ không có mốc vẫn chạy như trước. `main.py`: khi ghi bản ghi + 3 process, ghi dần `<tên>_perf.csv`, `<tên>_events.csv` (flush từng dòng) và mục `perf` (mean/p95/max) trong `.json`; phiên rỗng thì xóa 2 file. `export_windows.find_recording_file` bỏ qua `_perf`/`_events` csv. README có mục. Test mới `tests/test_perf.py` (6 test).
**Kiểm tra:** `tests/` 101/102 (lỗi cũ `test_policy_and_model_paths_survive_package_move`). Phát lại `17-12-14 --realtime --pre-alarm 2`: events đúng thứ tự (fall_detected → pre_alarm_start → gpio:fall → 2.0 s → escalate_network → network:fall); ổn định: `core1_ms_model` ~226 ms (max 280), `e2e_ms` ~230 ms, `q01_ms` ~1 ms, `q12_ms` ~0.5 ms, CPU core 1 ~47%. Lúc khởi động (nạp model) cột dồn tới 22 trong hàng đợi → `e2e_ms` cửa sổ đầu ~2.2 s, hết sau ~3 s. `--mock --console` + Ctrl+C: đủ file. **Chưa thử với XM125/GPIO/MQTT thật.** Chưa có mốc PUBACK MQTT / ACK app riêng. Chưa commit.

### 2026-12-10 — Bản ghi `2026-12-10_12-13-47`: NGƯỜI NGOÀI tập dữ liệu (p9), 1 ngã báo đúng + 1 ngã BỎ SÓT

**Người dùng xác nhận:** 73.0 s, người không có trong dataset (gán `person_id=9`), model `_live_v3` (0.6 / K=3 / cd 3.0): báo 1 lần lúc 11.4 s là ngã thật; sau đó 1 lần ngã bị bỏ sót; còn lại hành động bình thường, không báo nhầm.
**Phân tích phổ (ước lượng):** ngã 1 chậm: chuyển động 7.8–9.6 s (≤1.6 m/s), nằm im 9.6–13.0 s → P 0.91/0.95/1.00, báo 11.4 s; dậy 13.1–17 s. Ngã bỏ sót (vị trí **ước lượng, chờ người dùng xác nhận**): chuyển động 23.3–25.8 s (≤1.3 m/s), nằm im 25.8–29.7 s, cử động lại 29.8 s → P chỉ 0.65/0.26/0.50/0.69 (không đủ 3 liên tiếp ≥ 0.6). 45–52 s, 56–63 s là hành động bình thường (58.4–58.9 s có 2 cửa sổ P=0.65). Người này ngã chậm hơn hẳn p8 (1.3–1.6 vs 2.4–3.4 m/s) → điểm yếu tổng quát hóa sang người mới.
**Thay đổi:** `labels.json` thêm mục (`person_id=9` riêng, 2 `falls` — ngã 2 `alarm_sec=null`, `split=test`); `src/tools/export_windows.py`: `person_id` lấy theo từng bản ghi nếu có (mặc định vẫn `person_id` chung = 8). Chạy thử chọn cửa sổ: 8 ngã, 2 âm khó, 14 không ngã. `test_export_windows` đạt. Chưa commit/push.

### 2026-12-10 — Bản ghi thực địa `2026-12-10_11-06-55` với `_live_v3`: 1 lần báo, ngã thật

**Người dùng xác nhận:** 202.6 s, model `_live_v3` (0.6 / K=3 / cd 3.0), chỉ báo 1 lần lúc **40.9 s và là ngã thật**; không báo nhầm.
**Phân tích phổ (ước lượng):** chuyển động 37.5–37.9 s rồi vệt 2.5 m/s lúc 38.0–38.2 s, nằm im tới ít nhất 46 s → P 0.99/0.97/1.00 từ 39.9 s, báo 40.9 s (trễ ~2.7 s sau đỉnh). Cửa sổ lẻ P ≥ 0.6 ở 18.9, 164.4, 181.9–182.9 s không đủ 3 liên tiếp nên không báo (K=3 chặn được).
**Thay đổi:** `recordings/labels.json` thêm `2026-12-10_11-06-55` (`falls` `motion_sec=[37.5, 38.3]`, đỉnh 38.2 s 2.5 m/s, `false_alarms=[]`, `split=test`). Tổng thực địa v3 hôm nay (2 bản): bắt 2/2 ngã, 3 báo nhầm (đều ở `10-54-48`). Chưa commit; bản ghi chưa push.

### 2026-12-10 — Bản ghi thực địa `2026-12-10_10-54-48` với `_live_v3`: 1 ngã thật + 3 báo nhầm

**Người dùng xác nhận:** 158.7 s, model `_live_v3` (0.6 / K=3 / cd 3.0), báo 4 lần: 22.9 s, **56.4 s (ngã thật)**, 112.4 s, 133.9 s; ngoài lần 2, các lần còn lại là báo nhầm.
**Phân tích phổ (ước lượng):** ngã: chuyển động chậm 53.3–53.8 s rồi vệt 2.6 m/s lúc 53.9 s, im từ ~54.4 s → P 0.58→0.97, báo 56.4 s. 3 lần báo nhầm cùng kiểu lối tắt cũ "chuyển động ngắn chậm rồi im": 19.0–20.7 s (≤1.6 m/s) → 22.9; 108.7–110.5 s (≤0.9 m/s) → 112.4 (P 0.94–1.00); 127.9–130.3 s (≤1.1 m/s) → 133.9 (P dao động 0.85/0.98/0.24/0.88/0.92/0.76). Động tác cụ thể lúc báo nhầm chưa được người dùng mô tả.
**Thay đổi:** `recordings/labels.json` thêm mục `2026-12-10_10-54-48` (`has_fall=true`, `falls` `motion_sec=[53.3, 54.2]`, đỉnh 53.9 s 2.6 m/s, 3 `false_alarms`, `split=test` vì là bản thực địa đầu tiên độc lập với train v3 — đổi sang `train` nếu muốn dùng làm âm khó cho v4). Chưa commit; bản ghi chưa push.

### 2026-12-10 — Thêm Gianoglio et al. (2023) vào `docs/REFERENCES.md` và tích hợp Grad-CAM++ vào `model_eval.ipynb`

**Yêu cầu:** Đồng bộ `docs/REFERENCES.md` theo 27 PDF hiện có (thêm `gianoglio2023onedge`, `chattopadhyay2018gradcampp`; gỡ `park2019specaugment`, `guendel2019radar`; phân nhóm Tra cứu nhanh), đồng thời tích hợp Grad-CAM++ vào `ai/notebooks/model_eval.ipynb` để kiểm chứng vùng chú ý của MobileNetV2 và giả thuyết học tắt trên bản ghi thực tế Raspberry Pi.
**Thay đổi:**
- `docs/REFERENCES.md`: cập nhật đủ 27 tài liệu khoa học (8 bảng tra cứu nhanh theo nhóm, đổi mục 5 thành Deep Learning, thêm `gianoglio2023onedge` vào mục 7 và cập nhật `chattopadhyay2018gradcampp`).
- `ai/notebooks/model_eval.ipynb`: chèn Mục 6 Grad-CAM++ (Chattopadhyay et al., 2018; Gianoglio et al., 2023) gồm định lượng vùng chú ý trên 917 cửa sổ TP, lưới đối chiếu 4 ca `TP/FN/FP/TN` và đối chiếu model lab (`mobilenet_v2_radar.pt`) với `mobilenet_v2_radar_live_v3.pt` trên 4 bản ghi Pi; đánh số mục giới hạn thành Mục 7.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Chạy in-process toàn bộ `8/8` code cell của `ai/notebooks/model_eval.ipynb`: **đạt trong 103,94 s, 0 lỗi**, lưu sẵn bảng và `6` hình PNG inline (917 cửa sổ TP: đoạn ngã PBC 33,8% thời lượng chiếm 60,5% chú ý / mật độ 1,91× / đỉnh 87,0%; 1,0 s ngay sau PBC chiếm 25,2% / mật độ 1,68× so với 7,0% / 0,25× trước ngã; trên 4 bản ghi Pi, `live_v3` giảm `P(fall)` từ `0,949–0,994` xuống `0,000–0,008` ở 2 ca đi chậm/nhặt đồ rời vùng quét nhưng ca đi nhanh `2,5 m/s` rời vùng vẫn ở `0,994`). Kiểm đếm `docs/REFERENCES.md` đủ 27 mục và 27 khối BibTeX. Chưa thử trên phần cứng Pi/radar thật.
**Còn dở:** Chưa xóa `docs/meeting_node.md` (chờ xác nhận); `guendel2019radar` vẫn trích trong `ai/src/pbc.py`; chưa commit/push.

### 2026-12-09 — Làm gọn và chỉnh chu `docs/REFERENCES.md` cho GitHub

**Yêu cầu:** Không đẩy toàn bộ PDF/bản thảo trong `docs/` lên GitHub; tạo và chỉnh chu `docs/REFERENCES.md` (bỏ ghi chú nháp, đường dẫn cục bộ, mục tài liệu lưu cục bộ và hướng dẫn copy Word), cập nhật theo file vừa xóa ở `docs/survey/`, đồng thời hỏi ý kiến về `docs/meeting_node.md`.
**Thay đổi:**
- `docs/REFERENCES.md`: giữ gọn 27 tài liệu khoa học (bảng tra cứu nhanh, trích dẫn, liên kết DOI/arXiv, ghi chú áp dụng trong dự án và khối BibTeX), loại bỏ toàn bộ đường dẫn cục bộ, ghi chú nháp cá nhân, tham chiếu chương luận văn và mục tài liệu nội bộ cuối file.
- `.gitignore`: giữ quy tắc `docs/*` kèm ngoại lệ `!docs/REFERENCES.md` và `!docs/meeting_node.md`.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
- `C:\Users\HP\.gemini\config\AGENTS.md`: cập nhật quy tắc toàn máy qua `/learn` để hạn chế dấu backtick (chữ vàng), liên kết tệp lặp lại (chữ xanh) và ưu tiên văn bản thường.
**Kiểm tra:** Chạy `Select-String` trên `docs/REFERENCES.md` (0 dòng khớp từ khóa nháp/cục bộ); kiểm tra đĩa xác nhận `docs/survey/` vẫn còn đủ 2 file (`2312.04037v1.pdf`, `SPIE_SUBMITTED-RG.pdf`) còn `docs/pbc/2001.01556v2.pdf` đã bị xóa, và `docs/meeting_node.md` là file rỗng 0 byte từ commit `861fb96`. Không sửa mã nguồn runtime hay chạy test phần cứng Raspberry Pi/radar.
**Còn dở:** Chờ người dùng xác nhận có bỏ `guendel2019radar` (hay file nào ở `survey`) khỏi `docs/REFERENCES.md` và có xóa `docs/meeting_node.md` không; chưa commit/push.

### 2026-12-08 — Gỡ `Co-Authored-By: Claude` khỏi commit (viết lại lịch sử `main`)

**Yêu cầu:** commit trên GitHub chỉ mang tên tài khoản người dùng; người dùng chọn gỡ khỏi cả 3 commit cũ. `git filter-branch --msg-filter` chỉ xóa dòng trailer ở 02d9645, b10f794, a9dfb61 (40 commit từ 02d9645 đổi mã, cây file/tác giả/ngày/lời nhắn khác giữ nguyên — đã đối chiếu). `git push --force-with-lease` a9dfb61 → **5ba516e**. Commit d91e399 (Nguyễn Huỳnh Đắc Lộc) vẫn còn trailer, không đụng. Nhánh cục bộ `backup-truoc-khi-bo-claude` giữ lịch sử cũ. Người khác đã clone/fork cần `git fetch` + `git reset --hard origin/main` (hoặc rebase). Thêm quy ước "không ghi công Claude" ở trên. Chưa commit `CLAUDE.md`.

### 2026-12-08 — Pull `raspberry_pi/` (b10f794 → c42a8e4) + copy `_live_v2`/`_live_v3` vào `models/`

**Yêu cầu:** pull cập nhật chỉ thư mục `raspberry_pi` (sparse như cũ), copy 2 model mới từ `ai/outputs/checkpoints` sang `models/`, dùng `_live_v3`. `git pull --ff-only` (sparse vẫn chỉ `raspberry_pi`; `ai/`, `mobile_app/` không checkout). Upstream đã đổi `models/..._live.pt` → `_live_v3.pt` (+ `.policy.json`) và xóa `mobilenet_v2_radar_final.policy.json` → sao lưu `_live.pt` trước pull rồi trả lại; `_live_v2.pt` lấy bằng `git show origin/main:ai/outputs/checkpoints/...`. `_live_v3.pt` trùng sha256 bản trong `ai/` (f3854a30…). `_live.pt`, `_live_v2.pt` đã commit + push vào `models/` làm backup (blob đã có trong lịch sử git nên không tăng dung lượng repo). Config sau pull: `_live_v3`, 0.6 / K=3 / cd 3.0, `PRE_ALARM_SECONDS=10`.
**Kiểm tra:** `tests/` 95/96 — lỗi `test_policy_and_model_paths_survive_package_move` (có sẵn từ upstream: test cần `..._final.policy.json` đã bị xóa), chưa sửa. Phát lại tập test (không có trong train v3): ngã 14-32-51 báo 54.9 + 144.4 s, 17-12-14 báo 44.4 s (3/3); báo nhầm 17-19-58 (36.4 s), 17-42-56_kote (31.4, 126.9 s; `_live` báo 3 lần); 16-56-37 không báo. Chưa thử radar thật.
**Còn dở:** thư mục `2026-12-01_22-52-16` đã bị đổi tên thành `_kote` trên máy (npy giống hệt, chưa commit) nhưng `labels.json`/train v3 dùng tên gốc → nên trả về tên gốc.

### 2026-12-07 — Đồng bộ `CLAUDE.md`, `ai/README.md` và `README.md` sang 5-fold CV (3 người / 7 phiên thu)

**Yêu cầu:** Rà soát và đồng bộ tài liệu dự án theo thay đổi mới nhất của hai notebook đánh giá (`cv_5fold` trên 3 người / 7 phiên thu, bỏ đánh giá LOSO khỏi quy trình chính).
**Thay đổi:**
- `CLAUDE.md`, `ai/README.md`, `README.md`: đổi mô tả từ `7 người` và `LOSO` sang **3 người qua 7 phiên thu** (`S1={1,6}`, `S2={2,4,7}`, `S3={3,5}`), cập nhật lệnh và số liệu đánh giá `cv_5fold` theo `model_eval.ipynb` và `postprocessing_eval.ipynb`.
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Chạy `Select-String` rà soát `CLAUDE.md`, `ai/README.md`, `README.md` xác nhận không còn tham chiếu `loso_p7`, `7 người`, `Macro LOSO`, `LOSO vs CV`, `LOSO/CV`. Không sửa mã nguồn runtime hay chạy test phần cứng Raspberry Pi/radar.
**Còn dở:** Chờ thực nghiệm Chương 4 trên người thứ 4 với Raspberry Pi + XM125 thật; chưa commit/push.

### 2026-12-07 — Khôi phục mốc đối chiếu `0,55` cho model cũ và dọn mặc định `0,3` trong `plot_recording.py`

**Yêu cầu:** Xóa `mobilenet_v2_radar.policy.json` để trả model cũ về đúng trạng thái lịch sử (`0,55 / K=3` khớp `HARD_NEGATIVE_P = 0.55` trong `export_windows.py`), đồng thời rà soát dọn sạch các giá trị `0,3` / `0,7` còn sót.
**Thay đổi:**
- Xóa `raspberry_pi/models/mobilenet_v2_radar.policy.json`.
- `raspberry_pi/src/tools/plot_recording.py`: đổi ngưỡng mặc định khi vẽ từ `0.3` sang đọc `config.FALL_THRESHOLD` (`0.6`).
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:**
- `Select-String` trên `raspberry_pi/src/` và `models/*.json` xác nhận không còn `0,3` hay `0,7` trong mã nguồn (chỉ còn mảng `selection_grid` `0.2..0.8` trong `mobilenet_v2_radar_live_v3.policy.json`); `python -m raspberry_pi.src.tools.plot_recording --help` chạy bình thường.
- Unit test 6 file (`test_runtime`, `test_export_windows`, `test_delivery`, `test_hardware_check`, `test_iot_core2`, `test_sim`): **90/91 đạt** (1 lỗi có sẵn tại `test_policy_and_model_paths_survive_package_move` do thiếu `mobilenet_v2_radar_final.policy.json`). Chưa thử trên Pi/radar thật.
**Còn dở:** Chờ thực nghiệm `live_v3` (`0,6 / K=3 / 3,0 s`) và kiểm thử người thứ 4 trên Raspberry Pi + XM125 thật; chưa commit/push.

### 2026-12-07 — Đồng bộ `postprocessing_eval.ipynb` sang `cv_5fold` (đánh giá mức sự kiện offline)

**Yêu cầu:** Điều chỉnh `ai/notebooks/postprocessing_eval.ipynb` đồng bộ với `model_eval.ipynb` (`cv_5fold`, 3 người / 7 phiên thu), tham khảo đánh giá 2 tầng của Yang et al. (2026) và Oh et al. (2026), bỏ tham số model final `live_v3` ra khỏi notebook đánh giá offline.
**Thay đổi:**
- `ai/notebooks/postprocessing_eval.ipynb`: viết lại `10` cell (`5` markdown + `5` code), bỏ `loso_p7_full` và bỏ `PI_POLICY` (`0,6 / K=3`), gồm 4 mục: (1) tổng hợp 3 seed mức trial (`baseline` vs `radar_specaug`); (2) replay nhịp `0,5 s` (`seed 1`) và quét `(ngưỡng, K)` trên `val`; (3) đối chiếu không hậu xử lý (`0,5 / K=1`) với `trial_f1` khóa từ `val`; (4) bảng chi tiết 5 fold theo `trial_f1` + giới hạn.
- Lưu cache replay `ai/outputs/postprocessing/cv_5fold_radar_specaug_s1_f1/` (`11 423` cửa sổ test ở nhịp `0,5 s`).
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Chạy in-process toàn bộ `5/5` code cell của `ai/notebooks/postprocessing_eval.ipynb`: **đạt trong 37,39 s, 0 cảnh báo**, lưu sẵn bảng và `2` đồ thị PNG inline. Ở nhịp `0,5 s` (`seed 1`), hậu xử lý `trial_f1` đạt `Event Recall = 0,8986` (`328/365`), `Event F1 = 0,9213`, giảm báo nhầm từ `52/314` (`81` lần) ở `0,5 / K=1` xuống `19/314` (`23` lần), độ trễ trung vị `2,6 s`. Chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chờ người dùng chạy thêm `cv_5fold_u0/u5/u8` trên GPU và thực nghiệm Chương 4 trên người thứ 4; chưa commit/push.

### 2026-12-06 — Khóa thống kê `BatchNorm` cho mọi block đóng băng trong `train_model.py`

**Yêu cầu:** Sửa `train_model.py` để giữ cố định thống kê `BatchNorm` (`running_mean`, `running_var`) ở các block bị đóng băng khi fine-tuning một phần (`u5`, `u8`).
**Thay đổi:**
- `ai/notebooks/scripts/train_model.py` (`run_epoch`): chuyển logic đặt `.eval()` từ toàn bộ `model.features` (chỉ chạy ở `u0`) sang từng `block` trong `model.features` khi mọi tham số của block có `requires_grad = False`.
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Chạy kiểm chứng `run_epoch()` trên CPU (`weights=None`, 1 batch giả) qua 4 mốc `u=0, 5, 8, 19`: đạt — số block `.eval()`/`.train()` khớp đúng (`19/0`, `14/5`, `11/8`, `0/19`); `running_mean`/`running_var` tại `features[0]` không đổi (`0,00e+00`) ở `u=0, 5, 8` và có cập nhật ở `u=19`, còn `features[18]` chỉ cố định ở `u=0` và cập nhật ở `u=5, 8, 19`. Chưa chạy huấn luyện `cv_5fold_u0/u5/u8` trên GPU và chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chờ người dùng chạy GPU 3 lệnh `cv_5fold_u0`, `cv_5fold_u5`, `cv_5fold_u8` (`--split-file ai/outputs/logs/cv_5fold/split.csv`); chưa commit/push.

### 2026-12-06 — Đổi tên `cv_p7_full` → `cv_5fold` và cập nhật `model_eval.ipynb` sang 5-fold CV

**Yêu cầu:** Xác minh ánh xạ 7 bộ về 3 người thật (`S1={1,6}`, `S2={2,4,7}`, `S3={3,5}`), chốt dùng CV 5-fold (`cv_5fold`) làm đánh giá chính trong `model_eval.ipynb` (bỏ LOSO), đổi tên `cv_p7_full` → `cv_5fold`.
**Thay đổi:**
- Đổi tên `ai/outputs/logs/cv_p7_full` → `ai/outputs/logs/cv_5fold` (`28` file) và `ai/outputs/checkpoints/cv_p7_full` → `ai/outputs/checkpoints/cv_5fold` (`30` file `.pt`).
- `ai/notebooks/postprocessing_eval.ipynb`, `CLAUDE.md`, `ai/README.md`: đổi tham chiếu `cv_p7_full` thành `cv_5fold`.
- `ai/notebooks/model_eval.ipynb`: viết lại `13` cell chỉ đánh giá `cv_5fold` (`baseline` vs `radar_specaug`, 3 seed `0, 1, 2`), bỏ LOSO và Wilcoxon, ghi rõ bộ dữ liệu thu từ 3 người / 7 phiên thu (`679` trial / `3 202` cửa sổ).
**Kiểm tra:**
- `Select-String` toàn repo xác nhận không còn tham chiếu `cv_p7_full` sót trong `.py`, `.ipynb`, `.md`.
- Chạy in-process toàn bộ `6/6` code cell của `ai/notebooks/model_eval.ipynb`: **đạt trong 9,16 s, 0 cảnh báo**, lưu sẵn bảng và `4` hình PNG inline (`radar_specaug` Macro 5-fold: `F1 = 0,9191 ± 0,0354`, `ROC-AUC = 0,9843 ± 0,0106`, `AP = 0,9716 ± 0,0169`; Pooled 3 seed: `F1 = 0,9184 ± 0,0072`). Chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chờ thực nghiệm Chương 4 trên người thứ 4 (chưa nằm trong tập train) với Raspberry Pi + XM125; chưa commit/push.

### 2026-12-05 — Bổ sung quy tắc văn phong và trình bày vào `AGENTS.md` (repo + toàn máy)

**Yêu cầu:** Rà soát mục lục Chương 1–4 báo cáo đồ án đối chiếu với mã nguồn và 7 tài liệu PDF tham khảo (5 bài báo + 2 báo cáo KLTN khóa trước); lưu quy tắc văn phong khách quan, trực diện, kết hợp văn xuôi và bảng đối chiếu qua `/learn`.
**Thay đổi:**
- `AGENTS.md`: cập nhật mục `## 3. Văn phong và nguyên tắc trả lời` (thêm 3 quy tắc mở đầu trực diện, trình bày linh hoạt văn xuôi/bảng và phân tách phạm vi kiểm chứng).
- `C:\Users\HP\.gemini\config\AGENTS.md`: tạo và đồng bộ đầy đủ 6 quy tắc văn phong/trình bày cho toàn máy.
- `raspberry_pi/CLAUDE.md`: cập nhật nhật ký phiên.
**Kiểm tra:** Đọc lại cả hai tệp `AGENTS.md` xác nhận nội dung khớp đề xuất đã phê duyệt; chạy đo kiểm chứng tác động của cắt phân vị 1–99 % trên 2 bản ghi thật (`17-12-14`, `14-32-51`, 398 cửa sổ). Không sửa mã nguồn runtime hay chạy test phần cứng Raspberry Pi/radar.
**Còn dở:** Chờ người dùng chốt khung mục lục cuối và viết nội dung chi tiết các chương; chưa commit/push.

### 2026-12-04 — Tạo bảng tính Excel kế hoạch & ghi nhận thực nghiệm 1 giờ real-time (`docs/Thuc_Nghiem_1h_RaspberryPi.xlsx`)

**Yêu cầu:** Tạo file hệ thống hóa kịch bản thực nghiệm chạy real-time liên tục 1 giờ trên Raspberry Pi (đo phát hiện ngã/báo nhầm, tốc độ xử lý DSP & suy luận, tài nguyên Pi 4, độ trễ mạng/SIM/pre-alarm).
**Thay đổi:**
- Tạo `docs/Thuc_Nghiem_1h_RaspberryPi.xlsx` (6 sheet liên kết công thức tự động: `1_Tong_Quan_1h`, `2_Kich_Ban_Nga_ADL`, `3_DSP_va_Suy_Luan`, `4_Tai_Nguyen_Pi4`, `5_Mang_IoT_va_SIM`, `6_Huong_Dan_Lenh_Pi`).
- `raspberry_pi/CLAUDE.md`: thêm nhật ký phiên.
**Kiểm tra:** Kiểm tra OOXML bằng `zipfile` + `xml.etree.ElementTree`: **đạt** (file 24 852 byte, đủ 6 sheet, 150/150 công thức hợp lệ không `#REF!` hay lệch tên sheet). Chưa nhập số liệu thực nghiệm trên Pi/radar thật.
**Còn dở:** Chờ người dùng chạy phiên 1 giờ trên Raspberry Pi 4 + XM125 thật để điền số liệu vào file Excel; chưa commit/push.

### 2026-12-04 — Thêm cảnh báo 2 giai đoạn `PRE_ALARM_SECONDS = 10.0 s` (hủy cục bộ không báo lên app)

**Yêu cầu:** Bổ sung đếm ngược pre-alarm `10 s` khi phát hiện ngã (giữ nguyên kiểu còi): bật còi tại chỗ ngay, nếu nhấn nút tắt `BCM16` (hoặc phím `s`) trong `10 s` thì hủy cục bộ không gửi MQTT/FCM/SIM; hết `10 s` mới báo lên app/SIM.
**Thay đổi:**
- `raspberry_pi/src/config.py`: thêm `PRE_ALARM_SECONDS = 10.0`.
- `raspberry_pi/src/alert/manager.py`: `AlertManager` thêm `pre_alarm_sec`, `_trigger_fall()`, `_flush_pending_fall()`, `_net_state()`; hủy trong pre-alarm chỉ tắt còi tại `_act_q`, không phát `fall`/`silence`/`device/alert_ack` sang `_net_q`.
- `raspberry_pi/src/alert/gpio.py`, `src/workers.py`, `src/main.py`: log rõ pre-alarm trên `ConsoleActuators`, thêm cờ `--pre-alarm` (chạy thật/mô phỏng dùng `config.PRE_ALARM_SECONDS`, phát lại mặc định `0.0`).
- `raspberry_pi/tests/test_runtime.py`: thêm 4 test (`test_pre_alarm_cancelled_locally_never_notifies_network`, `test_pre_alarm_escalates_to_network_after_timeout`, `test_pre_alarm_power_off_cancels_before_network`, `test_pre_alarm_defaults_and_cli_override`).
- `raspberry_pi/README.md`, `raspberry_pi/CLAUDE.md`: cập nhật cấu hình cố định và tài liệu vận hành.
**Kiểm tra:** Chạy 6 file unit test (`test_runtime`, `test_iot_core2`, `test_delivery`, `test_export_windows`, `test_hardware_check`, `test_sim`): **90/91 đạt** (tất cả 4 test pre-alarm đạt; 1 lỗi có sẵn tại `test_policy_and_model_paths_survive_package_move` do `models/mobilenet_v2_radar_final.policy.json` đã bị xóa trong working tree trước đó). Chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chờ kiểm thử trực tiếp nút BCM16/còi và app trên Pi thật với `PRE_ALARM_SECONDS=10.0`; chưa commit/push.

### 2026-12-04 — Chuẩn hóa hệ thống README liên kết cho GitHub (`README.md`, `ai/`, `raspberry_pi/`, `mobile_app/`)

**Yêu cầu:** Trình bày lại các file `README.md` theo văn phong kỹ thuật, khách quan, dễ hiểu, không cảm thán; `README.md` gốc có mục lục tổng quan và liên kết hai chiều tới `README.md` riêng của `ai/`, `raspberry_pi/` và `mobile_app/`.
**Thay đổi:**
- `README.md` (gốc): viết lại tổng quan hệ thống, bảng thông số radar/DSP/model, sơ đồ `mermaid`, mục lục, bảng liên kết 3 phân hệ, cấu trúc thư mục, lệnh kiểm thử và quy ước Git/giới hạn hiện tại.
- `ai/README.md` (mới) & `mobile_app/README.md` (mới): bổ sung thanh điều hướng, mục lục, cấu trúc mã nguồn, hướng dẫn cài đặt/chạy/đóng gói APK và liên kết tài liệu chi tiết trong `FallDetectApp/docs/`.
- `raspberry_pi/README.md` & `mobile_app/FallDetectApp/README.md`: cập nhật theo cấu hình thực tế mới nhất (`mobilenet_v2_radar_live_v3.pt`, `0.6 / K=3 / 3.0 s`, `npm test`), bổ sung mục lục và thanh điều hướng.
**Kiểm tra:** Chạy script Python `check_readmes.py` kiểm tra toàn bộ 5 file README: **đạt 100%** (56 liên kết tương đối hợp lệ và không bị `.gitignore`, 22 anchor mục lục khớp slug GitHub, 0 dấu `!` hoặc emoji trong văn xuôi). Chưa thử trên phần cứng Raspberry Pi/radar thật.
**Còn dở:** Chờ người dùng rà soát và `git commit`/`git push` lên GitHub; chờ nghiệm thu thực địa `v3` trên Pi/XM125 thật.

### 2026-12-04 — Chốt cấu hình `mobilenet_v2_radar_live_v3.pt` (`0.6 / K=3 / cd=3.0`) vào Pi & đánh giá kết quả `model_eval.ipynb`

**Yêu cầu:** Chốt bộ tham số `0.6 / K=3 / cooldown=3.0 s` cho `mobilenet_v2_radar_live_v3.pt` vào `src/config.py` và `.policy.json`; giải thích cơ sở khoa học chọn `stride = 0.5 s`; đọc và nhận xét kết quả vừa `Run All` ở `ai/notebooks/model_eval.ipynb`.
**Thay đổi:**
- `raspberry_pi/models/mobilenet_v2_radar_live_v3.policy.json`: cập nhật `threshold=0.6`, `consecutive=3`, `cooldown_sec=3.0`, `objective="balanced_accuracy_k3_plateau"`, cùng `selection_metrics` trên 136 trial `val` (`BA=0.9282`, `event_recall=0.9041` (`66/73`), `nonfall_alarm_trials=3`, `false_alarms=3`, `median_latency_sec=2.4`).
- `raspberry_pi/src/config.py`: trỏ `MODEL_PATH = "models/mobilenet_v2_radar_live_v3.pt"`, `FALL_THRESHOLD = 0.6`, `CONFIRM_WINDOWS = 3`, `COOLDOWN_SECONDS = 3.0`.
- `raspberry_pi/CLAUDE.md`: cập nhật mục cố định `## Cấu hình hiện tại` và thêm nhật ký phiên.
**Kiểm tra:**
- `resolve_runtime_settings` cho `mobilenet_v2_radar_live_v3.pt` (`stride_frames=5, window_frames=64, frame_rate_hz=10.0`): đạt — trả đúng `{'threshold': 0.6, 'consecutive': 3, 'cooldown_sec': 3.0}`.
- Unit test 6 file không dùng loopback socket (`test_runtime.py`: 29/29; `test_delivery`, `test_export_windows`, `test_hardware_check`, `test_iot_core2`, `test_sim`: 58/58): **87/87 đạt**.
- Kiểm tra toàn bộ output đã `Run All` trong `ai/notebooks/model_eval.ipynb`: 6/6 code cell chạy sạch không lỗi, đủ bảng + 4 hình PNG lưu inline. Chưa thử `v3` trên phần cứng Raspberry Pi/radar XM125 thật.
**Còn dở:** Chờ test thực tế `v3` (`0.6 / K=3 / 3.0`) trên Raspberry Pi + radar XM125 thật; chưa commit/push.

### 2026-12-04 — Tinh gọn `ai/notebooks/model_eval.ipynb` (13 cell, 5 chỉ số cốt lõi, Confusion Matrix `seed 1`)

**Yêu cầu:** Tinh gọn `ai/notebooks/model_eval.ipynb` cho súc tích, dễ hiểu, bớt ngộp số liệu, tham khảo chuẩn trình bày các bài báo radar fall detection 2021–2025 và vẽ Confusion Matrix trên 1 seed để số đếm nguyên.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: rút gọn từ 17 cell xuống **13 cell** (7 markdown ngắn + 6 code cell); bỏ Brier/ECE/Reliability/MCC/Cluster Bootstrap/bảng đối chiếu ngưỡng `val` và không đọc lại 21 file `.pt`; giữ 5 chỉ số chuẩn bài báo (**Accuracy, Sensitivity, Specificity, Precision/F1, ROC-AUC/AP**), gom gọn 2 bảng chính (Ablation + LOSO vs CV), vẽ ROC/PR ± 1 SD theo 7 người, Confusion Matrix trên **`seed 1`** (số nguyên: `TN=2139, FP=63, FN=134, TP=866`), và biểu đồ lỗi theo `activity_type`.
**Kiểm tra:**
- Chạy kiểm chứng in-process toàn bộ 6 code cell (`nbformat 4.5`, 13 cell): **đạt trong 25,43 s, 0 cảnh báo**; đủ `3 202` cửa sổ (`31,2%` ngã) / `679` trial / `7` người; Ablation LOSO `radar_specaug` vs `baseline` cải thiện 7/7 người (`p = 0,0156`) trên Accuracy/Specificity/F1/ROC-AUC và 6/7 người (`p = 0,0312`) trên Sensitivity; chưa test trên phần cứng Pi/radar thật.
**Còn dở:** Người dùng mở `ai/notebooks/model_eval.ipynb` bấm **Run All** để lưu bảng và hình vẽ vào file `.ipynb`; chưa commit/push.

### 2026-12-03 — Tái cấu trúc `ai/notebooks/model_eval.ipynb` theo chuẩn khoa học / KLTN

**Yêu cầu:** Sắp xếp lại trình tự đánh giá trong `ai/notebooks/model_eval.ipynb` cho đúng cơ sở khoa học, viết giải thích dạng gạch đầu dòng dễ đọc (nêu rõ từng cell tính gì, phản ánh điều gì và cách dùng trong báo cáo KLTN).
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: viết lại thành 17 cell (9 markdown gạch đầu dòng + 8 code cell), bỏ mô tả cũ về replay `0,5 s` và chuẩn hóa mạch đánh giá 8 mục: (1) Thống kê dữ liệu; (2) Loss hội tụ/overfit; (3) Bảng Ablation `baseline` vs `radar_specaug` (Macro 7 người, tính TB 3 seed mỗi người trước, kèm số người cải thiện `/7` + Wilcoxon); (4) So sánh giao thức `LOSO` vs `CV` (Macro + Pooled + Cluster Bootstrap 95% CI 2 000 lần theo `trial_id`); (5) ROC-AUC, Average Precision (`average_precision_score`), Brier/ECE & Reliability Diagram; (6) Chi tiết 7 người tại ngưỡng cố định `0,5` (`argmax` của `CrossEntropyLoss` không trọng số), Confusion Matrix (%) và đối chiếu độ bất ổn ngưỡng `val` (`0,113–0,742`, `std = 0,1806`); (7) Phân tích lỗi theo `activity_type` kèm số trial; (8) Thảo luận giới hạn/KLTN.
**Kiểm tra:**
- Chạy kiểm chứng in-process toàn bộ 8 code cell (`nbformat 4.5`, 17 cell): **đạt trong 16,55 s, 0 cảnh báo**; đủ 3 202 cửa sổ `selected = 1` / 679 trial / 7 người; Macro LOSO `radar_specaug` (`0,5`) đạt `F1 = 0,8890 ± 0,0571`, `ROC-AUC = 0,9771 ± 0,0204`, `AP = 0,9607 ± 0,0287`; Ablation cải thiện 7/7 người (`p = 0,0156`) trên F1, ROC-AUC, AP, Specificity, Brier, ECE và 6/7 người (`p = 0,0312`) trên Recall; chưa test trên phần cứng Pi/radar thật.
**Còn dở:** Người dùng mở `ai/notebooks/model_eval.ipynb` chạy **Run All** (~17 s) để lưu kết quả bảng và hình vẽ inline vào file `.ipynb`; chưa commit/push.

### 2026-12-03 — Đánh giá `mobilenet_v2_radar_live_v3.pt` (`val` p1–p7, 5 bản `test` & phòng trống)

**Yêu cầu:** Phân tích model final mới train `mobilenet_v2_radar_live_v3.pt` (`best_epoch=8`, `live_weight=2.0`, train từ `processed_live_v3`).
**Thay đổi:**
- Tạo `models/mobilenet_v2_radar_live_v3.policy.json` gắn `checkpoint_sha256` của `mobilenet_v2_radar_live_v3.pt` (`threshold=0.3`, `consecutive=2`, `cooldown_sec=5.0` chọn theo `balanced_accuracy` trên `val` p1–p7). Chưa đổi `src/config.py`.
**Kiểm tra:**
- `val` p1–p7 (`136` trial, stride `0.5 s`): policy tự chọn `0.3 / K=2 / cd=5.0` đạt `BA=0.9329`, `69/73` fall (`0.9452`), `5/63` nonfall báo nhầm (`6` FA, thấp hơn `v2` đạt `BA=0.9658`, `0/63` FA).
- Replay 5 bản ghi tập `test` (`14-32-51`, `16-56-37`, `17-12-14`, `17-19-58`, `17-42-56_kote`):
  - Dưới policy `val` (`0.3 / K=2 / cd=5.0`, quá lỏng): bắt **`3/3`** ngã nhưng **`5` báo nhầm** (`17-19-58` ×1, `17-42-56_kote` ×4).
  - Dưới luật `K=3` (`0.7 / K=3 / cd=3.0` hoặc `0.55 / K=3 / cd=3.0`): bắt **`3/3` ngã** (lấy lại được ngã #1 `14-32-51` lúc `55.4 s` với 4 cửa sổ liên tiếp `0.79–0.98`; ngã #2 `144.9 s`; `17-12-14` `44.4 s`) và chỉ còn **`3` báo nhầm** (diệt được FA#2 `76.9 s` của `17-42-56_kote`, còn `17-19-58` ×1 và `17-42-56_kote` ×2; `16-56-37` 0 nhầm `P_max=0.301`) — tốt nhất trong các bản (`old`: `3/3, 5 FA`; `v1`/`v2`: `2/3, 4 FA`).
- Phòng trống `22-06-26` (0–840 s, 834 cửa sổ): sạch hoàn toàn `0` báo nhầm (`P_max=0.1486`, `P_p99=0.0293`, `0` cửa sổ ≥ 0.5).
**Còn dở:** Chờ người dùng chốt dùng `v3` (với `0.7/K=3/cd=3.0` hay giữ `v2`) trong `src/config.py`, rồi chạy đợt thực nghiệm mới độc lập trên Pi thật; chưa commit/push.

### 2026-12-03 — Sửa `ai/notebooks/model_eval.ipynb` chấm đủ toàn bộ 3.202 cửa sổ

**Yêu cầu:** Sửa Cell 7 & Cell 9 của `ai/notebooks/model_eval.ipynb` để chấm đầy đủ 3.202 cửa sổ `selected == 1` thay vì chỉ 2.728 cửa sổ trùng lưới replay 0.5 s của Pi.
**Thay đổi:**
- `ai/notebooks/model_eval.ipynb`: cập nhật Cell 6 (mô tả), Cell 7 và Cell 9 đọc trực tiếp `radar_specaug_s1_stream_probs.csv` + `base` (`pp.load_bundle`) giống Cell 3 thay vì lấy từ `de.run_protocol()` (vốn bỏ 474 window của trial dài `3.2 s` ở `p6, p7` do không chia hết cho 5 frame); xóa output cũ ở Cell 7 & 9 để tránh hiển thị số cũ.
**Kiểm tra:**
- Chạy kiểm chứng in-process toàn bộ code cell của `model_eval.ipynb`: đạt — Cell 7 chấm đủ **3.202 cửa sổ** (`p6`: 471 cửa sổ, tỷ lệ ngã `38.43%`; `p7`: 492 cửa sổ, tỷ lệ ngã `32.11%`; gộp OOF **ROC-AUC = 0.9764**, **PR-AUC = 0.9585**); Cell 9 khớp tuyệt đối Cell 3 (`3.202` window, `Acc = 0.9291`, `Prec = 0.8972`, `Rec = 0.8730`, `F1 = 0.8849`).
- `jupyter nbconvert --execute` treo ZMQ socket trong sandbox Windows nên chưa tự lưu hình PNG mới vào `.ipynb`.
**Còn dở:** Người dùng mở `ai/notebooks/model_eval.ipynb` bấm Run All (~3 s) để lưu hình ROC/PR và confusion matrix mới; chưa commit/push.

### 2026-12-03 — Chuẩn bị pipeline train `mobilenet_v2_radar_live_v3.pt` (nonfall stride 6.4 s + `--live-weight 2.0`)

**Yêu cầu:** Điều chỉnh pipeline để train model final `v3` theo Kiểu A (`nonfall-stride = 6.4 s` không chồng lấp, `hard-stride = 0.5 s` + `fall-stride = 1.0 s` nhân trọng số loss `2.0×`, giữ nguyên `val` = 20% `p1–p7`) và soạn lệnh `git push` + lệnh train trên PC CUDA.
**Thay đổi:**
- `ai/notebooks/scripts/build_live_dataset.py`: thêm cờ `--hard-stride`, `--fall-stride`, `--nonfall-stride` truyền sang `export_windows.py` và lưu `live_strides` vào `dataset.json`.
- `ai/notebooks/scripts/spectrogram_dataset.py`: thêm tham số tùy chọn `sample_weights` (mặc định `None` giữ nguyên trả 2-tuple `(x, y)` không ảnh hưởng CV/LOSO/notebook).
- `ai/notebooks/scripts/train_model.py`: thêm `--live-weight` (mặc định `1.0`, chỉ dùng cùng `--final`), `compute_sample_weights()` áp trọng số cho `hard_negative` và `fall` live, hỗ trợ weighted cross-entropy trong `run_epoch()` và lưu `live_weight` vào checkpoint `.pt`.
- `.gitignore`: đổi `ai/data/processed_live/` → `ai/data/processed_live*/`.
**Kiểm tra:**
- `build_live_dataset.py --export --hard-stride 0.5 --fall-stride 1.0 --nonfall-stride 6.4 --out ai/data/processed_live_v3`: đạt — `3.738` cửa sổ (`3.202` gốc p1–p7 + `536` live gồm `30 fall`, `120 hard_negative`, `386 nonfall`, trong đó `22-06-26` = `160 nonfall`).
- Kiểm chứng `compute_sample_weights` + `SpectrogramDataset` + `run_epoch` trên CPU: đạt (`fit_df = 3.072`, `val_df = 666 / 136 trial` 0 live, đúng `150` mẫu có `w = 2.0`, tỷ lệ hiệu dụng `2.368 / 854 = 2.77 : 1`); `test_export_windows.py` đạt 4/4.
**Còn dở:** Chờ người dùng push lên GitHub để PC CUDA train `mobilenet_v2_radar_live_v3.pt`, sau đó tìm lại `.policy.json` trên `val` và so sánh với `v2` trên 5 bản ghi + 840 s phòng trống `22-06-26` (chưa thử trên Pi/radar thật).

### 2026-12-02 — Cập nhật `config.py` sang `_live_v2` (`0.7 / 3 / 3.0`) & replay 5 bản ghi tập `test`

**Yêu cầu:** Chỉnh cấu hình đầu ra theo policy mới (`0.7 / K=3 / cooldown=3.0`) và chạy replay trên 5 bản ghi tập `test`.
**Thay đổi:**
- `src/config.py`: `MODEL_PATH = "models/mobilenet_v2_radar_live_v2.pt"`, `FALL_THRESHOLD = 0.7`, `CONFIRM_WINDOWS = 3`, `COOLDOWN_SECONDS = 3.0`.
- `CLAUDE.md`: cập nhật phần cố định cấu hình hiện tại.
**Kiểm tra:**
- Replay 5 bản ghi tập `test` (`14-32-51`, `16-56-37`, `17-12-14`, `17-19-58`, `17-42-56_kote`):
  - `mobilenet_v2_radar.pt` (`0.55/3/0`): bắt `3/3` ngã, **5 báo nhầm** (`16-56-37`, `17-19-58`, `17-42-56_kote` ×3).
  - `mobilenet_v2_radar_live.pt` (`0.5/3/3` và `0.55/3/0`): bắt `2/3` ngã (sót ngã 1 `14-32-51`), **4 báo nhầm** (`17-19-58`, `17-42-56_kote` ×3).
  - `mobilenet_v2_radar_live_v2.pt` (`0.7/3/3` và `0.55/3/3`): bắt **`2/3` ngã** (bắt ngã 2 `14-32-51` lúc `144.4 s` và `17-12-14` lúc `43.9 s`; sót ngã 1 `14-32-51` dù `P_max=0.951` do `P` ngắt quãng `0.951 → 0.316 → 0.007 → 0.724 → 0.871 → 0.468`, tối đa 2 cửa sổ liền ≥ 0.7), **4 báo nhầm** (hết sạch báo nhầm `16-56-37` với `P_max=0.079`, vẫn báo nhầm `17-19-58` lúc `36.9 s` và `17-42-56_kote` 3 lần lúc `31.4 / 76.9 / 127.4 s`).
- `python -m src.main 2026-11-29_17-12-14 --multiprocess`: đạt, nạp đúng policy `{'threshold': 0.7, 'consecutive': 3, 'cooldown_sec': 3.0}`, báo `43.9 s` (`P=0.999`).
- Unit tests 6 file không dùng mạng (`test_delivery`, `test_export_windows`, `test_hardware_check`, `test_iot_core2`, `test_runtime`, `test_sim`): **87/87** đạt; bỏ qua `test_mqtt_transport.py` (treo khi mở loopback socket trong sandbox).
**Còn dở:** Chưa thử trên Raspberry Pi/radar XM125 thật; cần kiểm tra nguyên nhân `_live_v2` vẫn sót ngã 1 `14-32-51` và còn báo nhầm mạnh trên `17-19-58`, `17-42-56_kote`; chưa commit/push.

### 2026-12-02 — Tìm bộ quy tắc hậu xử lý cho `mobilenet_v2_radar_live_v2.pt`

**Yêu cầu:** Chạy tìm lại bộ quy tắc hậu xử lý `(threshold, consecutive, cooldown_sec)` cho model final mới `mobilenet_v2_radar_live_v2.pt` (`best_epoch=8`, train từ `ai/data/processed_live/`).
**Thay đổi:**
- Tạo `models/mobilenet_v2_radar_live_v2.policy.json` gắn `checkpoint_sha256` của `mobilenet_v2_radar_live_v2.pt` (`threshold=0.7`, `consecutive=3`, `cooldown_sec=3.0`).
**Kiểm tra:**
- Chạy inference nhịp Pi (stride 0.5 s) trên toàn bộ **136 trial `val`** của checkpoint (`2.496` cửa sổ; 73 `fall`, 63 `non-fall` từ p1–p7) + dò lưới `DEFAULT_SEARCH` (63 cấu hình, tối ưu `balanced_accuracy`): chọn **`threshold=0.7, consecutive=3, cooldown_sec=3.0`** đạt `balanced_accuracy=0.9658`, `event_recall=0.9315` (`68/73` fall), `nonfall_alarm_rate=0.0` (`0/63` báo nhầm, `0` false alarm), `median_latency_sec=2.4 s`. (Tham khảo `search_trial_f1` chọn `0.6092 / K=2 / cooldown=0.0`, `F1=0.9660`, `71/73` fall, `3/63` báo nhầm).
- Xác minh `runtime_policy.resolve_runtime_settings` nạp đúng `(0.7, 3, 3.0)` cho `mobilenet_v2_radar_live_v2.pt`; `tests/test_runtime.py` đạt 29/29.
**Còn dở:** Chưa replay trên 5 bản ghi tập `test` (`14-32-51`, `16-56-37`, `17-12-14`, `17-19-58`, `17-42-56_kote`); chưa trỏ `src/config.py` sang `_live_v2` và chưa thử trên phần cứng Raspberry Pi/radar thật.

### 2026-12-02 — Gán nhãn 7 bản ghi mới, giữ toàn bộ live trong `train_final` & tạo `AGENTS.md`

**Yêu cầu:** Gán nhãn 7 bản ghi mới từ Pi, sửa lỗi `train_final` đẩy nhầm 36/44 mẫu âm khó sang `val` khiến `mobilenet_v2_radar_live.pt` dừng sớm ở epoch 4, và tạo quy tắc `/learn` (`AGENTS.md`).
**Thay đổi:**
- `recordings/labels.json`: gán nhãn 7 bản ghi mới — `train`: `21-44-54` (ngã), `22-26-59` (ngã), `22-06-26` (không ngã 17 phút), `22-52-16` (báo nhầm), `00-22-09_kote` (báo nhầm), `17-33-03_kote` (báo nhầm); `test`: `17-42-56_kote` (báo nhầm).
- `src/tools/export_windows.py`: hỗ trợ tìm `.npy`/`.csv` trong thư mục `_kote` (`find_recording_file`) và `lookup_prob(tol=0.2s)` để không sót mẫu âm khó khi bản ghi bị hụt frame.
- `ai/notebooks/scripts/train_model.py`: sửa `train_final()` giữ toàn bộ trial `*_live_*` trong `train` (chỉ tách 20% `val` từ p1–p7).
- `AGENTS.md` (gốc repo): quy tắc luôn đọc `CLAUDE.md` đầu phiên và tự cập nhật nhật ký `raspberry_pi/CLAUDE.md` cuối phiên.
**Kiểm tra:** `test_export_windows.py` 4/4 đạt; `build_live_dataset.py --export` tạo `ai/data/processed_live/` = **4.118** cửa sổ (`1.030 fall` + `3.088 non-fall`, trong đó live `train` có `30 fall`, `120 âm khó`, `766 không ngã`); tập `test` giữ riêng 5 bản ghi (`203` cửa sổ).
**Còn dở:** Chờ push lên GitHub để PC CUDA train lại `mobilenet_v2_radar_live_v2.pt` rồi replay kiểm tra trên 5 bản ghi `test`.

### 2026-12-02 — Push `raspberry_pi/` (bản ghi mới + model `_live`)

**Yêu cầu:** push thư mục `raspberry_pi` vì có thêm bản ghi. Commit gồm 7 bản ghi chưa nhãn (`2026-11-29_21-44-54`, `2026-12-01_22-06-26`, `22-26-59`, `22-52-16`, `2026-12-02_00-22-09_kote`, `17-33-03_kote`, `17-42-56_kote`; `.png` vẫn bị ignore), `models/mobilenet_v2_radar_live.pt` (để khớp `config.MODEL_PATH`), `src/config.py`, `CLAUDE.md`. Rebase lên `origin/main` (commit 9463568 chỉ có `ai/`) rồi push thẳng `main`. Lưu ý: 3 thư mục `_kote` có tên khác tên file bên trong (`<giờ>.npy`) → `export_windows`/phát lại theo tên thư mục cần đổi tên cho khớp trước khi gán nhãn. Chưa gán nhãn các bản ghi này.

### 2026-12-02 — Đưa model mới `mobilenet_v2_radar_live.pt` vào `models/` (giữ model cũ làm backup)

**Yêu cầu:** lấy model mới từ GitHub (commit 9463568, `ai/outputs/checkpoints/mobilenet_v2_radar_live.pt`) về chạy trên Pi, giữ model cũ. Repo sparse nên dùng `git fetch` + `git show origin/main:ai/outputs/checkpoints/mobilenet_v2_radar_live.pt > models/mobilenet_v2_radar_live.pt` (đúng 9181387 byte; không checkout `ai/`, chưa merge commit). `config.MODEL_PATH` → `_live`; file cũ không đổi. Checkpoint mới không có threshold/consecutive → dùng config (0.55, K=3).
**So sánh trên 4 bản ghi tập test (không có trong train của model mới), luật 0.55 + K=3:** cũ: bắt 3/3 ngã, báo nhầm 2 (16-56-37 lúc 33.9, 17-19-58 lúc 37.4). Mới: **bỏ sót ngã 1 của 14-32-51** (~51 s; P 0.63/0.50/…/0.56/0.38, cũ 0.80/…/0.62/0.89/0.74 vừa đủ báo), bắt ngã 2 (144.9) và 17-12-14 (43.9); hết báo nhầm 16-56-37 (P max 0.92, không đủ 3 liền), **vẫn báo nhầm 17-19-58** (36.9). Chỉ 4 bản ghi → chưa kết luận. Phát lại 17-12-14 qua 3 process với model mới: báo 43.9 s đúng; `tests/` 92/92. Chưa thử radar thật; chưa chạy 4 bản ghi mới (21-44-54, 22-06-26, 22-26-59, 22-52-16). Chưa commit.

### 2026-12-01 — Vì sao `2026-12-01_22-06-26.png` toàn đốm vàng (không phải lỗi radar)

**Nguyên nhân:** `src/tools/plot_recording.py` đặt thang màu = percentile 1–99% của CẢ bản ghi. Bản ghi 1033.8 s này ~94% thời gian phòng trống (chuyển động chỉ 1.3% thời gian, người vào ~950 s) → ngưỡng 99% chỉ 51.7 dB (= nền + 5 dB) thay vì ~65–67 dB như bản ghi khác → nhiễu nền bình thường bị tô vàng.
**Dữ liệu radar bình thường:** nhiễu nền 46.5 dB ổn định suốt 17 phút (bản khác 46.7–47.2), |IQ| max 888 (không bão hòa), 10338 frame = 1033.8 s (không mất frame). Vẽ lại đoạn 900–1033 s với thang cố định 38.7–66.5 dB → giống các bản khác. Model không bị ảnh hưởng (chuẩn hóa từng cửa sổ riêng). Phòng trống 0–840 s: P max 0.72, chuỗi dài nhất ≥0.55 là 2 cửa sổ → K=3 không báo (K=2 sẽ báo nhầm 1 lần). Chưa sửa `plot_recording.py` (đề xuất thang màu theo nhiễu nền), chưa gán nhãn 3 bản ghi mới.

### 2026-12-01 — Pull 3 commit mới về Pi (chỉ thư mục `raspberry_pi`)

**Yêu cầu:** lấy commit mới từ GitHub nhưng chỉ phần `raspberry_pi`. Repo trên Pi đã là partial clone `blob:none` + sparse checkout `raspberry_pi` → `git pull --ff-only origin main` (02d9645 → cbb8486) chỉ cập nhật `raspberry_pi/`, không tải `ai/` (72 file thay đổi bên đó). 3 bản ghi chưa commit (`2026-11-29_21-44-54`, `2026-12-01_22-06-26`, `2026-12-01_22-26-59`) giữ nguyên, chưa có nhãn.
**Kiểm tra trên Pi sau pull:** `tests/` 92/92 đạt; chạy `--mock --console --keyboard` 20 s, q thoát bình thường (cấu trúc `alert/mqtt/`, `alert/sim/` mới chạy được trên Pi). Chưa thử GPIO/MQTT/SIM thật sau khi tách thư mục.

### 2026-12-01 — Cắt cửa sổ theo stride riêng từng nhóm trong `export_windows.py`

**Yêu cầu:** Xuất cửa sổ bổ sung từ bản ghi thực tế với stride riêng: `hard_negative` (âm khó báo nhầm) `0.5 s`, `fall` `1.0 s`, `nonfall` thường `3.2 s`.
**Thay đổi:**
- `src/tools/export_windows.py`: tách `classify_window()`, `select_windows()`, thêm cờ `--hard-stride` (0.5 s), `--fall-stride` (1.0 s), `--nonfall-stride` (3.2 s), tránh trùng/sát `hard_negative` khi lấy mẫu `nonfall`, bổ sung cột `event_time_sec`, `event_start_sec`, `event_end_sec` vào `windows.csv`, dọn `npy/` trước khi xuất lại.
- `tests/test_export_windows.py`: thêm `test_select_windows_uses_per_kind_strides`.
**Kiểm tra:** `test_export_windows.py` + `test_runtime.py` (33/33 test đạt); chạy `export_windows.py` xuất lại `recordings/_training_windows/`: **train 200** (135 không ngã + 44 âm khó + 21 ngã), **test 113** (83 không ngã + 14 âm khó + 16 ngã). Chưa gộp vào `ai/data/` để train lại `--final`.

### 2026-12-01 — Gộp `legacy.py` vào `modem.py` và dọn file thừa (`iot_demo.py`, `configs/`)

**Yêu cầu:** Bỏ bớt các file thừa (`legacy.py`, `iot_demo.py`, `configs/radar_config.yaml` rỗng) mà không làm hỏng chức năng trên Pi và công cụ kiểm tra.
**Thay đổi:**
- `src/alert/sim/modem.py`: chuyển `identify()` và kiểm tra an toàn từ `legacy.py` vào (`send_sms` kiểm tra SĐT quốc tế + ASCII <= 160 ký tự; `call` gác máy bằng `AT+CHUP` + xác nhận `AT+CLCC`).
- Cập nhật `src/tools/hardware_check.py`, `tests/test_sim.py`, `tests/test_runtime.py`, `README.md`, `CLAUDE.md`.
- Xóa `src/alert/sim/legacy.py`, `src/tools/iot_demo.py`, `configs/radar_config.yaml` (và thư mục `configs/` rỗng).
**Kiểm tra:** 91/91 unit test đạt (86 test trong sandbox + 5 test loopback MQTT trong `test_mqtt_transport.py`); kiểm tra import toàn bộ module thành công. Chưa thử trên phần cứng Raspberry Pi/A7680C thật sau khi gộp `AT+CHUP`/`AT+CLCC` vào `modem.py`.

### 2026-11-30 — Tách `src/alert/` thành subpackage `mqtt/` và `sim/`

**Yêu cầu:** Phân chia `src/alert/` (trước có 14 file ngang hàng) cho trực quan theo chức năng mà giữ nguyên toàn bộ hành vi runtime trên Pi (chọn Phương án A).
**Thay đổi:**
- Giữ ở `src/alert/`: `manager.py`, `alarm_rules.py`, `gpio.py`, `network.py`, `wifi_monitor.py`, `keyboard.py`.
- Tạo `src/alert/mqtt/` (`__init__.py`, `client.py` ← `mqtt.py`, `bridge_ack.py`, `alert_delivery.py`).
- Tạo `src/alert/sim/` (`__init__.py`, `modem.py` ← `sim_modem.py`, `internet.py` ← `sim_internet.py`, `sms_alert.py` ← `sim_alert.py`, `sms_network.py`, `legacy.py` ← `sim.py`).
- Cập nhật import trong `src/alert/`, `src/workers.py`, `src/tools/hardware_check.py`, `tests/` và tài liệu `README.md`/`CLAUDE.md`.
**Kiểm tra:** 91/91 unit test đạt (86 test trong sandbox + 5 test loopback MQTT trong `test_mqtt_transport.py`); kiểm tra import toàn bộ module `src.alert.*`, `src.main`, `src.workers`, `src.tools.*` thành công. Chưa chạy lại trên Raspberry Pi thật sau khi tách thư mục.

### 2026-11-29 — Dọn git và push lên GitHub

**Yêu cầu:** `code_IOT/` không lên GitHub nữa nhưng giữ trên máy; push phần còn lại. Người dùng chọn: push bản ghi thô đã gán nhãn + `CLAUDE.md`, commit + push thẳng `origin/main`.
**Thay đổi:** `git rm -r --cached raspberry_pi/code_IOT` (21 file, file trên máy còn nguyên) + thêm vào `.gitignore` gốc (vẫn còn trong LỊCH SỬ git cũ). `.gitignore`: `raspberry_pi/recordings/*` trừ `labels.json` và `2026-*/` (bỏ `*.png`); `_training_windows/`, `thu1–5` vẫn chỉ trên máy. Trên PC: `python -m src.tools.export_windows` để tạo lại cửa sổ từ `.npy` + `labels.json`. README/CLAUDE.md ghi code_IOT chỉ trên máy.

### 2026-11-29 — Gán nhãn bản ghi `14-32-51` (2 ngã thật, báo đúng cả 2)

**Nhãn:** ngã 1 đỉnh 3.36 m/s lúc 51.2 s (`motion_sec=[50.5, 51.9]`, báo 54.9 s), ngã 2 đỉnh 2.39 m/s lúc 142.6 s (`[141.9, 143.0]`, báo 144.4 s), cả 2 về phía radar; còn lại không ngã (128.4 s P=0.70 → âm khó). Đưa vào **test** để tập test có 3 cú ngã (trước chỉ 1). Xuất lại: **train 928 (844 + 44 âm khó + 40 ngã), test 555 (509 + 14 âm khó + 32 ngã)**. Còn chưa nhãn: thu1–thu5.

### 2026-11-29 — Chốt nhãn cuối bản ghi `17-42-52`

**Người dùng xác nhận:** khuỵu chân ngã thật ~145 s (báo 145.4 s đúng); báo 140.9 s là SAI (trước khi ngã); vệt 2.7 m/s lúc ~141.5 s không phải ngã. **Nhãn:** thêm fall `motion_sec=[144.0, 145.5]` (đỉnh 2.49 m/s lúc 145.0 s), bỏ `ignore_sec`/`pending`. Xuất lại: 17-42-52 = 255 không ngã + 21 ngã (2 cú) + 15 bỏ qua; âm khó mới 139.9–142.9 s (P cũ 0.76–1.00); cửa sổ ngã 145.9–150.4 s (P cũ 0.70→0.00). **Tổng train 928 (844 + 44 âm khó + 40 ngã), test 261 (không đổi).**

### 2026-11-29 — Phân tích + xuất thêm 2 bản ghi `17-41-28`, `17-42-52`

**17-41-28 (20.8 s, không ngã):** bước vào chậm 7.5–9.9 s (≤0.8 m/s) rồi ra → P 0.85 sau 0.5 s im, báo nhầm 11.4 s (lối tắt cũ). **17-42-52 (151.6 s):** ngã thật đỉnh 3.15 m/s lúc 15.8 s → báo đúng 17.4 s; đi lại 22–137 s không báo nhầm; cuối: chuyển động RA XA radar 138.5–140 s → báo SỚM 140.9 s ngay khi đang chuyển động (kiểu lỗi mới, không cần khoảng im); sau đó 2 vệt giống ngã 141.0–141.9 s (2.7 m/s) và 144.0–145.5 s (2.5 m/s, báo 145.4 s).
**Thay đổi:** `export_windows.py` hỗ trợ `ignore_sec` (bỏ qua cửa sổ chạm đoạn nhãn chưa rõ); `labels.json` thêm 2 bản ghi (split train), 17-42-52 `ignore_sec=[[138, 151.6]]` + mục `pending`. Xuất lại: train 908 (841 + 37 âm khó + 30 ngã), test 261 (không đổi). Ảnh mới chấm lại lệch 0.0000. `tests/` 91/91.
**Chờ người dùng:** cú ngã cuối là vệt 141.5 s hay 144.8 s; 138.5–140 s là động tác gì → rồi bỏ `ignore_sec`, gán nhãn, xuất lại.

### 2026-11-29 — Xuất dữ liệu bổ sung train từ bản ghi (`src/tools/export_windows.py`)

**Yêu cầu:** tạo ~600 cửa sổ không ngã + ~15 ngã từ bản ghi, gán nhãn nhanh. Người dùng đề xuất chọn "ngã" theo P cao trong đoạn báo; đã giải thích và dùng quy tắc theo THỜI ĐIỂM NGÃ thật thay vì P (tránh chỉ học lại điều model biết; đoạn P cao ở bản ghi không ngã = mẫu âm khó).
**Kết quả:** `python -m src.tools.export_windows` → `recordings/_training_windows/` (175 MB, git ignore): `windows.csv` (person_id=8, trial_id `fall|nonfall_live_<bản ghi>`, start_frame, npy_path, label, kind, split, recording, end_sec, prob_old_model) + `npy/` ảnh 224×224 float32 + `preview_falls.png`. Train: 623 (574 không ngã + 30 âm khó + 19 ngã, trong đó nhiều cửa sổ ngã model cũ chấm thấp); test (16:56, 17:12, 17:19): 261 (237 + 13 + 11). `labels.json` thêm `split`, `person_id`. Chấm lại ảnh xuất ra lệch ≤ 0.0001 so với lúc chạy. Test mới `tests/test_export_windows.py`; `tests/` 90/90. Chưa biết định dạng nhãn chính xác của pipeline train trên PC (`ai/`).

### 2026-11-29 — Tạo `recordings/labels.json` (nhãn thật để train lại)

**Nội dung:** 7 bản ghi hôm nay đã xác nhận: ngã thật 15:51 (đỉnh 43.4 s), 15:59 (18.7 s), 17:12 (41.5 s, ngã ra sau); không ngã + báo nhầm 16:01 (114.4), 16:33 (28.4, 60.9, 97.4), 16:56 (33.9), 17:19 (37.4). Thời điểm ngã ƯỚC LƯỢNG từ đỉnh vận tốc. Chưa rõ: `2026-11-29_14-32-51` (báo 54.9 s, 144.4 s) và thu1–thu5 → hỏi người dùng. Đề xuất giữ 16:56 + 17:19 + 17:12 làm tập kiểm tra, không đưa vào train.

### 2026-11-29 — GỠ BỎ hoàn toàn cơ chế shadow "còn người"

**Yêu cầu:** bỏ shadow, trả code về như trước khi thêm. Đã xóa `src/sensor/presence.py`, `src/alert/presence_check.py`, khối `PRESENCE_*` trong `config.py`; khôi phục message core0→1 `(seq, column)`, core1→2 `window` 6 phần tử, report `window` 7 phần tử, CSV 6 cột, JSON không còn `presence_checks`; bỏ test `PresenceShadowTests` và mục README. Bản ghi cũ có cột `dc_*` vẫn đọc được (plot dùng DictReader). Kết luận phân tích giữ ở các mục nhật ký bên dưới.

### 2026-11-29 — Bản ghi `2026-11-29_17-19-58` (đi nhanh lại gần radar, không ngã): báo nhầm, shadow cũng không cứu

**Kết quả:** chuyển động nhanh về phía radar 33.9–34.4 s (|v| 2.5 m/s) rồi im → P 0.52→1.00, báo 37.4 s (lối tắt cũ). Shadow: DC tăng ở 39.9–41.4 s dù không có Doppler (1.6 m: 31→69→76, có lẽ người đứng sát radar < 1 m) → "còn người" → gate cũng không chặn.
**Tổng kết shadow:** chặn đúng 3 lần đi ra; sai với đi nhanh lại gần (17:19), nằm xuống (16:33 #3); không thấy người nằm yên sau ngã ra sau (17:12). ⇒ Chỉ số RMS dao động DC 3 điểm cự ly KHÔNG đủ tin cậy theo cả hai chiều; không bật chặn thật, không tinh chỉnh ngưỡng thêm. Hướng chính: train lại với mẫu âm đi vào/ra vùng. Đang chờ người dùng chọn giữ hay tắt shadow, và có làm quy trình thu dữ liệu + script gom bản ghi không.

### 2026-11-29 — Bản ghi `2026-11-29_17-12-14` (đi ra khỏi vùng + ngã ra sau): shadow KHÔNG an toàn để chặn

**Kết quả:** đi ra lúc ~28 s → model không báo (P max 0.56 một cửa sổ, K=3) — không liên quan shadow (shadow không bao giờ chặn). Ngã ra sau ~41.5 s → báo đúng 43.9 s (P=1.00).
**Phát hiện:** shadow ra "còn người" chỉ nhờ cử động lúc 45–46 s (dc_1m=85); khi NẰM YÊN 43.4–45.9 s chỉ số 27–38 (1.0 m) / 37–42 (1.6 m) < ngưỡng 80/50 → nếu nằm yên lâu hơn sẽ là "phòng trống" → gate thật sẽ chặn ngã thật. Ngã ra sau = nằm xa radar (quanh/vượt 2.2 m, điểm đang bỏ qua vì nhiễu). ⇒ KHÔNG bật chặn thật; cần bản ghi nằm yên ≥10 s sau ngã ở nhiều vị trí + phòng trống; cân nhắc lọc theo nhịp thở thay vì RMS thô. Chưa sửa code.

### 2026-11-29 — Thêm xác nhận "còn người" ở chế độ SHADOW (chỉ ghi log)

**Thay đổi:** mới `src/sensor/presence.py` (core 0: `PresenceTracker`, RMS dao động DC 2 s mỗi điểm cự ly 1.0/1.6/2.2 m), `src/alert/presence_check.py` (core 2: `PresenceShadow`, lấy MAX trong 3 s sau báo động, so ngưỡng → còn người / phòng trống / không rõ, chỉ log). Message core0→1 thêm phần tử thứ 3 (chỉ số DC), core1→2 `window` thêm phần tử thứ 7, report `window` thêm phần tử thứ 8 + message `('presence', verdict)`; manager vẫn nhận message cũ 6 phần tử. CSV thêm cột `dc_1m, dc_1.6m, dc_2.2m`; JSON thêm `presence_checks`. Config: `PRESENCE_CHECK="shadow"`, `PRESENCE_WINDOW_SECONDS=2`, `PRESENCE_DELAY_SECONDS=3`, `PRESENCE_THRESHOLDS=(80, 50, None)`. README có mục.
**Bài học:** lấy giá trị lúc +3 s là sai (15:59 người tự đứng dậy đi ra: 175→63) → dùng max.
**Đánh giá offline (đúng code mới) trên 5 bản ghi:** 2 ngã thật → còn người (giữ) ✅; 3 lần đi ra khỏi vùng → phòng trống (chặn) ✅; nằm xuống 16:33 #3 → còn người (vẫn báo nhầm, gate không xử lý loại này). Ngưỡng chỉ từ 5 bản ghi; chưa có ngã nằm ngoài các điểm cự ly. `tests/` 91/91; phát lại 16:56 qua 3 process thấy log + CSV/JSON đúng. **Chưa thử trên radar thật; chưa có chế độ chặn thật.**

### 2026-11-29 — Báo nhầm `recordings/2026-11-29_16-56-37` (đi lại gần, nhặt đồ, đi ra) + thử chỉ số "còn người"

**Phân tích:** lúc nhặt đồ trong vùng P≈0.00 (model đúng); sau khi ra khỏi vùng (29.5 s) cửa sổ 27.5–33.9 s = 1.7 s chuyển động + 4.6 s im → P 0.69→1.00, báo 33.9 s. Cùng lỗi lối tắt "chuyển động ngắn rồi im".
**Chỉ số dao động DC** (RMS của trung bình-theo-sweep trừ mức trung bình, cửa sổ 2–6 s, 3 điểm 1.0/1.6/2.2 m): phòng trống 16–48 / 13–31 / 19–89; nằm yên 16:33 = 14/**69**/41; nằm sau ngã 15:59 = **175**/21/33. Điểm 1.0 và 1.6 m tách được (chỉ 2 mẫu nằm), điểm 2.2 m nhiễu. Rủi ro: người ngã nằm ngoài 3 điểm cự ly → gate sẽ chặn nhầm ngã thật. Đề xuất chạy "shadow mode" (chỉ log) trước khi cho chặn. Chưa sửa code.

### 2026-11-29 — Phân tích 3 lần báo nhầm (`recordings/2026-11-29_16-33-17`, không có ngã)

**Hiện tượng:** báo ở 28.4 s (đi lại gần rồi ra), 60.9 s (đi ra xa rồi ra), 97.4 s (nằm xuống rồi dậy); P cao ỔN ĐỊNH 0.88–1.00 → `CONFIRM_WINDOWS=3` và ngưỡng không chặn được (ngã thật 15:51 chỉ P≈0.90).
**Thí nghiệm trên model (sửa cửa sổ rồi chấm lại):** lấp khoảng im SAU bằng đi bộ → báo nhầm 0.99→0.27, 0.93→0.26 nhưng ngã thật giữ 0.97/0.90; lấp cả TRƯỚC+SAU → mọi cửa sổ (kể cả ngã thật) ~0; 2 s đi bộ kẹp giữa phòng trống → P=0.99/0.84. ⇒ model học lối tắt "im → đợt chuyển động ngắn → im" (shortcut learning): dữ liệu train là trial rời rạc (fall_*/nonfall_* x 7 người, không có đi vào/ra vùng), chuẩn hóa min-max từng cửa sổ xóa độ mạnh tín hiệu. Lọc vận tốc ≥2 m/s là SAI (ngã 15:51 chỉ 1.41 m/s). Hình ảnh đầu vào model: `recordings/2026-11-29_16-33-17/model_view_analysis.png`.
**Hướng thử DC (thành phần tĩnh) để phân biệt nằm yên vs phòng trống:** có tín hiệu (điểm 1.6 m: nằm 77 vs trống 12–36) nhưng nhiễu tham chiếu lớn → cần bản ghi chuyên (phòng trống / nằm yên nhiều vị trí). Chưa sửa code.

### 2026-11-29 — Đặt `CONFIRM_WINDOWS = 3`

**Quyết định:** người dùng xác nhận bản ghi 15:51 (t=48.4 s) là ngã thật → chọn ngưỡng 0.55 + K=3 (không tăng ngưỡng). Sửa `src/config.py`. Mô phỏng trên CSV: báo đúng 15:51 (48.9 s) và 15:59 (21.4 s), bỏ báo nhầm 16:01; báo chậm thêm 0.5 s. `tests/` 88/88 đạt. **Chờ người dùng test lại trên radar thật.**

### 2026-11-29 — Phân tích báo nhầm khi đi ra khỏi vùng quét (chưa sửa code)

**Bản ghi:** `recordings/2026-11-29_15-59-22` (ngã thật, báo t=20.9 s), `2026-11-29_16-01-45` (đi lại rồi ra khỏi vùng, báo nhầm t=114.4 s, P=0.56), `2026-11-29_15-51-17` (báo t=48.4 s, chưa rõ có ngã không).
**Kết luận:** sau khi trừ DC, người nằm yên và "không có ai" đều là phổ trống → cửa sổ "chuyển động rồi im" giống ngã. Ngã thật: đỉnh |v| ~2.6–2.8 m/s rồi im, P cao ỔN ĐỊNH 5 cửa sổ (0.76–0.97). Đi ra: |v| ≤ 1.8 m/s, P DAO ĐỘNG (0.84/0.10/0.55/0.61/0.23/0.79/0.56), đủ 2 cửa sổ liền ≥ 0.55 nên báo. Vùng quét chỉ ~1.0–2.2 m (start_point 400, 3 điểm, step 240).
**Mô phỏng luật trên CSV:** `CONFIRM_WINDOWS=3` (ngưỡng 0.55) giữ báo đúng (trễ +0.5 s), bỏ báo nhầm, vẫn báo ở 15:51; ngưỡng ≥0.6 + K=3 thì mất báo 15:51. Chỉ dựa trên 3 bản ghi → cần thêm dữ liệu "đi ra khỏi vùng" làm mẫu âm khi train lại.

### 2026-11-29 — Radar mất kết nối: thử lại mãi như code_IOT

**Vấn đề (phát hiện khi rà lại sau gộp):** `src/sensor/xm125.py` chỉ nối lại 5×3 s rồi `return` → cả chương trình thoát mã 0 (tắt còi/MQTT, systemd `on-failure` không khởi động lại); radar chưa cắm lúc khởi động → thoát lỗi. code_IOT thử lại mỗi 5 s mãi mãi.
**Sửa:** `Xm125Source(persistent=True)` (dùng trong `src.main`): mở/nối lại mỗi `RADAR_RETRY_SECONDS=5` (mới trong `config.py`) mãi mãi, yield `None` mỗi 0.5 s khi chờ để vẫn dừng được bằng q/SIGTERM; `workers.sensor_worker` và `sources.Recorder` bỏ qua `None`. `hardware_check`/CLI xm125 giữ hành vi cũ (`persistent=False`). exptool có timeout đọc nên rút radar thì `get_next()` báo lỗi, không treo (đã đọc mã exptool). README có mục "Mất radar".
**Kiểm tra:** `tests/` 88/88 (thêm 2 test: chưa cắm → cắm → rút → cắm lại; sensor worker dừng được khi chỉ có `None`). Chạy thật `--console --port /dev/ttyKHONGCO --keyboard` 30 s: không thoát, log thử lại, watchdog core 2 báo sau 10 s, q thoát ~2 s, không tạo thư mục bản ghi rỗng. **Chưa thử** rút/cắm XM125 thật.

### 2026-11-29 — Bỏ dòng in từng cửa sổ khi chạy radar

**Yêu cầu:** không in `window N end t=... P(fall)=...` lúc chạy; đã có trong `.csv`.
**Sửa:** `src/main.py` `run_multiprocess(print_windows=...)`: chạy radar không in từng cửa sổ, chỉ log `WARNING [main]: BÁO ĐỘNG NGÃ ...` khi báo ngã; phát lại bản ghi vẫn in như cũ.
**Kiểm tra:** `tests/` 86/86 đạt; chạy `--mock --console --keyboard` không còn dòng window.

### 2026-11-29 — Sửa mất log INFO của core 0/1/2 sau khi gộp vào `src/`

**Vấn đề (người dùng báo):** chạy `python -m src.main` không thấy log chế độ SIM/MQTT/app như code_IOT. **Nguyên nhân:** process con tạo bằng `spawn` không thừa hưởng `logging.basicConfig(INFO)` của main → chỉ in WARNING (đã tái hiện bằng script nhỏ).

**Sửa:** `src/workers.py` thêm `setup_logging()` gọi đầu sensor/inference/alert worker (nhãn `[core0 sensor]`, `[core1 model]`, `[core2 alert]`), `describe_alert_options()` in dòng "Core 2 sẵn sàng" (chân GPIO, MQTT broker/device_id, SIM_MODE); `src/main.py` log chế độ radar/model/ngưỡng/bản ghi, nhãn `[main]`, mô phỏng log tương tự.

**Kiểm tra:** `tests/` 86/86 đạt; chạy `--mock --console --mqtt --broker 127.0.0.1 --keyboard` thấy log INFO/WARNING của core 2 (nối MQTT, tắt còi, ACK). Chưa thử với broker/SIM thật.

### 2026-11-29 — Gộp `code_IOT/` vào `src/` theo đúng core (core 2 → `src/alert/`)

**Yêu cầu:** chuyển chức năng core 2 (thread actuator + thread network) của code_IOT vào `src/alert`, phần khác vào đúng folder; code_IOT không chạy độc lập nữa. Người dùng chọn: giữ hành vi code_IOT + thêm heartbeat/PUBACK của src; cấu hình ở `src/config.py`; **giữ code_IOT để đối chiếu** (không xóa).

**Thay đổi:** mới `src/config.py`, `src/alert/{network,keyboard,wifi_monitor,sim_internet,sms_network,sim_alert,sim_modem}.py` (5 file SIM/Wi-Fi chép từ code_IOT, chỉ đổi import), `src/tools/setup_sim_ppp.py`, `setup_wifi_probe.py`, `tests/test_iot_core2.py` (19 test). Sửa `alert/gpio.py` (chân 24/16/23, PWR_EN_SIM), `alert/mqtt.py` (đổi route bind IP, `app/control/network`, `system/network` wifi|sim, bỏ SMS theo PUBACK), `alert/manager.py` (lệnh sim_power/wifi_override, control_q, đóng network trước actuator), `workers.py` (SIGTERM, backend mới), `main.py` (viết lại: chế độ thật/mô phỏng/phát lại, `--keyboard`, `--console`, tự ghi bản ghi + `.json`), `sensor/xm125.py` (đọc config), `tools/iot_demo.py`, `tools/hardware_check.py`, `deploy/*`, `requirements.txt`, `README.md`, banner `code_IOT/README.md`, 5 test cũ trong `tests/test_runtime.py`.

**Sửa lỗi kèm:** phím gõ liền nhau (s rồi q) bị kẹt do `select`+`readline` (lỗi có từ code_IOT) → đọc thẳng fd.

**Kiểm tra:** `tests/` 86/86 đạt; `code_IOT/tests` 33/33 vẫn đạt. Chạy thật 3 process `--mock --console --keyboard` + model thật: q lưu đủ npy/csv/json/png, tên tự đặt theo giờ; SIGTERM dừng êm và lưu bản ghi; `iot_demo` f/s/q đúng. **Chưa thử** với GPIO/MQTT/PPP/SMS thật (không chạy không `--console`) và chưa thử với XM125 thật. Chưa commit.

**Khác code_IOT:** bản tin ngã QoS1 (trước QoS0); tắt hệ thống từ app chỉ disarm, không đóng radar; bỏ lọc kết quả cũ >3 s (dùng watchdog 10 s của src); systemd `TimeoutStopSec=120`.

### 2026-11-29 — Lưu tín hiệu radar vào `recordings/` khi thoát `code_IOT/main.py`

**Yêu cầu:** ghi lại tín hiệu radar thu được, lưu vào `recordings/` sau khi thoát `main.py` (nhấn q).

**Thay đổi:**
- Mới `code_IOT/recorder.py` (`SessionRecorder`): giữ frame + kết quả model trong RAM (~5.5 MB/giờ), `save()` ghi `<tên>.npy`, `.csv` (`window,end_sec,prob,fired,ms_img,ms_model,time`), `.json` (thời gian, số frame, frame mất, các lần báo ngã), `.png` (qua `src.tools.plot_recording`, cần matplotlib). Định dạng trùng `src/main.py --record` (như thu1…thu5).
- `radar_adapter.py`: `Xm125Reader(recorder=...)` ghi frame thô và số frame mất.
- `fall_detection.py`: `RadarWorker` ghi P(fall) + thời gian xử lý từng cửa sổ; `FallDetector.poll` đánh dấu `fired`; `FallDetector.close()` gọi `recorder.save()` (chạy cả khi q, Ctrl+C, SIGTERM).
- `main.py`: thêm `--record TEN` (mặc định tên theo giờ bắt đầu, vd. `2026-11-29_14-30-05`) và `--no-record`; `config.py`: `RECORD_ENABLED`, `RECORDINGS_DIR`; README code_IOT có mục "Ghi lại tín hiệu radar"; test mới `RecorderTests`.

**Kiểm tra:** unittest code_IOT 33/33 đạt. Chạy thử `FallDetector` với `--mock-radar` + model thật 12 s → lưu 114 frame, 10 cửa sổ, đủ 4 file. **Chưa thử với XM125 thật.** Chưa commit.

**Hạn chế đã biết:** kill -9/mất điện thì mất bản ghi của lần chạy đó; frame radar báo mất không có trong `.npy`; chế độ mô phỏng không ghi.

**Hỏi đáp trong phiên:** `--keyboard` chỉ bật đọc phím (không phải mô phỏng); `--device-id pi-01` không cần vì đã là mặc định. Tạo file CLAUDE.md này.

**Ghi chú git:** trước phiên này đã có sẵn thay đổi chưa commit trong `code_IOT/` (README, config, fall_detection, main, radar_adapter, requirements, tests, `radar_dsp.py` chưa track) từ công việc trước.
