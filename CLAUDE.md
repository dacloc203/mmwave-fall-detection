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
  train_model.py         huấn luyện (chạy terminal, chạy nền được), là thư viện dùng chung (dataset, SpecAugment, CV, đánh giá real-time)
  review_model.ipynb     CHỈ xem/đánh giá (import train_model), có linear probe; KHÔNG chứa code train
ai/data/raw/person_<id>/  CHỈ dữ liệu thu: <trial>.h5 + metadata.csv (từ data_acquisition)
ai/data/processed/person_<id>/  exclude.csv (trial hỏng, ghi tay), window_overrides.csv (trial_id,window_ids,note - chọn window tay); ĐỪNG xóa cả thư mục processed khi chạy lại
ai/data/processed/        trials.csv (1 dòng/trial), windows.csv (1 dòng/window, cột selected=1 -> dùng train), person_<id>/<trial>/...
ai/outputs/logs/cv_specaug/  <cấu hình>_{fold_metrics,histories,stream_probs}.csv + summary.json
ai/outputs/checkpoints/      model cuối (python train_model.py --final specaug_sm)
```
`data/raw/person_0/` = dữ liệu thu theo quy trình cũ, chỉ để tham khảo; các script tự bỏ qua (metadata không có cột `action_cue_sec`).

## Quy trình chạy
```
cd ai/src
python data_acquisition.py            # thu (COM7, 115200)
python session_report.py --person N   # kiểm tra, ghi trial hỏng vào data/processed/person_N/exclude.csv
python image_preprocessing.py         # bước 1 (mọi person; --persons N để chọn)
python window_selection.py            # bước 2 (vài giây; chạy lại sau khi sửa window_overrides.csv)
cd ../notebooks
python train_model.py                 # 5-fold CV 2 cấu hình, 40 epoch, ~1.5-2 giờ CPU
python train_model.py --final specaug_sm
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
- **Đánh giá**: 5-fold `StratifiedGroupKFold` theo **trial** (phân tầng theo loại hoạt động), 20% trial train làm validation cho early stopping. Không chia theo window (rò rỉ do window chồng 85%). Kèm **mô phỏng real-time**: chạy trên mọi window, báo động khi 2 window liên tiếp P(fall) >= 0.5.
- **Model**: MobileNetV2 pretrained ImageNet, fine-tune 4 block cuối, AdamW lr 1e-4, wd 1e-4, 40 epoch, patience 8. Người dùng muốn dùng deep learning (không dùng Random Forest/KNN).
- **Augmentation**: SpecAugment chính sách **SM** (Park và cộng sự, Interspeech 2019, Bảng 1: W=40, F=15, mF=2, T=70, p=0.2, mT=2), quy đổi cho 64x64: F = 15/80 x 64 = 12 bin, che thời gian <= min(70, 0.2 x 64) = 12 frame, không time warping, vùng che = giá trị trung bình. Giữ 2 cấu hình để báo cáo: `baseline` và `specaug_sm`.
  - Đã thử và loại: augmentation tự thiết kế (lật trục vận tốc, giảm SNR, co giãn vận tốc) - không có nguồn trích dẫn rõ. Tham khảo bài YOLO/K-LD7 (Sensors 2026, PMC13165757): augmentation lọc ngưỡng 32 dB của họ không cải thiện kết quả.
  - Giới hạn cần ghi trong báo cáo: micro-Doppler "thưa" hơn mel-spectrogram nên mặt nạ đôi khi che mất vệt yếu (ngã ngồi sang ngang 10/10 -> 6/10).

## Kết quả hiện tại (person_1: 110 trial = 50 fall / 60 non-fall; 404 window được chọn)
| | baseline | specaug_sm |
|---|---|---|
| accuracy / F1 (theo window) | 0.762 ± 0.084 / 0.756 ± 0.079 | 0.786 ± 0.085 / 0.785 ± 0.077 |
| val loss tốt nhất / khoảng cách train-val | 0.508 / 0.419 | 0.439 / 0.094 |
| phát hiện ngã (real-time) / trial non-fall bị báo nhầm | 44/50 / 22/60 | 41/50 / 21/60 |
**Sau PBC + chọn tay (2026-09-28; 109 trial, 426 window, 15 trial override, 4 trial bỏ khỏi train; log outputs/logs/cv_specaug/, đã ghi đè log cũ):**
| | baseline | specaug_sm |
|---|---|---|
| accuracy / F1 (window) | 0.746 ± 0.066 / 0.724 ± 0.066 | 0.752 ± 0.054 / 0.709 ± 0.036 |
| AUC theo window | 0.810 ± 0.095 | 0.856 ± 0.092 |
| val loss tốt nhất / gap | 0.536 / 0.421 | 0.434 / 0.164 |
| real-time @0.5: phát hiện / báo nhầm | 41/50 / 26/59 | 38/50 / 14/59 |
| real-time @0.35 (chọn trên test, chỉ tham khảo) | 46/50 / 32/59 | 46/50 / 21/59 |
Linear probe AUC 0.799 ± 0.060 (trước 0.765) -> dữ liệu gán nhãn mới tách lớp tốt hơn.
specaug_sm: precision 0.79 / recall 0.66 (thận trọng hơn); 3/5 fold đạt val loss tốt nhất ở epoch 32-40 -> trần 40 epoch đang chặn.
Linear probe AUC 0.765 (dữ liệu quy trình cũ 0.74; mục tiêu >= 0.85). Dữ liệu quy trình cũ: fine-tune không học được (val loss ≈ ln2).
Điểm yếu: báo nhầm với ngồi xuống / đứng lên / nhặt đồ; ngã sang ngang yếu (chuyển động vuông góc tia radar); vùng xa (~2.2 m) động tác chậm rất mờ.
Quy ước dấu vận tốc: **âm = tiến lại gần radar, dương = ra xa** (radar đặt ~1 m, hướng đối diện người).

## Việc đang dở / tiếp theo
1. **`window_selection.py` dùng Power Burst Curve (2026-09-28), CHƯA train lại**:
   - Nguồn: Guendel (hướng dẫn Amin), luận văn ThS Villanova 2019, arXiv:2001.01556 mục 3.2 (đã đọc); PBC gốc: Wu và cộng sự IET RSN 2015, Amin và cộng sự IEEE SPM 2016 (chưa đọc bản đầy đủ).
   - PBC = tổng công suất tuyến tính bỏ |v| <= 0.11 m/s (Guendel bỏ |f|<20 Hz ở 25 GHz ≈ 0.12 m/s), trung bình trượt 5 mẫu; ngưỡng min + 3%(max-min) của trial ("found empirically" trong luận văn);
     đỉnh trong 5 s sau bíp; động tác = đoạn liên tục vượt ngưỡng quanh đỉnh; chọn mọi window chứa trọn, không có -> window chồng lấp nhiều nhất + in "DUYỆT TAY". Walking: mọi window.
   - Kết quả (109 trial, đã loại nonfall_sitting_down_003): 402 window (fall 189/50 trial, non-fall 213/59); 10 trial cần duyệt tay (đoạn động tác dài: nhiễu nền > 3% ở trial yếu/xa, hoặc dính cử động trước bíp).
   - So sánh `--rule sigma` (trung vị + 3·1.4826·MAD trước bíp, tự đề xuất, không có nguồn): 435 window, 8 trial cần duyệt tay; 93 trial cả 2 cùng tìm được: cùng đỉnh, lệch bắt đầu/kết thúc trung vị 0.2/0.3 s.
   - Còn lại: người dùng duyệt 10 trial -> window_overrides.csv; gán tay ~20-30 trial để đo sai lệch; train lại so sánh.
2. Thu person_2..5 (rải đều vùng gần/giữa/xa cho cả fall và non-fall, đa dạng hướng so với radar, cân nhắc tăng đếm ngược lên 5 s); sau đó đánh giá leave-one-person-out.
3. Pipeline real-time trên Raspberry Pi (`raspberry_pi/src/*` đang rỗng).

## Quy ước làm việc
- Giải thích rõ cơ sở/nguồn cho mọi con số và lựa chọn (bài báo, vật lý, hoặc thực nghiệm); nói thẳng khi một con số là tự chọn.
- Kiểm chứng bằng số liệu trước khi đổi pipeline; ảnh "đẹp với mắt" không đồng nghĩa model học tốt hơn.
- Khi sửa pipeline, xác nhận đầu ra giống hệt bản trước (so sánh .npy/csv) nếu thay đổi không nhằm đổi kết quả.
- Không tự xóa/di chuyển dữ liệu raw; khi người dùng hỏi "chưa cần sửa" thì chỉ giải thích.
- `.gitignore` bỏ qua ai/data/processed/ trừ exclude.csv + window_overrides.csv; các file processed/__pycache__ đã commit trước đó vẫn đang được git theo dõi (cần `git rm -r --cached` nếu muốn bỏ). Log train cũ bị ghi đè -> luôn dùng `--out-name` riêng.
