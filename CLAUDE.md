# Radar Fall Detection (đồ án tốt nghiệp)

Radar XM125 (Acconeer A121, 60 GHz, dữ liệu I/Q) -> spectrogram micro-Doppler -> MobileNetV2 phân loại **fall / non-fall**.
Đích cuối: chạy real-time trên Raspberry Pi (`raspberry_pi/`, các file hiện đang rỗng) + cảnh báo qua app React Native (`mobile_app/`).
Phần đang làm: `ai/` (thu dữ liệu, xử lý, huấn luyện). Trả lời người dùng bằng **tiếng Việt**.

## Cấu trúc `ai/` (tách bạch: `src/` = dữ liệu, `notebooks/` = model)
```
ai/src/
  data_acquisition.py    thu dữ liệu từ XM125 qua UART -> data/raw/person_<id>/<trial>.h5 + metadata.csv
  signal_processing.py   thư viện DSP DÙNG CHUNG train + Raspberry Pi: DC removal -> FFT theo sweep (64) -> năng lượng -> cộng 3 range bin; window_to_image (dB -> percentile 1-99 -> min-max -> 224); hằng số WINDOW_SIZE/STRIDE
  session_report.py      kiểm tra chất lượng 1 đợt thu, cùng tiêu chí PBC với window_selection (cờ: cử động trước bíp, động tác mờ, cần duyệt tay...) -> outputs/figures/session_report/
  image_preprocessing.py BƯỚC 1: .h5 -> <trial>_FULLTRIAL.npy/.png + cắt MỌI window <trial>_spec_000k.npy/.png (6/trial) + trials.csv, windows.csv (chưa lọc)
  window_selection.py    BƯỚC 2: CHỈ lọc (không ghi ảnh, vài giây): PBC tìm động tác -> ghi cột selected/reason vào windows.csv + ảnh duyệt outputs/figures/window_selection/
ai/notebooks/
  train_model.py         huấn luyện (chạy terminal, chạy nền được), là thư viện dùng chung (dataset, augmentation, CV, đánh giá real-time)
  review_model.ipynb     CHỈ xem/đánh giá (import train_model): dữ liệu + cách chia, minh họa augmentation, linear probe, đường loss, kết quả theo window/real-time/loại động tác; KHÔNG chứa code train; đổi `RESULTS_NAME` để chọn thư mục kết quả
ai/data/raw/person_<id>/  CHỈ dữ liệu thu: <trial>.h5 + metadata.csv (từ data_acquisition)
ai/data/processed/person_<id>/  exclude.csv (trial hỏng, ghi tay), window_overrides.csv (trial_id,window_ids,note - chọn window tay); ĐỪNG xóa cả thư mục processed khi chạy lại
ai/data/processed/        trials.csv (1 dòng/trial), windows.csv (1 dòng/window, cột selected=1 -> dùng train), person_<id>/<trial>/...
ai/outputs/logs/<out-name>/  split.csv + <cấu hình>_{fold_metrics,histories,stream_probs}.csv + summary.json (loso_3p: baseline; loso_radar_specaug: radar_specaug)
ai/outputs/checkpoints/      model cuối (python train_model.py --final radar_specaug)
```
`data/raw/person_0/` = dữ liệu thu theo quy trình cũ, chỉ để tham khảo; các script tự bỏ qua (metadata không có cột `action_cue_sec`).
**Nhiều người**: `trial_id` chỉ duy nhất TRONG một person -> luôn dùng khóa (person_id, trial_id); trong `train_model.py` trial_id = `p<person>_<trial>`. `image_preprocessing.py --persons N` ghi đè trials.csv/windows.csv chỉ còn người đó -> chạy lại bước 1-2 cho mọi person sau đó.

## Quy trình chạy
```
cd ai/src
python data_acquisition.py            # thu (COM7, 115200)
python session_report.py --person N   # kiểm tra, ghi trial hỏng vào data/processed/person_N/exclude.csv
python image_preprocessing.py         # bước 1 (mọi person; --persons N để chọn)
python window_selection.py            # bước 2 (vài giây; chạy lại sau khi sửa window_overrides.csv)
cd ../notebooks
python train_model.py --split loso --experiments radar_specaug --out-name <tên>   # LOSO (~1 giờ/cấu hình, 3 người); mặc định --split cv = 5-fold, 40 epoch; luôn dùng --out-name riêng
python train_model.py --split loso --split-only --out-name x   # chỉ ghi split.csv (xem cách chia)
python train_model.py --final radar_specaug
# mở review_model.ipynb -> Run All
```

## Quyết định đã chốt (kèm lý do - hội đồng sẽ hỏi)
- **Cấu hình radar**: start_point 400, step_length 240 (3 lát khoảng cách 1.0 / 1.6 / 2.2 m), num_points 3, 64 sweep/frame, sweep_rate 2800 Hz, 10 Hz frame, profile 5, hwaas 32.
  - Chỉ 3 point vì UART 115200 baud (chip CH340C): 3 pt x 64 sweep x 4 B x 10 Hz = 7680 B/s ≈ 67% băng thông.
  - Step 240 thay 360: người hoạt động chủ yếu ở 1-2.2 m (bin 2.8 m gần như trống); file walking thử nghiệm cho thấy thấy chuyển động 84.5% thời gian (so với 76%) và +4 dB.
  - Không giảm sweep xuống 32 để thêm point: mất nửa độ phân giải vận tốc (0.11 -> 0.22 m/s), đã mô phỏng.
- **Quy trình thu** (`data_acquisition.py`): mọi trial 12 s; đếm ngược 3 s (vào vị trí, không ghi) -> 2 bíp ngắn = bắt đầu ghi -> đứng yên -> **bíp cao = thực hiện động tác** (person_1: 4.5 s; từ 2026-09-29: **4.0 s** vì động tác kết thúc ~3.4 s sau bíp; cột `action_cue_sec` từng trial) -> bíp dài = kết thúc. Walking: đi liên tục, không bíp động tác. Metadata có thêm `distance_m` (1.0/1.6/2.2) và `facing` (doi_dien/nghieng_90/quay_lung), person_1 để trống.
  - Lý do: loại vệt năng lượng lúc vào vị trí (trước đây lẫn vào mọi trial); động tác rơi ~5-7 s nên 5/6 window chứa trọn.
- **Spectrogram**: cộng dồn 3 range bin; mỗi window 64 frame (6.4 s), bước 1 s -> 6 window/trial; dB -> cắt percentile 1-99% -> **min-max từng window** -> 224x224.
  - Đã thử và loại: chuẩn hóa dải dB cố định (nền tối, đẹp với mắt nhưng fine-tune kém: acc 0.69, 2/5 fold không học), gộp range bin kiểu max, 3 range bin làm 3 kênh (linear probe AUC 0.69 / 0.64 < 0.74).
- **Chỉ train trên window chứa động tác** (gán nhãn cả trial cho mọi window từng làm 7/9 window "fall" không có cú ngã -> model không học được).
- **Đánh giá**: `--split loso` (leave-one-person-out: test = 1 người chưa thấy; val = 20% trial của người còn lại) là cách chính khi >= 3 người; `--split cv` = 5-fold `StratifiedGroupKFold` theo **trial**. Không chia theo window (rò rỉ do window chồng 85%). Kèm **mô phỏng real-time**: chạy trên mọi window, báo động khi N=2 window liên tiếp P(fall) >= 0.5 (**0.5 và N=2 là mặc định tự chọn**, chưa chọn trên validation).
- **Model**: MobileNetV2 pretrained ImageNet, fine-tune 4 block cuối, AdamW lr 1e-4, wd 1e-4, 40 epoch, patience 8. Người dùng muốn dùng deep learning (không dùng Random Forest/KNN).
- **Augmentation**: **RadarSpecAugment** (She, Lou, Ye, IEEE Sensors Letters 2021; cấu hình `radar_specaug`) = frequency disturbance + frequency shift trên trục vận tốc, làm trên lưới gốc 64x64 rồi resize 224. Time shift của bài không cần vì window trượt 1 s đã làm việc đó. 50% mẫu train được augment, mỗi phép 50% xác suất, p_point = 0.3 (theo bài). **Tự chọn** (bài không nêu hoặc gắn radar 24 GHz): R_shift = 2 bin, R_dist = 3 bin, top 5% điểm sáng, r chọn 1 lần/mẫu. Giữ 2 cấu hình: `baseline` và `radar_specaug` (**chọn radar_specaug**).
  - Lý do chọn: chỉ dịch/rải điểm theo vận tốc (|diff| trung bình ≈ 0.02), giữ vị trí cú ngã, đúng dạng dữ liệu micro-Doppler; kết quả không kém SpecAugment nên chọn theo tính hợp lý vật lý và nguồn trích dẫn, không theo điểm số.
  - Đã thử và loại: SpecAugment chính sách SM (Park 2019) - che trung bình ~32% diện tích / ~36% vệt mạnh (27% mẫu ngã mất >= 50% vệt), tạo ảnh không có trong thực tế vì micro-Doppler thưa hơn mel-spectrogram; kết quả LOSO tương đương radar_specaug (acc 0.783 vs 0.781). Cũng loại: augmentation tự thiết kế (lật trục vận tốc, giảm SNR, co giãn vận tốc) - không có nguồn; bài YOLO/K-LD7 (Sensors 2026, PMC13165757): lọc ngưỡng 32 dB không cải thiện.
  - Hạn chế cần ghi trong báo cáo: shift có thể tách đôi/cắt vệt sát 0 m/s; disturbance thêm chấm rời rạc; làm trên lưới 64x64 rồi resize làm ảnh hơi mờ (~0.019).

## Kết quả hiện tại (3 người, LOSO, 1 lần chạy mỗi cấu hình; xem notebook mục 6-7)
Dữ liệu: person_1 (109 trial), person_2, person_3 (mỗi người ~100 trial, 5 loại ngã + 5 loại non-fall); override tay: p1 15, p2 7, p3 8.
| | baseline | radar_specaug |
|---|---|---|
| accuracy / F1 (window) | 0.763 ± 0.061 / 0.758 ± 0.084 | 0.781 ± 0.066 / 0.786 ± 0.060 |
| AUC theo người (p1 / p2 / p3, window chứa động tác) | 0.823 / 0.901 / 0.908 | 0.836 / 0.926 / 0.950 |
| real-time @0.5, N=2: phát hiện / trial non-fall báo nhầm | 133/152 / 73/158 | 134/152 / 70/158 |
| khoảng cách val-train tại epoch tốt nhất | ≈ 0.32 | ≈ 0.20 |
Linear probe AUC 0.836 ± 0.030 (mục tiêu >= 0.85).

**Kết luận**
- radar_specaug >= baseline ở cả 3 người về AUC, nhưng chênh lệch **nằm trong nhiễu** (3 fold, 1 lần chạy) -> chỉ nói "không kém, hợp lý hơn", không nói "tốt hơn". SpecAugment-SM (đã loại) cho acc 0.783, tương đương.
- Augmentation giảm overfitting (gap 0.32 -> ~0.20); số ngã phát hiện gần như không đổi, khác biệt chủ yếu ở số báo nhầm.
- **Điểm yếu chính**: báo nhầm ~40-60% ở ngồi xuống / đứng lên / nằm / nhặt đồ (walking gần như không báo nhầm); ngã sang ngang yếu (chuyển động vuông góc tia radar); vùng xa (~2.2 m) chưa có dữ liệu mới. Lỗi là hệ thống: voting N liên tiếp không sửa được (thử với SpecAugment-SM @0.5: N=1 147 phát hiện / 96 báo nhầm, N=2 134/64, N=3 118/33, N=4 103/22 - chỉ đổi đánh đổi, không cải thiện).
- **Người 3 lệch hiệu chuẩn**: P(fall) thấp, ít báo nhầm (4/49) nhưng bỏ sót ~14/51 ngã -> ngưỡng cố định 0.5 không công bằng giữa các người; cần chọn ngưỡng trên validation.
Quy ước dấu vận tốc: **âm = tiến lại gần radar, dương = ra xa** (radar đặt ~1 m, hướng đối diện người).

## Việc đang dở / tiếp theo (cập nhật 2026-10-05)
**Trạng thái:** pipeline nhiều người + `train_model.py` (khóa, `--split loso`, `radar_specaug`) + notebook gọn đã xong; các thay đổi này CHƯA commit (xem `git status`). Bạn của người dùng làm app + hộp 3D (không dùng Claude Code), thu thêm person_n nên cần `git pull` code mới.
1. **Pi (ưu tiên, hiện `raspberry_pi/src/*.py`, `configs/radar_config.yaml`, `requirements.txt` đều 0 byte):** chạy `python train_model.py --final radar_specaug` (checkpoints đang trống) -> phát lại .h5 -> `dsp_online.py` (dùng `signal_processing.doppler_column`, `window_to_image`) -> `inference.py` -> `alert_manager.py` (LED/buzzer, nút hủy, 4G) -> đo ms/lần suy luận, %CPU, RAM; sau đó gắn radar thật (kiểm tra rớt frame). Chốt bản tin JSON + cách gửi (HTTP/MQTT) với bạn làm app.
2. **AI, song song, không chặn Pi:** chọn ngưỡng/N báo động trên validation (có thể theo từng người, không chọn trên test); chạy thêm vài seed hoặc thêm người để so baseline với radar_specaug chắc hơn; xử lý 4 trial person_3 còn "cần duyệt tay" (`fall_standing_side_002`, `fall_sitting_side_010`, `nonfall_picking_up_010`, `nonfall_lying_down_003`); xem xét đưa 3 trial person_2 có ghi chú "vung tay" vào `exclude.csv` (`fall_standing_side_002`, `fall_standing_backward_007`, `nonfall_walking_002`); file .h5 mồ côi (p2: `fall_sitting_side_003`, `nonfall_walking_005`; p3: `nonfall_standing_up_001/010`, `nonfall_lying_down_002`) chưa có trong metadata - hỏi người thu; gán tay thời điểm động tác ~20-30 trial để đo sai lệch PBC.
3. **Thu thêm** (mỗi người ~30-40 trial, person_id không trùng; rải gần/giữa/xa, đa dạng hướng; person_2/3 chưa có `distance_m`/`facing` trong metadata và `data_acquisition.py` chưa ghi 2 cột này). Đề xuất CHƯA làm: `--port` cho data_acquisition (hiện cố định COM7), in "Nên thu lại: ..." cuối session_report, viết `ai/HUONG_DAN_THU.md` cho bạn không dùng Claude Code.
4. Người dùng lo KLTN nghiêng AI, thiếu phần Embedded/IoT: cần gặp GVHD hỏi tiêu chí chấm; hỏi hạn nộp/bảo vệ để chia kế hoạch theo thời gian thật.

## Quy ước làm việc
- Giải thích rõ cơ sở/nguồn cho mọi con số và lựa chọn (bài báo, vật lý, hoặc thực nghiệm); nói thẳng khi một con số là tự chọn.
- Kiểm chứng bằng số liệu trước khi đổi pipeline; ảnh "đẹp với mắt" không đồng nghĩa model học tốt hơn.
- Khi sửa pipeline, xác nhận đầu ra giống hệt bản trước (so sánh .npy/csv) nếu thay đổi không nhằm đổi kết quả.
- Không tự xóa/di chuyển dữ liệu raw; khi người dùng hỏi "chưa cần sửa" thì chỉ giải thích.
- `.gitignore` bỏ qua ai/data/processed/ trừ exclude.csv + window_overrides.csv (và ai/outputs/figures/); processed và __pycache__ đã được bỏ khỏi git (commit 5deec15). `summary.json` bị ghi đè khi trùng `--out-name` -> luôn dùng `--out-name` riêng.
