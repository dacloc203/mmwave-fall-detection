# References — Radar Fall Detection

Tổng hợp **29 tài liệu tham khảo** đã trích dẫn chính thức (`[1]`–`[29]`) trong báo cáo KLTN, làm cơ sở lý thuyết, thuật toán, thông số phần cứng, chuẩn giao thức và đối chiếu thực nghiệm cho hệ thống phát hiện té ngã dùng radar sóng milimet **Acconeer XM125/A121 (60,5 GHz)** và mạng **MobileNetV2** trên **Raspberry Pi 4**.

**Mục lục:** [1. Nền tảng](#1-nền-tảng-micro-doppler--radar-fall-detection) · [2. Tổng quan](#2-tổng-quan--so-sánh-phương-pháp) · [3. PBC](#3-thuật-toán-chọn-cửa-sổ--power-burst-curve) · [4. Tăng cường dữ liệu](#4-tăng-cường-dữ-liệu) · [5. Deep Learning](#5-deep-learning) · [6. Hậu xử lý & Đánh giá](#6-hậu-xử-lý--đánh-giá-mức-sự-kiện) · [7. Nghiên cứu liên quan](#7-các-công-trình-liên-quan-về-radar-fall-detection--har) · [8. Tài liệu tiếng Việt](#8-tài-liệu-tiếng-việt-tham-khảo) · [9. Datasheet phần cứng](#9-datasheet--tài-liệu-kỹ-thuật-phần-cứng) · [10. Giao thức truyền thông](#10-chuẩn-giao-thức-truyền-thông) · [11. Phần mềm & Ứng dụng di động](#11-tài-liệu-phần-mềm--ứng-dụng-di-động)

---

## Tra cứu nhanh

### Nền tảng

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[9]` | [`chen2006microdoppler`](#9-chen2006microdoppler) | Cơ sở vật lý hiệu ứng Doppler / micro-Doppler | `2.1.2` | 2006 | IEEE TAES 42(1) |
| `[10]` | [`amin2016radarsig`](#10-amin2016radarsig) | Đặc trưng té ngã & thang công suất dải động rộng (dB) | `2.1.2, 2.2.3` | 2016 | IEEE SPM 33(2) |

### Tổng quan

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[12]` | [`hu2023survey`](#12-hu2023survey) | So sánh hướng đặc trưng thủ công và CNN trên radar | `2.3.1` | 2023 | [arXiv:2312.04037](https://arxiv.org/abs/2312.04037) |

### Power Burst Curve (PBC)

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[26]` | [`amin2020contiguous`](#26-amin2020contiguous) | Định vị đoạn chuyển động `[onset, offset]` để gán nhãn cửa sổ ngã | `3.3.1` | 2020 | [DOI](https://doi.org/10.1049/iet-rsn.2019.0585) |

### Tăng cường dữ liệu

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[15]` | [`she2021radarspecaugment`](#15-she2021radarspecaugment) | Tăng cường ảnh phổ trên lưới `64×64` giảm quá khớp ở mức `full` | `2.3.4, 4.2.2` | 2021 | [DOI](https://doi.org/10.1109/LSENS.2021.3061561) |

### Deep Learning

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[13]` | [`sandler2018mobilenetv2`](#13-sandler2018mobilenetv2) | Kiến trúc xương sống MobileNetV2 & chuẩn đầu vào 3 kênh `224×224` | `2.3.2, 3.4.5` | 2018 | [arXiv:1801.04381](https://arxiv.org/abs/1801.04381) |
| `[14]` | [`ayaz2025radar`](#14-ayaz2025radar) | Luận chứng chọn STFT + MobileNetV2 & kỹ thuật Transfer Learning | `2.3.2, 2.3.3` | 2025 | [DOI](https://doi.org/10.3390/s25030724) |
| `[29]` | [`chattopadhyay2018gradcampp`](#29-chattopadhyay2018gradcampp) | Trực quan hóa vùng chú ý của mô hình bằng Grad-CAM++ | `4.2.1, 4.2.2` | 2018 | [arXiv:1710.11063](https://arxiv.org/abs/1710.11063) |

### Hậu xử lý & Đánh giá

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[27]` | [`yang2026lfnet`](#27-yang2026lfnet) | Khung đánh giá hai tầng (window-level & event-level) | `4.2.1` | 2026 | [DOI](https://doi.org/10.1007/s11063-026-11851-4) |
| `[28]` | [`oh2026fmcw`](#28-oh2026fmcw) | Đánh giá mức sự kiện / phiên chạy liên tục trên thiết bị biên | `4.2.1` | 2026 | [DOI](https://doi.org/10.3390/s26196189) |

### Nghiên cứu liên quan

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[4]` | [`taylor2021radar`](#4-taylor2021radar) | Đối chiếu tổng quan HAR radar & khoảng trống thiếu tầng cảnh báo | `1.1.2, 1.2.1` | 2021 | [DOI](https://doi.org/10.3390/s21113881) |
| `[5]` | [`saho2022restroom`](#5-saho2022restroom) | Đối chiếu giải pháp radar Doppler kép và bất tiện thiết bị đeo/camera | `1.1.2, 1.2.1` | 2022 | [DOI](https://doi.org/10.3390/s22051721) |
| `[6]` | [`gianoglio2023onedge`](#6-gianoglio2023onedge) | Tham chiếu triển khai Raspberry Pi 4, fine-tune và Group 5-fold CV | `1.1.2, 2.3.3, 3.3.2` | 2023 | [DOI](https://doi.org/10.1109/TII.2023.3316164) |
| `[7]` | [`cho2025bnn`](#7-cho2025bnn) | Tham chiếu BNN, STFT, chuẩn hóa min-max, thu mẫu & chỉ số đánh giá | `1.1.2, 1.2.1, 2.2.2, 2.2.4, 3.3.1, 4.2.1` | 2025 | [DOI](https://doi.org/10.3390/app15020546) |
| `[11]` | [`seflek2026yolo`](#11-seflek2026yolo) | Minh họa phổ đồ, khử DC, hàm cửa sổ Hamming, FFT và nén dB | `2.1.2, 2.2.1, 2.2.2, 2.2.3` | 2026 | [DOI](https://doi.org/10.3390/s26092650) |

### Tài liệu tiếng Việt

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[1]` | [`nhut2025skeleton`](#1-nhut2025skeleton) | Bối cảnh té ngã người cao tuổi & đối chiếu hướng camera khung xương | `Mở đầu, 1.1.1, 1.2.1` | 2025 | [VJOL TDM](https://vjol.info.vn/index.php/tdm) |
| `[2]` | [`minh2024iot`](#2-minh2024iot) | Đối chiếu hướng thiết bị đeo IoT trong nước và hạn chế sử dụng | `1.1.1, 1.2.1` | 2024 | [Tự động hóa ngày nay](https://tudonghoangaynay.vn/ung-dung-cong-nghe-iot-va-hoc-may-trong-giam-sat-suc-khoe-va-phat-hien-te-nga-o-nguoi-cao-tuoi-10821.html) |
| `[3]` | [`binh2025microdoppler`](#3-binh2025microdoppler) | Nghiên cứu xử lý phổ micro-Doppler radar trong nước dưới nhiễu | `1.1.1` | 2025 | [DOI](https://doi.org/10.70879/e8LoeQEPS) |

### Datasheet & Tài liệu kỹ thuật phần cứng

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[8]` | [`acconeer2026docs`](#8-acconeer2026docs) | Nguyên lý PCR, Sparse IQ, quy ước dấu $v = dR/dt$ và `acconeer-exptool` | `2.1.1, 2.1.2, 2.4.2, 3.3.1, 3.4.2` | 2026 | [docs.acconeer.com](https://docs.acconeer.com/en/latest/index.html) |
| `[16]` | [`raspberrypi2026pi4brief`](#16-raspberrypi2026pi4brief) | Thông số kỹ thuật, UART và cấp nguồn 5 V – 3 A cho Raspberry Pi 4 | `2.4.1, 2.5.1, 3.2.2` | 2026 | [PDF](https://pip-assets.raspberrypi.com/categories/545-raspberry-pi-4-model-b/documents/RP-008344-DS-7-raspberry-pi-4-product-brief.pdf) |
| `[17]` | [`acconeer2023xm125ds`](#17-acconeer2023xm125ds) | Thông số phần cứng, sơ đồ khối & giao tiếp UART 115200 bps XM125 | `2.4.2, 2.5.1, 3.4.2` | 2023 | [PDF (Mouser)](https://www.mouser.com/pdfDocs/XM125_datasheet-3133248.pdf) |
| `[18]` | [`simcom2024a7680c`](#18-simcom2024a7680c) | Thông số điện áp VBAT, dòng đỉnh, mạch nguồn & điều khiển A7680C | `2.4.3, 3.2.2, 3.4.6` | 2024 | [PDF (LCSC)](https://atta.szlcsc.com/upload/public/pdf/source/20250208/DCC98F31153DE58B745B696B56078F18.pdf) |
| `[19]` | [`ti2023lm2596`](#19-ti2023lm2596) | Thông số mạch hạ áp LM2596, sơ đồ điển hình & dòng tĩnh 5 mA | `2.4.4, 3.2.2` | 2023 | [TI PDF](https://www.ti.com/lit/ds/symlink/lm2596.pdf) |
| `[25]` | [`aos2024ao4407a`](#25-aos2024ao4407a) | MOSFET kênh P AO4407A khóa nguồn cho khối hạ áp SIM 4G | `3.2.2` | 2024 | [AOS PDF](https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf) |

### Chuẩn giao thức truyền thông

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[20]` | [`ietf2022rfc9110`](#20-ietf2022rfc9110) | Lý thuyết HTTP và API đồng bộ nhật ký sự kiện trên ứng dụng | `2.5.2, 3.1.2, 3.5.1` | 2022 | [DOI](https://doi.org/10.17487/RFC9110) |
| `[21]` | [`oasis2014mqtt311`](#21-oasis2014mqtt311) | Lý thuyết MQTT và triển khai QoS 1, LWT, retained, WebSocket | `2.5.2, 3.1.2, 3.4.6, 3.5.1–3.5.3` | 2014 | [OASIS](http://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html) |
| `[23]` | [`ietf1994rfc1661`](#23-ietf1994rfc1661) | Giao thức PPP thiết lập kết nối Internet dự phòng qua module SIM 4G | `3.1.1, 3.4.6` | 1994 | [DOI](https://doi.org/10.17487/RFC1661) |

### Tài liệu phần mềm & Ứng dụng di động

| Số | Khóa | Vai trò trong đồ án | Mục dùng | Năm | Liên kết |
|---|---|---|---|---|---|
| `[22]` | [`meta2026reactnative`](#22-meta2026reactnative) | Khung phát triển đa nền tảng cho ứng dụng `FallDetect` | `2.6, 3.5.1` | 2026 | [reactnative.dev](https://reactnative.dev/docs/intro-react-native-components) |
| `[24]` | [`google2026fcm`](#24-google2026fcm) | Thông báo đẩy FCM theo chủ đề `fall_alerts` khi ứng dụng chạy nền | `3.1.2, 3.5.1, 3.5.2` | 2026 | [Firebase Docs](https://firebase.google.com/docs/cloud-messaging) |

---

## 1. Nền tảng Micro-Doppler & Radar Fall Detection

### [9] `chen2006microdoppler`
- **Trích dẫn:** V. C. Chen, F. Li, S.-S. Ho, and H. Wechsler, "Micro-Doppler effect in radar: phenomenon, model, and simulation study," *IEEE Transactions on Aerospace and Electronic Systems*, vol. 42, no. 1, pp. 2–21, Jan. 2006.
- **Liên kết:** IEEE Log No. `T-AES/42/1/870577`
- **Áp dụng trong dự án:** Dùng tại **mục 2.1.2** để trình bày cơ sở vật lý hiệu ứng Doppler/micro-Doppler, công thức dịch tần $f_d = -(2/\lambda) \cdot dR/dt$ và điều kiện triệt tiêu tín hiệu khi góc lệch $\theta = 90^\circ$.

```bibtex
@article{chen2006microdoppler,
  author  = {Chen, Victor C. and Li, Fayin and Ho, Shen-Shyang and Wechsler, Harry},
  title   = {Micro-Doppler effect in radar: phenomenon, model, and simulation study},
  journal = {IEEE Transactions on Aerospace and Electronic Systems},
  year    = {2006},
  volume  = {42},
  number  = {1},
  pages   = {2--21},
  month   = jan
}
```

### [10] `amin2016radarsig`
- **Trích dẫn:** M. G. Amin, Y. D. Zhang, F. Ahmad, and K. C. Ho, "Radar Signal Processing for Elderly Fall Detection: The future for in-home monitoring," *IEEE Signal Processing Magazine*, vol. 33, no. 2, pp. 71–80, Mar. 2016.
- **Áp dụng trong dự án:** Dùng tại **mục 2.1.2 và 2.2.3** để giải thích bản chất mục tiêu tán xạ mở rộng nhiều bộ phận cơ thể, diễn biến gia tốc–giảm tốc đặc trưng của cú ngã và lý do phải nén dải động sang thang logarit dB để giữ đồng thời chi tiết phản xạ yếu của tay chân.

```bibtex
@article{amin2016radarsig,
  author  = {Amin, Moeness G. and Zhang, Yimin D. and Ahmad, Fauzia and Ho, K. C.},
  title   = {Radar Signal Processing for Elderly Fall Detection: The future for in-home monitoring},
  journal = {IEEE Signal Processing Magazine},
  year    = {2016},
  volume  = {33},
  number  = {2},
  pages   = {71--80},
  month   = mar
}
```

---

## 2. Tổng quan & So sánh phương pháp

### [12] `hu2023survey`
- **Trích dẫn:** S. Hu, S. Cao, N. Toosizadeh, J. Barton, M. G. Hector, and M. J. Fain, "A Survey on Radar-Based Fall Detection," *arXiv preprint arXiv:2312.04037*, Dec. 2023.
- **Liên kết:** https://arxiv.org/abs/2312.04037
- **Áp dụng trong dự án:** Dùng tại **mục 2.3.1** làm cơ sở lý luận chuyển từ cách trích xuất đặc trưng thủ công (đường bao phổ, băng thông Doppler, thống kê) sang dùng trực tiếp mạng CNN trích xuất đặc trưng không gian–thời gian trên ảnh phổ radar.

```bibtex
@article{hu2023survey,
  author  = {Hu, Shuting and Cao, Siyang and Toosizadeh, Nima and Barton, Jennifer and Hector, Melvin G. and Fain, Mindy J.},
  title   = {A Survey on Radar-Based Fall Detection},
  journal = {arXiv preprint arXiv:2312.04037},
  year    = {2023},
  url     = {https://arxiv.org/abs/2312.04037}
}
```

---

## 3. Thuật toán chọn cửa sổ — Power Burst Curve

### [26] `amin2020contiguous`
- **Trích dẫn:** M. G. Amin and R. G. Guendel, "Radar classifications of consecutive and contiguous human gross-motor activities," *IET Radar, Sonar & Navigation*, vol. 14, pp. 1417–1429, 2020, doi: 10.1049/iet-rsn.2019.0585.
- **Liên kết:** https://doi.org/10.1049/iet-rsn.2019.0585
- **Áp dụng trong dự án:** Dùng tại **mục 3.3.1** để xây dựng bộ chọn mẫu tự động theo đường cong bùng nổ công suất PBC (cài đặt trong `ai/src/window_selection.py`), xác định đoạn chuyển động `[onset, offset]` trong phiên ngã 12 s nhằm loại bỏ các cửa sổ đứng yên hoặc nằm bất động sau ngã khỏi tập dương tính.

```bibtex
@article{amin2020contiguous,
  author  = {Amin, Moeness G. and Guendel, Ronny G.},
  title   = {Radar classifications of consecutive and contiguous human gross-motor activities},
  journal = {IET Radar, Sonar \& Navigation},
  year    = {2020},
  volume  = {14},
  pages   = {1417--1429},
  doi     = {10.1049/iet-rsn.2019.0585}
}
```

---

## 4. Tăng cường dữ liệu

### [15] `she2021radarspecaugment`
- **Trích dẫn:** D. She, X. Lou, and W. Ye, "RadarSpecAugment: A Simple Data Augmentation Method for Radar-Based Human Activity Recognition," *IEEE Sensors Letters*, vol. 5, no. 4, Art. no. 7001004, Apr. 2021, doi: 10.1109/LSENS.2021.3061561.
- **Liên kết:** https://doi.org/10.1109/LSENS.2021.3061561
- **Áp dụng trong dự án:** Dùng tại **mục 2.3.4 và 4.2.2**; cài đặt trực tiếp trong `ai/notebooks/scripts/radar_augmentation.py` với ba phép biến đổi trên lưới `64×64` (dịch thời gian, nhiễu loạn tần số và dịch tần số), giúp cấu hình mở khóa toàn mạng `full` tăng `+0,0608` F1 qua kiểm chứng chéo 5-fold.

```bibtex
@article{she2021radarspecaugment,
  author  = {She, Donghong and Lou, Xin and Ye, Wenbin},
  title   = {RadarSpecAugment: A Simple Data Augmentation Method for Radar-Based Human Activity Recognition},
  journal = {IEEE Sensors Letters},
  year    = {2021},
  volume  = {5},
  number  = {4},
  pages   = {7001004},
  month   = apr,
  doi     = {10.1109/LSENS.2021.3061561}
}
```

---

## 5. Deep Learning

### [13] `sandler2018mobilenetv2`
- **Trích dẫn:** M. Sandler, A. Howard, M. Zhu, A. Zhmoginov, and L.-C. Chen, "MobileNetV2: Inverted Residuals and Linear Bottlenecks," in *2018 IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)*, 2018.
- **Liên kết:** https://arxiv.org/abs/1801.04381
- **Áp dụng trong dự án:** Dùng tại **mục 2.3.2 và 3.4.5** làm tài liệu gốc cho kiến trúc xương sống MobileNetV2 (tích chập tách rời theo chiều sâu, khối phần dư đảo ngược, nút thắt tuyến tính, minh họa Hình 2.4) và quy chuẩn nhân bản ảnh đầu vào 3 kênh `3×224×224` khi suy luận.

```bibtex
@inproceedings{sandler2018mobilenetv2,
  author    = {Sandler, Mark and Howard, Andrew and Zhu, Menglong and Zhmoginov, Andrey and Chen, Liang-Chieh},
  title     = {MobileNetV2: Inverted Residuals and Linear Bottlenecks},
  booktitle = {2018 IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)},
  year      = {2018},
  url       = {https://arxiv.org/abs/1801.04381}
}
```

### [14] `ayaz2025radar`
- **Trích dẫn:** F. Ayaz, B. Alhumaily, S. Hussain, M. A. Imran, K. Arshad, K. Assaleh, and A. Zoha, "Radar Signal Processing and Its Impact on Deep Learning-Driven Human Activity Recognition," *Sensors*, vol. 25, no. 3, Art. no. 724, Jan. 2025, doi: 10.3390/s25030724.
- **Liên kết:** https://doi.org/10.3390/s25030724
- **Áp dụng trong dự án:** Dùng tại **mục 2.3.2 và 2.3.3** để biện luận lựa chọn kết hợp **STFT + MobileNetV2** cân bằng độ chính xác và tốc độ xử lý so với biến đổi Wigner–Ville hay các mạng nặng hơn, đồng thời lý giải vai trò học chuyển giao (Transfer Learning) từ ImageNet khi dữ liệu radar có quy mô vừa.

```bibtex
@article{ayaz2025radar,
  author  = {Ayaz, Fahad and Alhumaily, Basim and Hussain, Sajjad and Imran, Muhammad Ali and Arshad, Kamran and Assaleh, Khaled and Zoha, Ahmed},
  title   = {Radar Signal Processing and Its Impact on Deep Learning-Driven Human Activity Recognition},
  journal = {Sensors},
  year    = {2025},
  volume  = {25},
  number  = {3},
  pages   = {724},
  month   = jan,
  doi     = {10.3390/s25030724}
}
```

### [29] `chattopadhyay2018gradcampp`
- **Trích dẫn:** A. Chattopadhyay, A. Sarkar, P. Howlader, and V. N. Balasubramanian, "Grad-CAM++: Improved Visual Explanations for Deep Convolutional Networks," in *2018 IEEE Winter Conference on Applications of Computer Vision (WACV)*, 2018.
- **Liên kết:** https://arxiv.org/abs/1710.11063
- **Áp dụng trong dự án:** Dùng tại **mục 4.2.1 và 4.2.2** (cài đặt trong `ai/notebooks/model_eval.ipynb`) để lập bản đồ chú ý trên 917 cửa sổ TP và các ca thực địa sai, qua đó định lượng tỷ trọng chú ý vào vùng PBC (`60,5%`) và phát hiện điểm yếu mô hình dễ nhầm ở các pha chuyển động rồi dừng đột ngột.

```bibtex
@inproceedings{chattopadhyay2018gradcampp,
  author    = {Chattopadhyay, Aditya and Sarkar, Anirban and Howlader, Prantik and Balasubramanian, Vineeth N.},
  title     = {Grad-CAM++: Improved Visual Explanations for Deep Convolutional Networks},
  booktitle = {2018 IEEE Winter Conference on Applications of Computer Vision (WACV)},
  year      = {2018},
  url       = {https://arxiv.org/abs/1710.11063}
}
```

---

## 6. Hậu xử lý & Đánh giá mức sự kiện

### [27] `yang2026lfnet`
- **Trích dẫn:** Z. Yang, L. Li, Z. Ren, Q. Meng, Y. Xue, C. Bu, L. Tao, K. Xiong, and D. Liu, "Lightweight Multi-channel Fall Detection on Smartphone Accelerometers with Probabilistic Calibration and Event-Level Evaluation," *Neural Processing Letters*, vol. 58, Art. no. 44, May 2026, doi: 10.1007/s11063-026-11851-4.
- **Liên kết:** https://doi.org/10.1007/s11063-026-11851-4
- **Áp dụng trong dự án:** Dùng tại **mục 4.2.1** làm cơ sở thiết kế giao thức đánh giá hai tầng tách biệt giữa phân loại cửa sổ rời rạc (window-level) và hiệu quả cảnh báo trên chuỗi thời gian liên tục (event-level) trong `ai/notebooks/postprocessing_eval.ipynb`.

```bibtex
@article{yang2026lfnet,
  author  = {Yang, Zhiyuan and Li, Liang and Ren, Zhiqiang and Meng, Qinghua and Xue, Yijia and Bu, Can and Tao, Liangze and Xiong, Kai and Liu, Dongren},
  title   = {Lightweight Multi-channel Fall Detection on Smartphone Accelerometers with Probabilistic Calibration and Event-Level Evaluation},
  journal = {Neural Processing Letters},
  year    = {2026},
  volume  = {58},
  pages   = {44},
  month   = may,
  doi     = {10.1007/s11063-026-11851-4}
}
```

### [28] `oh2026fmcw`
- **Trích dẫn:** J.-H. Oh, Y.-J. Park, S.-I. Kim, J.-H. Kim, J.-Y. Lee, Y. Shankar, and E.-J. Kim, "Real-Time Fall Detection in Indoor Environments Using FMCW Radar and Lightweight Ensemble CNN on Edge Devices," *Sensors*, vol. 26, no. 19, Art. no. 6189, Sep. 2026, doi: 10.3390/s26196189.
- **Liên kết:** https://doi.org/10.3390/s26196189
- **Áp dụng trong dự án:** Dùng tại **mục 4.2.1** để tham chiếu bộ chỉ số đánh giá tầng sự kiện (Event Recall, Event Precision, Event F1, tỷ lệ phiên báo nhầm và độ trễ phát hiện) khi phát lại toàn bộ 679 phiên ghi theo bước trượt thực tế 0,5 s.

```bibtex
@article{oh2026fmcw,
  author  = {Oh, Ju-Hong and Park, Young-Joon and Kim, Seon-In and Kim, Ji-Hyoung and Lee, Jin-Yong and Shankar, Yogesh and Kim, Eui-Jong},
  title   = {Real-Time Fall Detection in Indoor Environments Using FMCW Radar and Lightweight Ensemble CNN on Edge Devices},
  journal = {Sensors},
  year    = {2026},
  volume  = {26},
  number  = {19},
  pages   = {6189},
  month   = sep,
  doi     = {10.3390/s26196189}
}
```

---

## 7. Các công trình liên quan về Radar Fall Detection / HAR

### [4] `taylor2021radar`
- **Trích dẫn:** W. Taylor, K. Dashtipour, S. A. Shah, A. Hussain, Q. H. Abbasi, and M. A. Imran, "Radar Sensing for Activity Classification in Elderly People Exploiting Micro-Doppler Signatures Using Machine Learning," *Sensors*, vol. 21, no. 11, Art. no. 3881, Jun. 2021, doi: 10.3390/s21113881.
- **Liên kết:** https://doi.org/10.3390/s21113881
- **Áp dụng trong dự án:** Dùng tại **mục 1.1.2 và 1.2.1** để tổng quan giai đoạn ứng dụng học sâu/học máy trên dữ liệu phổ micro-Doppler công khai (6 hoạt động) và chỉ ra khoảng trống các công trình chỉ dừng ở phân loại ngoại tuyến mà chưa hoàn thiện chu trình cảnh báo IoT tại gia đình.

```bibtex
@article{taylor2021radar,
  author  = {Taylor, William and Dashtipour, Kia and Shah, Syed Aziz and Hussain, Amir and Abbasi, Qammer H. and Imran, Muhammad A.},
  title   = {Radar Sensing for Activity Classification in Elderly People Exploiting Micro-Doppler Signatures Using Machine Learning},
  journal = {Sensors},
  year    = {2021},
  volume  = {21},
  number  = {11},
  pages   = {3881},
  month   = jun,
  doi     = {10.3390/s21113881}
}
```

### [5] `saho2022restroom`
- **Trích dẫn:** K. Saho, S. Hayashi, M. Tsuyama, L. Meng, and M. Masugi, "Machine Learning-Based Classification of Human Behaviors and Falls in Restroom via Dual Doppler Radar Measurements," *Sensors*, vol. 22, no. 5, Art. no. 1721, Feb. 2022, doi: 10.3390/s22051721.
- **Liên kết:** https://doi.org/10.3390/s22051721
- **Áp dụng trong dự án:** Dùng tại **mục 1.1.2 và 1.2.1** để đối chiếu hướng bố trí hai radar Doppler đặt trần/tường trong không gian kín nhằm khắc phục vùng mù góc nhìn và hỗ trợ luận điểm ưu thế bảo mật riêng tư của radar so với camera.

```bibtex
@article{saho2022restroom,
  author  = {Saho, Kenshi and Hayashi, Sora and Tsuyama, Mutsuki and Meng, Lin and Masugi, Masao},
  title   = {Machine Learning-Based Classification of Human Behaviors and Falls in Restroom via Dual Doppler Radar Measurements},
  journal = {Sensors},
  year    = {2022},
  volume  = {22},
  number  = {5},
  pages   = {1721},
  month   = feb,
  doi     = {10.3390/s22051721}
}
```

### [6] `gianoglio2023onedge`
- **Trích dẫn:** C. Gianoglio, A. Mohanna, A. Rizik, L. Moroney, and M. Valle, "On Edge Human Action Recognition Using Radar-Based Sensing and Deep Learning," *IEEE Transactions on Industrial Informatics*, 2023, doi: 10.1109/TII.2023.3316164.
- **Liên kết:** https://doi.org/10.1109/TII.2023.3316164
- **Áp dụng trong dự án:** Dùng tại **mục 1.1.2, 2.3.3 và 3.3.2** để đối chiếu hướng triển khai nhận diện hành động radar trực tiếp trên Raspberry Pi 4, kế thừa chiến lược tinh chỉnh (*partial/full fine-tuning*) mạng tiền huấn luyện và giao thức kiểm chứng chéo 5-fold theo nhóm phiên ghi.

```bibtex
@article{gianoglio2023onedge,
  author  = {Gianoglio, Christian and Mohanna, Ammar and Rizik, Ali and Moroney, Laurence and Valle, Maurizio},
  title   = {On Edge Human Action Recognition Using Radar-Based Sensing and Deep Learning},
  journal = {IEEE Transactions on Industrial Informatics},
  year    = {2023},
  doi     = {10.1109/TII.2023.3316164}
}
```

### [7] `cho2025bnn`
- **Trích dẫn:** H. Cho, S. Kang, Y. Sim, S. Lee, and Y. Jung, "Fall Detection Based on Continuous Wave Radar Sensor Using Binarized Neural Networks," *Applied Sciences*, vol. 15, no. 2, Art. no. 546, Jan. 2025, doi: 10.3390/app15020546.
- **Liên kết:** https://doi.org/10.3390/app15020546
- **Áp dụng trong dự án:** Dùng xuyên suốt tại **mục 1.1.2, 1.2.1, 2.2.2, 2.2.4, 3.3.1 và 4.2.1** để đối chiếu hướng tối ưu mô hình nhẹ (BNN), làm cơ sở cho phép biến đổi STFT, chuẩn hóa min-max theo cửa sổ, tổ chức kịch bản thu đa hướng và hệ công thức đánh giá từ ma trận nhầm lẫn `(4.1)–(4.5)`.

```bibtex
@article{cho2025bnn,
  author  = {Cho, Hyeongwon and Kang, Soongyu and Sim, Yunseong and Lee, Seongjoo and Jung, Yunho},
  title   = {Fall Detection Based on Continuous Wave Radar Sensor Using Binarized Neural Networks},
  journal = {Applied Sciences},
  year    = {2025},
  volume  = {15},
  number  = {2},
  pages   = {546},
  month   = jan,
  doi     = {10.3390/app15020546}
}
```

### [11] `seflek2026yolo`
- **Trích dẫn:** I. Seflek and M. Barstuğan, "Radar-Based Fall Detection Using Micro-Doppler Signatures: A Comparative Analysis of YOLO Architectures," *Sensors*, vol. 26, no. 9, Art. no. 2650, 2026, doi: 10.3390/s26092650.
- **Liên kết:** https://doi.org/10.3390/s26092650
- **Áp dụng trong dự án:** Dùng tại **mục 2.1.2, 2.2.1, 2.2.2 và 2.2.3** để minh họa phổ đồ micro-Doppler (Hình 2.3) và trích dẫn quy trình tiền xử lý tín hiệu số: khử DC bằng trừ trung bình phức, nhân cửa sổ Hamming, STFT và chuyển sang thang logarit dB.

```bibtex
@article{seflek2026yolo,
  author  = {Seflek, Ibrahim and Barstu{\u{g}}an, M{\"u}cahid},
  title   = {Radar-Based Fall Detection Using Micro-Doppler Signatures: A Comparative Analysis of YOLO Architectures},
  journal = {Sensors},
  year    = {2026},
  volume  = {26},
  number  = {9},
  pages   = {2650},
  doi     = {10.3390/s26092650}
}
```

---

## 8. Tài liệu tiếng Việt tham khảo

### [1] `nhut2025skeleton`
- **Trích dẫn:** Đỗ Trí Nhựt và Lê Thị Thủy, "Ứng dụng học sâu trong phát hiện té ngã dựa trên dữ liệu khung xương," *Tạp chí Khoa học Đại học Thủ Dầu Một*, số 4(77)-2025, trang 34–43, 2025.
- **Liên kết:** https://vjol.info.vn/index.php/tdm (ISSN in: 1859-4433, online: 2615-9635)
- **Áp dụng trong dự án:** Dùng tại **Mở đầu, mục 1.1.1 và 1.2.1** để dẫn chứng tính cấp thiết của bài toán té ngã người cao tuổi và đối chiếu hướng thị giác máy tính (MediaPipe Pose 33 điểm mốc) với hạn chế phụ thuộc ánh sáng, góc khuất và quyền riêng tư.

```bibtex
@article{nhut2025skeleton,
  author  = {Đỗ, Trí Nhựt and Lê, Thị Thủy},
  title   = {Ứng dụng học sâu trong phát hiện té ngã dựa trên dữ liệu khung xương},
  journal = {Tạp chí Khoa học Đại học Thủ Dầu Một},
  year    = {2025},
  number  = {4(77)},
  pages   = {34--43}
}
```

### [2] `minh2024iot`
- **Trích dẫn:** N. C. N. Minh, D. X. Đạt, và V. Q. Việt, "Ứng dụng công nghệ IoT và học máy trong giám sát sức khỏe và phát hiện té ngã ở người cao tuổi," *Tạp chí Tự động hóa ngày nay*, 2024.
- **Liên kết:** https://tudonghoangaynay.vn/ung-dung-cong-nghe-iot-va-hoc-may-trong-giam-sat-suc-khoe-va-phat-hien-te-nga-o-nguoi-cao-tuoi-10821.html
- **Áp dụng trong dự án:** Dùng tại **mục 1.1.1 và 1.2.1** để trình bày hướng cảm biến đeo kết hợp IoT trong nước và phân tích nhược điểm gây bất tiện, phụ thuộc thói quen mang thiết bị và sạc pin hằng ngày.

```bibtex
@article{minh2024iot,
  author  = {Minh, N. C. N. and Đạt, D. X. and Việt, V. Q.},
  title   = {Ứng dụng công nghệ IoT và học máy trong giám sát sức khỏe và phát hiện té ngã ở người cao tuổi},
  journal = {Tạp chí Tự động hóa ngày nay},
  year    = {2024},
  url     = {https://tudonghoangaynay.vn/ung-dung-cong-nghe-iot-va-hoc-may-trong-giam-sat-suc-khoe-va-phat-hien-te-nga-o-nguoi-cao-tuoi-10821.html}
}
```

### [3] `binh2025microdoppler`
- **Trích dẫn:** Nguyễn Ngọc Bình và Nguyễn Thạc Dũng, "Nâng cao độ chính xác phân loại các hoạt động của con người dựa trên ảnh phổ có dấu hiệu micro-Doppler với sự tác động của nhiễu," *Tạp chí Khoa học Đại học Khánh Hòa*, số 4-2025, trang 8–15, 2025, doi: 10.70879/e8LoeQEPS.
- **Liên kết:** https://doi.org/10.70879/e8LoeQEPS
- **Áp dụng trong dự án:** Dùng tại **mục 1.1.1** để ghi nhận nghiên cứu trong nước ứng dụng radar sóng milimet và ảnh phổ micro-Doppler dưới tác động nhiễu, làm điểm đối chiếu chuyển từ mô phỏng nhận dạng thuần túy sang thiết bị nhúng cảnh báo hoàn chỉnh.

```bibtex
@article{binh2025microdoppler,
  author  = {Nguyễn, Ngọc Bình and Nguyễn, Thạc Dũng},
  title   = {Nâng cao độ chính xác phân loại các hoạt động của con người dựa trên ảnh phổ có dấu hiệu micro-Doppler với sự tác động của nhiễu},
  journal = {Tạp chí Khoa học Đại học Khánh Hòa},
  year    = {2025},
  number  = {4},
  pages   = {8--15},
  doi     = {10.70879/e8LoeQEPS}
}
```

---

## 9. Datasheet & Tài liệu kỹ thuật phần cứng

### [8] `acconeer2026docs`
- **Trích dẫn:** Acconeer AB, *Acconeer docs - Home (PCR Technology and A121 Sparse IQ)*, 2026.
- **Liên kết:** https://docs.acconeer.com/en/latest/index.html
- **Áp dụng trong dự án:** Dùng xuyên suốt tại **mục 2.1.1, 2.1.2, 2.4.2, 3.3.1 và 3.4.2** cho nguyên lý radar xung kết hợp (PCR), biểu diễn phức I/Q (Hình 2.1–2.2), dịch vụ Sparse IQ (điểm/quét/khung, 4 byte/mẫu), quy ước dấu vận tốc $v = dR/dt$ của cảm biến A121 và giao tiếp qua thư viện `acconeer-exptool`.

```bibtex
@manual{acconeer2026docs,
  title        = {Acconeer docs - Home},
  organization = {Acconeer AB},
  year         = {2026},
  url          = {https://docs.acconeer.com/en/latest/index.html}
}
```

### [16] `raspberrypi2026pi4brief`
- **Trích dẫn:** Raspberry Pi Ltd., *Raspberry Pi 4 Model B Product Brief*, Document ID: RP-008344-DS-7, Oct. 2026.
- **Liên kết:** https://pip-assets.raspberrypi.com/categories/545-raspberry-pi-4-model-b/documents/RP-008344-DS-7-raspberry-pi-4-product-brief.pdf
- **Áp dụng trong dự án:** Dùng tại **mục 2.4.1, 2.5.1 và 3.2.2** cho thông số phần cứng trung tâm xử lý tại biên (Hình 2.6, Bảng 2.1), cấu hình chân UART TX/RX trên GPIO 14/15 và tiêu chuẩn nguồn cấp khuyến nghị 5 V – 3 A qua USB-C.

```bibtex
@manual{raspberrypi2026pi4brief,
  title        = {Raspberry Pi 4 Model B Product Brief},
  organization = {Raspberry Pi Ltd.},
  note         = {Document ID: RP-008344-DS-7},
  year         = {2026},
  month        = oct,
  url          = {https://pip-assets.raspberrypi.com/categories/545-raspberry-pi-4-model-b/documents/RP-008344-DS-7-raspberry-pi-4-product-brief.pdf}
}
```

### [17] `acconeer2023xm125ds`
- **Trích dẫn:** Acconeer AB, *Entry+ Module XM125 Datasheet v1.2*, Oct. 4, 2023.
- **Liên kết:** https://www.mouser.com/pdfDocs/XM125_datasheet-3133248.pdf
- **Áp dụng trong dự án:** Dùng tại **mục 2.4.2, 2.5.1 và 3.4.2** cho thông số phần cứng module XM125 (Hình 2.7–2.8, Bảng 2.2), đặc tả cảm biến A121 60,5 GHz, MCU STM32L431 và giới hạn thông lượng cổng UART mặc định 115200 bps cấu hình 8N1 (11.520 byte/s).

```bibtex
@manual{acconeer2023xm125ds,
  title        = {Entry+ Module XM125 Datasheet v1.2},
  organization = {Acconeer AB},
  year         = {2023},
  month        = oct,
  url          = {https://www.mouser.com/pdfDocs/XM125_datasheet-3133248.pdf}
}
```

### [18] `simcom2024a7680c`
- **Trích dẫn:** SIMCom Wireless Solutions, *A7680C Hardware Design Manual*, ver. 1.05, Aug. 2024.
- **Liên kết:** https://atta.szlcsc.com/upload/public/pdf/source/20250208/DCC98F31153DE58B745B696B56078F18.pdf
- **Áp dụng trong dự án:** Dùng tại **mục 2.4.3, 3.2.2 và 3.4.6** cho sơ đồ khối (Hình 2.9), bảng thông số điện áp VBAT (3,4–4,2 V), dòng đỉnh phát xạ khi thiết kế nguồn riêng 2 cell Li-ion 18650 và trình tự điều khiển cấp/ngắt nguồn, chống cấp ngược điện áp qua UART.

```bibtex
@manual{simcom2024a7680c,
  title        = {A7680C hardware design manual},
  organization = {SIMCom Wireless Solutions},
  edition      = {v1.05},
  year         = {2024},
  month        = aug,
  url          = {https://atta.szlcsc.com/upload/public/pdf/source/20250208/DCC98F31153DE58B745B696B56078F18.pdf}
}
```

### [19] `ti2023lm2596`
- **Trích dẫn:** Texas Instruments, *LM2596 SIMPLE SWITCHER Power Converter 150-kHz 3-A Step-Down Voltage Regulator*, Datasheet SNVS124G, Rev. Mar. 2023.
- **Liên kết:** https://www.ti.com/lit/ds/symlink/lm2596.pdf
- **Áp dụng trong dự án:** Dùng tại **mục 2.4.4 và 3.2.2** cho nguyên lý mạch hạ áp xung 150 kHz, sơ đồ mạch ứng dụng điển hình (Hình 2.10), bảng thông số (Bảng 2.4) và dòng tĩnh điển hình (~5 mA) làm cơ sở tính toán hiệu quả tiết kiệm pin của khóa nguồn MOSFET.

```bibtex
@manual{ti2023lm2596,
  title        = {LM2596 SIMPLE SWITCHER Power Converter 150-kHz 3-A Step-Down Voltage Regulator},
  organization = {Texas Instruments},
  note         = {Datasheet SNVS124G},
  year         = {2023},
  month        = mar,
  url          = {https://www.ti.com/lit/ds/symlink/lm2596.pdf}
}
```

### [25] `aos2024ao4407a`
- **Trích dẫn:** Alpha & Omega Semiconductor, *AO4407A 30V P-Channel MOSFET*, Datasheet, Rev. 11.1, Mar. 2024.
- **Liên kết:** https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf
- **Áp dụng trong dự án:** Dùng tại **mục 3.2.2** làm phần tử đóng/cắt nhánh nguồn hạ áp nuôi module SIM 4G thông qua chân điều khiển `PWR_EN` (GPIO23), giúp loại bỏ dòng tiêu thụ tĩnh khi đang sử dụng Wi-Fi và bảo đảm ngắt nguồn an toàn.

```bibtex
@manual{aos2024ao4407a,
  title        = {AO4407A 30V P-Channel MOSFET},
  organization = {Alpha \& Omega Semiconductor},
  edition      = {Rev. 11.1},
  year         = {2024},
  month        = mar,
  url          = {https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf}
}
```

---

## 10. Chuẩn giao thức truyền thông

### [20] `ietf2022rfc9110`
- **Trích dẫn:** R. Fielding, M. Nottingham, and J. Reschke, Eds., "HTTP Semantics," *IETF*, RFC 9110, Jun. 2022, doi: 10.17487/RFC9110.
- **Liên kết:** https://doi.org/10.17487/RFC9110
- **Áp dụng trong dự án:** Dùng tại **mục 2.5.2, 3.1.2 và 3.5.1** để trình bày cơ sở mô hình yêu cầu–phản hồi không lưu trạng thái của HTTP và thiết kế dịch vụ gọi API đồng bộ nhật ký sự kiện trên ứng dụng di động.

```bibtex
@techreport{ietf2022rfc9110,
  author      = {Fielding, Roy and Nottingham, Mark and Reschke, Julian},
  title       = {HTTP Semantics},
  institution = {IETF},
  type        = {RFC},
  number      = {9110},
  year        = {2022},
  month       = jun,
  doi         = {10.17487/RFC9110}
}
```

### [21] `oasis2014mqtt311`
- **Trích dẫn:** A. Banks and R. Gupta, Eds., "MQTT Version 3.1.1," *OASIS Standard*, Oct. 2014.
- **Liên kết:** http://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html
- **Áp dụng trong dự án:** Dùng xuyên suốt tại **mục 2.5.2, 3.1.2, 3.4.6 và 3.5.1–3.5.3** cho mô hình Publish/Subscribe (Hình 2.11), chuẩn truyền thông IoT giữa Raspberry Pi, broker và ứng dụng `FallDetect` (QoS 1 / PUBACK, LWT `"offline"`, bản tin `retained` và MQTT over WebSocket cổng 9001).

```bibtex
@misc{oasis2014mqtt311,
  author       = {Banks, Andrew and Gupta, Rahul},
  title        = {MQTT Version 3.1.1},
  howpublished = {OASIS Standard},
  year         = {2014},
  month        = oct,
  url          = {http://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html}
}
```

### [23] `ietf1994rfc1661`
- **Trích dẫn:** W. Simpson, Ed., "The Point-to-Point Protocol (PPP)," *IETF*, RFC 1661, Jul. 1994, doi: 10.17487/RFC1661.
- **Liên kết:** https://doi.org/10.17487/RFC1661
- **Áp dụng trong dự án:** Dùng tại **mục 3.1.1 và 3.4.6** cho cơ chế thiết lập đường truyền IP dự phòng qua cổng UART với module SIM 4G A7680C (`raspberry_pi/src/alert/sim/`) khi mạng Wi-Fi mất kết nối hoặc không thông Internet.

```bibtex
@techreport{ietf1994rfc1661,
  author      = {Simpson, William},
  title       = {The Point-to-Point Protocol (PPP)},
  institution = {IETF},
  type        = {RFC},
  number      = {1661},
  year        = {1994},
  month       = jul,
  doi         = {10.17487/RFC1661}
}
```

---

## 11. Tài liệu phần mềm & Ứng dụng di động

### [22] `meta2026reactnative`
- **Trích dẫn:** Meta Platforms, Inc., "React Native Documentation: Core Components and Native Components; Fast Refresh," *React Native*, 2026.
- **Liên kết:** https://reactnative.dev/docs/intro-react-native-components | https://reactnative.dev/docs/fast-refresh
- **Áp dụng trong dự án:** Dùng tại **mục 2.6 và 3.5.1** làm nền tảng lý thuyết và công nghệ phát triển ứng dụng di động `FallDetect` bằng TypeScript (`mobile_app/FallDetectApp/`) phục vụ giám sát trạng thái, xác nhận cảnh báo và tra cứu nhật ký.

```bibtex
@misc{meta2026reactnative,
  author       = {{Meta Platforms, Inc.}},
  title        = {React Native Documentation: Core Components and Native Components; Fast Refresh},
  howpublished = {React Native},
  year         = {2026},
  url          = {https://reactnative.dev/docs/intro-react-native-components}
}
```

### [24] `google2026fcm`
- **Trích dẫn:** Google, "Firebase Cloud Messaging (Overview & Topic Messaging)," *Firebase Documentation*, 2026.
- **Liên kết:** https://firebase.google.com/docs/cloud-messaging | https://firebase.google.com/docs/cloud-messaging/topic-messaging
- **Áp dụng trong dự án:** Dùng tại **mục 3.1.2, 3.5.1 và 3.5.2** cho kênh gửi thông báo đẩy ưu tiên cao qua chủ đề `fall_alerts`, giúp điện thoại nhận cảnh báo té ngã và lượt nhắc lại mỗi 5 s ngay cả khi ứng dụng chạy nền hoặc đã đóng.

```bibtex
@misc{google2026fcm,
  author       = {Google},
  title        = {Firebase Cloud Messaging (Overview \& Topic Messaging)},
  howpublished = {Firebase Documentation},
  year         = {2026},
  url          = {https://firebase.google.com/docs/cloud-messaging}
}
```
