# Radar Fall Detection (đồ án tốt nghiệp)

Radar XM125 (Acconeer A121, 60 GHz, dữ liệu I/Q) -> spectrogram micro-Doppler -> MobileNetV2 phân loại **fall / non-fall**.
Đích cuối: chạy real-time trên Raspberry Pi (`raspberry_pi/`; DSP online + suy luận + phát lại .h5 trên PC đã xong, chưa chạy trên Pi/radar thật) + cảnh báo qua app React Native (`mobile_app/`).
Phần đang làm: `ai/` (thu dữ liệu, xử lý, huấn luyện). Trả lời người dùng bằng **tiếng Việt**.

## Cấu trúc `ai/` (tách bạch: `src/` = dữ liệu, `notebooks/` = model)
```
ai/src/
  data_acquisition.py    thu dữ liệu từ XM125 qua UART -> data/raw/person_<id>/<trial>.h5 + metadata.csv
  signal_processing.py   thư viện DSP DÙNG CHUNG train + Raspberry Pi: DC removal -> FFT theo sweep (64) -> năng lượng -> cộng 3 range bin; to_db + window_to_image (dB -> percentile 1-99 -> min-max -> 224); hằng số WINDOW_SIZE/STRIDE
  session_report.py      kiểm tra chất lượng 1 đợt thu, cùng tiêu chí PBC với window_selection (cờ: cử động trước bíp, động tác mờ, cần duyệt tay...) -> outputs/figures/session_report/
  image_preprocessing.py BƯỚC 1: .h5 -> <trial>_FULLTRIAL.npy/.png + cắt MỌI window <trial>_spec_000k.npy/.png (6/trial) + trials.csv, windows.csv (chưa lọc)
  window_selection.py    BƯỚC 2: CHỈ lọc (không ghi ảnh, vài giây): **chỉ trial fall** - PBC tìm cú ngã; non-fall chọn MỌI window (reason=all_nonfall) -> ghi cột selected/reason vào windows.csv + ảnh duyệt (chỉ fall) outputs/figures/window_selection/
ai/notebooks/
  train_model.py         huấn luyện (chạy terminal, chạy nền được), là thư viện dùng chung (dataset, augmentation, CV, đánh giá real-time); cấu hình: baseline, **radar_specaug (chính)** (cùng cách chọn window: fall = window chứa cú ngã, non-fall = mọi window); ghi thêm `<cấu hình>_val_stream_probs.csv` (P(fall) trên val, để chọn ngưỡng)
  risk_control.py        thử chọn ngưỡng bằng Conformal Risk Control (Angelopoulos 2022) trên val -> đánh giá trên test (xem mục kết quả: KHÔNG dùng làm cấu hình chính)
  review_model.ipynb     CHỈ xem/đánh giá (import train_model): mục A (dữ liệu, cách chia, augmentation, linear probe), B (mức window: loss, bảng Se/Sp/AUC/AP, ROC/PR, histogram + calibration, quét ngưỡng), C (theo người/loại hoạt động, lưới ảnh FP/FN), D (mức sự kiện: lưới ngưỡng x N trên val gộp -> khóa -> test một lần, timeline), E (số tham số, kích thước checkpoint); đã bỏ Youden J, TFLite/Grad-CAM; KHÔNG chứa code train; so sánh nhiều lần chạy cùng lúc qua dict `RUNS` (tên hiển thị -> (thư mục logs, cấu hình)), chạy được cả khi chỉ có 1 cấu hình
ai/data/raw/person_<id>/  CHỈ dữ liệu thu: <trial>.h5 + metadata.csv (từ data_acquisition)
ai/data/processed/person_<id>/  exclude.csv (trial hỏng, ghi tay), window_overrides.csv (trial_id,window_ids,note - chọn window tay); ĐỪNG xóa cả thư mục processed khi chạy lại
ai/data/processed/        trials.csv (1 dòng/trial), windows.csv (1 dòng/window, cột selected=1 -> dùng train), person_<id>/<trial>/...
ai/outputs/logs/<out-name>/  split.csv + <cấu hình>_{fold_metrics,histories,stream_probs}.csv + summary.json (hiện dùng `loso/` = baseline + radar_specaug, chạy 2026-10-06; các thư mục cũ loso_3p/loso_radar_specaug/loso_crc/loso_allneg/cv_specaug hết mục đích)
ai/outputs/checkpoints/      model cuối (mobilenet_v2_radar.pt hiện có đã train với cách chọn window mới, nhưng dừng sớm ở epoch 6; train lại bản tốt hơn nếu cần: python train_model.py --final radar_specaug)
raspberry_pi/                ĐỘC LẬP với ai/ (trên Pi chỉ cần thư mục này; không import code từ ai/; DSP trong dsp.py + spectrogram.py là BẢN SAO của signal_processing.py -> sửa một bên thì sửa bên kia rồi chạy `replay.py --all` trên PC, phải ra sai lệch 0)
  models/mobilenet_v2_radar.pt (bản sao checkpoint từ ai/outputs/checkpoints; chép lại mỗi khi train lại), requirements.txt
  src/ dsp.py (hằng số radar + DSP từng frame: ColumnExtractor [core 0]), spectrogram.py (tạo ảnh: WindowImager [core 1] + OnlineSpectrogram), sources.py (FileSource phát lại .h5, load_iq_frames), inference.py (FallClassifier), alert_manager.py (FallAlarm + AlertManager: luật báo động, watchdog, 2 thread actuator/network [core 2]), actuators.py + connectivity.py (bản Console để chạy thử; GPIO/MQTT/SIM viết trên Pi), workers.py (3 process, pin_to_core in log `[core] ...`), main.py (`run` 1 process; `--multiprocess` = 3 process nối bằng Queue, đã kiểm chứng P(fall) + báo động giống bản 1 process; `--radar [--mock]` nguồn radar; --realtime), xm125.py (Xm125Source: streaming radar thật, tự nối lại, đếm frame mất; đã thử với radar giả, CHƯA thử radar thật), replay.py (--all kiểm tra ảnh dsp.py+spectrogram.py == .npy lúc train; chỉ chạy trên PC), plot_recording.py (vẽ bản ghi: phổ trục m/s + P(fall) + báo động). Bản ghi: `main.py --record <tên>` -> `recordings/<tên>/{<tên>.npy frame thô, <tên>.csv P(fall) từng window, <tên>.png}` (gitignored; từ chối ghi đè tên đã có); phát lại `main.py <tên>`. Trục vận tốc thật ±3.4 m/s (bước 0.108)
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
cd ../../raspberry_pi/src
python main.py person_2/fall_standing_forward_001 [--realtime]   # phát lại .h5 qua DSP online + model (cần checkpoint)
python replay.py --all                                          # kiểm tra DSP online khớp ảnh lúc train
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
- **Chọn window (chốt 2026-10-06; áp dụng cho CẢ baseline và radar_specaug; radar_specaug cũ = allneg cũ, đã thay thế)**: **fall = chỉ window chứa cú ngã** (PBC + override tay); **non-fall = MỌI window của trial** (selected=1) cho train, **val và test cả hai** (trước đây val/test non-fall chỉ lấy window chọn -> số liệu các lần chạy cũ KHÔNG so sánh trực tiếp được với lần chạy mới; real-time vẫn chạy trên mọi window). Lý do: gán nhãn cả trial cho window fall làm 7/9 window không có cú ngã -> model không học được; non-fall thì mọi window đều đúng nhãn, và model cũ bị test trên window ngoài vùng động tác chưa từng thấy (P(fall)>=0.5 ở 44-46%). Tỉ lệ train ≈ 40/60 KHÔNG đại diện tiên nghiệm thật, đừng chọn theo cảm tính.
- **Đánh giá**: `--split loso` (leave-one-person-out: test = 1 người chưa thấy; val = 20% trial của người còn lại) là cách chính khi >= 3 người; `--split cv` = 5-fold `StratifiedGroupKFold` theo **trial**. Không chia theo window (rò rỉ do window chồng 85%). Kèm **mô phỏng real-time**: chạy trên mọi window, báo động khi N=2 window liên tiếp P(fall) >= 0.5 (**0.5 và N=2 là mặc định thông thường**; thông số được chọn thực nghiệm trên validation, xem mục Kết quả).
- **Model**: MobileNetV2 pretrained ImageNet, fine-tune 4 block cuối, AdamW lr 1e-4, wd 1e-4, 40 epoch, patience 8. Người dùng muốn dùng deep learning (không dùng Random Forest/KNN).
- **Augmentation**: **RadarSpecAugment** (She, Lou, Ye, IEEE Sensors Letters 2021; cấu hình `radar_specaug`) = frequency disturbance + frequency shift trên trục vận tốc, làm trên lưới gốc 64x64 rồi resize 224. Time shift của bài không cần vì window trượt 1 s đã làm việc đó. 50% mẫu train được augment, mỗi phép 50% xác suất, p_point = 0.3 (theo bài). **Tự chọn** (bài không nêu hoặc gắn radar 24 GHz): R_shift = 2 bin, R_dist = 3 bin, top 5% điểm sáng, r chọn 1 lần/mẫu. Cấu hình: `baseline`, `radar_specaug` (**chọn**; cách chọn window ở trên dùng chung cho cả hai).
  - Lý do chọn: chỉ dịch/rải điểm theo vận tốc (|diff| trung bình ≈ 0.02), giữ vị trí cú ngã, đúng dạng dữ liệu micro-Doppler; kết quả không kém SpecAugment nên chọn theo tính hợp lý vật lý và nguồn trích dẫn, không theo điểm số.
  - Đã thử và loại: SpecAugment chính sách SM (Park 2019) - che trung bình ~32% diện tích / ~36% vệt mạnh (27% mẫu ngã mất >= 50% vệt), tạo ảnh không có trong thực tế vì micro-Doppler thưa hơn mel-spectrogram; kết quả LOSO tương đương radar_specaug (acc 0.783 vs 0.781). Cũng loại: augmentation tự thiết kế (lật trục vận tốc, giảm SNR, co giãn vận tốc) - không có nguồn; bài YOLO/K-LD7 (Sensors 2026, PMC13165757): lọc ngưỡng 32 dB không cải thiện.
  - Hạn chế cần ghi trong báo cáo: shift có thể tách đôi/cắt vệt sát 0 m/s; disturbance thêm chấm rời rạc; làm trên lưới 64x64 rồi resize làm ảnh hơi mờ (~0.019).

## Kết quả hiện tại (3 người, LOSO, 1 lần chạy mỗi cấu hình, `outputs/logs/loso/`; chạy 2026-10-06 với cách chọn window mới; xem notebook mục B-E)
Dữ liệu: 310 trial (152 fall / 158 non-fall) của 3 người (p1 109, p2 101, p3 100), 1573 window được chọn (625 fall / 948 non-fall). **Đơn vị độc lập là trial, không phải window** (window cùng trial chồng 85%) -> báo cáo "310 trial / 1573 window", gọi window là "đầu vào model". LOSO: test 31-35% / val 13-14% / train 52-55% window (hệ quả của 3 người + val_fraction 0.2 tự chọn). Số override tay còn hiệu lực chỉ cho trial fall (9).
| | baseline | radar_specaug |
|---|---|---|
| accuracy / F1 (window) | 0.745 / 0.683 | 0.796 / 0.736 |
| Se / Sp (window, 0.5) | 0.730 / 0.753 | 0.720 / 0.844 |
| AUC theo người (p1 / p2 / p3) | 0.825 / 0.872 / 0.895 | 0.847 / 0.897 / 0.926 |
| real-time @0.5, N=2: ngã phát hiện | 125/152 | 120/152 |
| real-time: trial non-fall báo nhầm | 52/158 | **31/158** |
| độ trễ trung vị | 2.1 s | 2.6 s |
| val loss tốt nhất / khoảng cách val-train | 0.383 / 0.268 | 0.291 / 0.175 |
Linear probe AUC 0.848 ± 0.027 (mục tiêu >= 0.85). Nhiễu giữa các lần chạy: radar_specaug mới tái hiện gần đúng allneg cũ (120/31 so với 121/32) nhưng trước đó chạy lại cùng cấu hình từng lệch cỡ vài trial / 0.03 acc -> chưa có >= 2 seed.

**Kết luận**
- **radar_specaug (chọn làm chính)** tốt hơn baseline nhất quán ở cả 3 người (AUC +0.02-0.03, accuracy +0.05, val loss 0.38 -> 0.29, overfitting 0.27 -> 0.18); báo nhầm real-time 52 -> 31 (nhặt đồ 11 -> 4, đứng lên 16 -> 5, ngồi xuống 12 -> 8; nằm xuống không đổi 11/31). So ở cùng mức báo nhầm thì đường đánh đổi của radar_specaug nằm trên baseline (baseline @0.6: 110 ngã / 37 nhầm; radar_specaug @0.5: 120 / 31). Cái giá: ngã phát hiện @0.5 thấp hơn (120 vs 125), trễ +0.5 s, `fall_sitting_side` 18/30 (baseline 25/30). Chưa có seed thứ 2 nên chỉ khẳng định xu hướng.
- **Chọn ngưỡng/N trên val gộp 3 fold** (lưới 0.3-0.9 x N 1-4; **chọn bằng thực nghiệm**, không có nguồn/chuẩn cho từng con số: ô có (tỉ lệ phát hiện - tỉ lệ trial non-fall báo nhầm) lớn nhất, hòa -> trễ thấp hơn; khóa rồi test một lần. Đã bỏ tiêu chí cứng "phát hiện >= 0.90, trễ <= 4 s" vì tự đặt, không có cơ sở; kết quả chọn không đổi. Ngưỡng triển khai cuối còn phụ thuộc mức báo động giả/ngày chấp nhận được, cần dữ liệu sinh hoạt dài): baseline chọn đúng 0.5/N=2; radar_specaug chọn 0.3/N=3 -> test 120/152 ngã (bằng mặc định), báo nhầm 25/158 (so với 31), trễ TB 3.3 s (so với 2.8 s). Lợi ích nhỏ (6 trial), một lần chạy; **val lạc quan hơn test** (val phát hiện 0.93-0.97, test 0.79-0.82, vì val là trial của người đã có trong train) -> ngưỡng chọn trên val không chắc đúng với người mới. **Chốt triển khai (người dùng quyết định 2026-10-06): 0.3 / N=3** (cùng mức bắt ngã, ít báo nhầm hơn, trễ thêm ~0.5 s được coi là không đáng kể; checkpoint lưu `threshold=0.3, consecutive=3`, `train_final` mặc định cũng vậy); 0.5/N=2 chỉ còn là đối chứng. Chọn lại khi có >= 5 người hoặc có >= 2 seed. Điểm test-only (0.4/N=2 v.v.) KHÔNG dùng để báo cáo.
- **Điểm yếu chính**: báo nhầm ở nằm xuống / ngồi xuống / đứng lên / nhặt đồ (walking gần như không báo nhầm); ngã sang ngang yếu (vuông góc tia radar); vùng xa (~2.2 m) chưa có dữ liệu mới. Voting N liên tiếp không sửa được (SpecAugment-SM @0.5: N=1 147/96, N=2 134/64, N=3 118/33, N=4 103/22 - chỉ đổi đánh đổi).
- **Lệch hiệu chuẩn theo người**: người 1 precision thấp (báo quá nhiều), người 3 recall thấp (window Se 0.47 baseline / 0.60 radar_specaug, trong khi Sp 0.96-0.98; người 1 Sp 0.64 / 0.76) -> ngưỡng cố định không công bằng giữa các người.
- **Conformal Risk Control** (Angelopoulos et al. 2022, arXiv:2208.02814; file PDF trong thư mục gốc; `risk_control.py`): chọn ngưỡng lớn nhất trên val sao cho tỉ lệ bỏ sót trial ngã <= alpha. Kết quả (radar_specaug, alpha 0.10/0.15/0.20/0.30): ngã phát hiện 116/111/107/87 trên 152, báo nhầm 58/43/30/21 trên 158 (so với 0.5: 131 và 65). Chỉ dịch điểm trên đường đánh đổi, **không cải thiện**; đảm bảo của bài KHÔNG giữ giữa các người (alpha=0.10 nhưng người 3 bỏ sót 59%, vì val của người 1-2 không trao đổi được với test người 3). **Không dùng làm cấu hình triển khai**; trong báo cáo nêu là thí nghiệm đã thử + giới hạn do lệch giữa người. Nguồn khác về chọn ngưỡng (đã đọc): Sheng & Ling 2006 (Thresholding theo chi phí), Guo 2017 (hiệu chuẩn); cần có thêm người mới chọn được ngưỡng đáng tin. Không có nguồn đã xác nhận cho bước "xác nhận bất động sau ngã" (chỉ là ý tưởng, nằm lying_down vẫn giống ngã).
- **Lệch tiên nghiệm khi triển khai**: dữ liệu cân bằng, ngoài đời ngã rất hiếm -> số báo nhầm/giờ thật sẽ tệ hơn nhiều so với 31/158 trial; model chưa được thử trên dữ liệu sinh hoạt dài / phòng trống. Cần thu vài giờ sinh hoạt bình thường để đo báo động/giờ rồi chọn ngưỡng triển khai.
Quy ước dấu vận tốc: **âm = tiến lại gần radar, dương = ra xa** (radar đặt ~1 m, hướng đối diện người).

## Việc đang dở / tiếp theo (cập nhật 2026-10-06)
**Trạng thái:** (2026-10-06: đã gộp allneg vào radar_specaug, baseline đổi cách chọn window, window_selection chỉ cho fall; đã train lại cả hai (`loso/`) và viết lại notebook theo mục A-E; log cũ loso_3p/loso_radar_specaug/loso_allneg/loso_crc/cv_specaug hết mục đích, chưa xóa) pipeline nhiều người + `train_model.py` (`--split loso`, `radar_specaug`) + notebook (`RUNS`) + `risk_control.py` + `raspberry_pi/` (xem mục cấu trúc) đã xong; CHƯA commit (xem `git status`). Bạn của người dùng làm app + hộp 3D (không dùng Claude Code), thu thêm person_n nên cần `git pull` code mới.
1. **Pi (ưu tiên):** (a) checkpoint `mobilenet_v2_radar.pt` đã có (train mới, dừng sớm epoch 6, lưu 0.3/N=3); tùy chọn train lại bản ổn định hơn bằng `--final radar_specaug` (sẽ ghi đè); `DEFAULT_CKPT` trong `raspberry_pi/src/main.py` kiểm tra trỏ `mobilenet_v2_radar.pt`; (b) đã kiểm chứng: ảnh online == .npy lúc train trên 310 trial / 1860 window (sai lệch 0), DSP ~1 ms + model 20-70 ms/window trên CPU PC (CHƯA phải số của Pi); (c) việc còn lại: đo ms/%CPU/RAM trên Pi (PyTorch hoặc ONNX/TFLite), `xm125.py` (nguồn frame radar thật cho `main.run`), `alert_manager.py` (LED/buzzer, nút hủy, 4G, gắn vào tham số `on_alarm`), `configs/radar_config.yaml`, `requirements.txt` (vẫn rỗng), kiểm tra rớt frame; chốt bản tin JSON + HTTP/MQTT với bạn làm app. Test Pi để đo hiệu năng làm được ngay; chưa kết luận độ tin cậy cảnh báo.
2. **AI, song song, không chặn Pi:** chạy thêm 1-2 seed cho baseline và radar_specaug (xác nhận không nằm trong nhiễu); vẽ learning curve theo số người (train 1 vs 2 người, test người còn lại) để quyết định cần thu thêm bao nhiêu; xử lý 4 trial person_3 còn "cần duyệt tay" (`fall_standing_side_002`, `fall_sitting_side_010`, `nonfall_picking_up_010`, `nonfall_lying_down_003`); xem xét đưa 3 trial person_2 có ghi chú "vung tay" vào `exclude.csv` (`fall_standing_side_002`, `fall_standing_backward_007`, `nonfall_walking_002`); file .h5 mồ côi (p2: `fall_sitting_side_003`, `nonfall_walking_005`; p3: `nonfall_standing_up_001/010`, `nonfall_lying_down_002`) chưa có trong metadata - hỏi người thu; gán tay thời điểm động tác ~20-30 trial để đo sai lệch PBC.
3. **Thu thêm** (mục tiêu 5 người = thêm 2; mỗi người ~100 trial, person_id không trùng; ưu tiên NGƯỜI KHÁC BIỆT (tuổi, vóc dáng, phòng) hơn số lượng; tập trung các cặp dễ nhầm: ngồi xuống vs ngã ngồi, đứng lên vs ngã; thu thêm vài giờ sinh hoạt bình thường/phòng trống để đo báo động/giờ; LOSO 5 người ước tính ≈ train 64% / val 16% / test 20%, ~3-5 giờ/cấu hình CPU). Người dùng quyết định KHÔNG sửa code ghi `distance_m`/`facing` (khoảng cách/hướng cố định theo quy trình thu) - chỉ cần ghi quy trình từng người vào ghi chú. Đề xuất CHƯA làm: `--port` cho data_acquisition (hiện cố định COM7), in "Nên thu lại: ..." cuối session_report, viết `ai/HUONG_DAN_THU.md` cho bạn không dùng Claude Code.
4. Người dùng lo KLTN nghiêng AI, thiếu phần Embedded/IoT: cần gặp GVHD hỏi tiêu chí chấm; hỏi hạn nộp/bảo vệ để chia kế hoạch theo thời gian thật.

## Quy ước làm việc
- Giải thích rõ cơ sở/nguồn cho mọi con số và lựa chọn (bài báo, vật lý, hoặc thực nghiệm); nói thẳng khi một con số là tự chọn.
- Kiểm chứng bằng số liệu trước khi đổi pipeline; ảnh "đẹp với mắt" không đồng nghĩa model học tốt hơn.
- Khi sửa pipeline, xác nhận đầu ra giống hệt bản trước (so sánh .npy/csv) nếu thay đổi không nhằm đổi kết quả.
- Không tự xóa/di chuyển dữ liệu raw; khi người dùng hỏi "chưa cần sửa" thì chỉ giải thích.
- `.gitignore` bỏ qua ai/data/processed/ trừ exclude.csv + window_overrides.csv (và ai/outputs/figures/); processed và __pycache__ đã được bỏ khỏi git (commit 5deec15). `summary.json` bị ghi đè khi trùng `--out-name` -> luôn dùng `--out-name` riêng.
