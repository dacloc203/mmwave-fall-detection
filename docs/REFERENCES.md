# References — Radar Fall Detection

Tổng hợp tài liệu khoa học làm cơ sở lý thuyết, thuật toán và đối chiếu thực nghiệm cho hệ thống phát hiện té ngã dùng radar sóng milimet **Acconeer XM125/A121 (60.5 GHz)** và mạng **MobileNetV2**.

**Mục lục:** [1. Nền tảng](#1-nền-tảng-micro-doppler--radar-fall-detection) · [2. Tổng quan](#2-tổng-quan--so-sánh-phương-pháp) · [3. PBC](#3-thuật-toán-chọn-cửa-sổ--power-burst-curve) · [4. Tăng cường dữ liệu](#4-tăng-cường-dữ-liệu) · [5. Deep Learning](#5-deep-learning) · [6. Hậu xử lý & Đánh giá](#6-hậu-xử-lý--đánh-giá-mức-sự-kiện) · [7. Nghiên cứu liên quan](#7-các-công-trình-liên-quan-về-radar-fall-detection--har) · [8. Tài liệu tiếng Việt](#8-tài-liệu-tiếng-việt-tham-khảo)

---

## Tra cứu nhanh

### Nền tảng

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`chen2006microdoppler`](#chen2006microdoppler) | Lý thuyết hiệu ứng micro-Doppler | 2006 | IEEE TAES 42(1) |
| [`wu2015radar`](#wu2015radar) | Đặc trưng Doppler & phát hiện ngã | 2015 | [DOI](https://doi.org/10.1049/iet-rsn.2014.0250) |
| [`amin2016radarsig`](#amin2016radarsig) | Xử lý tín hiệu radar phát hiện ngã | 2016 | IEEE SPM 33(2) |
| [`jokanovic2016deep`](#jokanovic2016deep) | Deep learning trên phổ TF phát hiện ngã | — | — |

### Tổng quan

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`erol_spie_comparison`](#erol_spie_comparison) | So sánh 4 nhóm đặc trưng micro-Doppler | — | SPIE |
| [`hu2023survey`](#hu2023survey) | Tổng quan radar phát hiện ngã (74 bài) | 2023 | [arXiv:2312.04037](https://arxiv.org/abs/2312.04037) |

### Power Burst Curve (PBC)

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`amin2020contiguous`](#amin2020contiguous) | Phân loại hoạt động liên tiếp & PBC | 2020 | [DOI](https://doi.org/10.1049/iet-rsn.2019.0585) |

### Tăng cường dữ liệu

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`she2021radarspecaugment`](#she2021radarspecaugment) | RadarSpecAugment (time/freq shift & dist.) | 2021 | [DOI](https://doi.org/10.1109/LSENS.2021.3061561) |

### Deep Learning

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`howard2017mobilenets`](#howard2017mobilenets) | MobileNetV1 (depthwise separable conv) | 2017 | [arXiv:1704.04861](https://arxiv.org/abs/1704.04861) |
| [`sandler2018mobilenetv2`](#sandler2018mobilenetv2) | MobileNetV2 (inverted residuals) | 2018 | [arXiv:1801.04381](https://arxiv.org/abs/1801.04381) |
| [`selvaraju2016gradcam`](#selvaraju2016gradcam) | Grad-CAM giải thích vùng chú ý CNN | 2016 | [arXiv:1610.02391](https://arxiv.org/abs/1610.02391) |
| [`chattopadhyay2018gradcampp`](#chattopadhyay2018gradcampp) | Grad-CAM++ cải thiện định vị vùng chú ý CNN | 2018 | [arXiv:1710.11063](https://arxiv.org/abs/1710.11063) |
| [`geirhos2020shortcut`](#geirhos2020shortcut) | Shortcut Learning trong mạng nơ-ron sâu | 2020 | [DOI](https://doi.org/10.1038/s42256-020-00257-z) |
| [`long2024tinyml`](#long2024tinyml) | Triển khai MobileNetV2 trên Raspberry Pi | 2024 | REV-ECIT 2024 |
| [`ayaz2025radar`](#ayaz2025radar) | So sánh STFT/SPWVD với MobileNetV2 | 2025 | [DOI](https://doi.org/10.3390/s25030724) |

### Hậu xử lý & Đánh giá

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`yang2026lfnet`](#yang2026lfnet) | Hiệu chuẩn xác suất & đánh giá mức sự kiện | 2026 | [DOI](https://doi.org/10.1007/s11063-026-11851-4) |
| [`oh2026fmcw`](#oh2026fmcw) | Radar FMCW & đánh giá mức sự kiện thực nghiệm | 2026 | [DOI](https://doi.org/10.3390/s26196189) |

### Nghiên cứu liên quan

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`taylor2021radar`](#taylor2021radar) | Phân loại ADL & té ngã micro-Doppler | 2021 | [DOI](https://doi.org/10.3390/s21113881) |
| [`saho2022restroom`](#saho2022restroom) | Radar Doppler kép phát hiện ngã nhà vệ sinh | 2022 | [DOI](https://doi.org/10.3390/s22051721) |
| [`gianoglio2023onedge`](#gianoglio2023onedge) | Triển khai biên Raspberry Pi 4, MobileNetV2 & Grad-CAM++ | 2023 | [DOI](https://doi.org/10.1109/TII.2023.3316164) |
| [`tan2024har`](#tan2024har) | Nhận diện HAR bằng 1D-CNN + BiGRU | 2024 | [DOI](https://doi.org/10.3390/s24082530) |
| [`cho2025bnn`](#cho2025bnn) | Phát hiện ngã radar CW dùng mạng nhị phân BNN | 2025 | [DOI](https://doi.org/10.3390/app15020546) |
| [`cho2026fpga`](#cho2026fpga) | Triển khai FPGA phát hiện ngã radar CW | 2026 | [DOI](https://doi.org/10.3390/s26082469) |
| [`seflek2026yolo`](#seflek2026yolo) | So sánh kiến trúc YOLO trên ảnh micro-Doppler | 2026 | [DOI](https://doi.org/10.3390/s26092650) |
| [`okusa2026sim2real`](#okusa2026sim2real) | Sim-to-real radar CW cho té ngã vấp | 2026 | [DOI](https://doi.org/10.3390/s26103211) |

### Tài liệu tiếng Việt

| Khóa | Chủ đề chính | Năm | Liên kết |
|---|---|---|---|
| [`nhut2025skeleton`](#nhut2025skeleton) | Học sâu phát hiện té ngã dữ liệu khung xương | 2025 | [VJOL TDM](https://vjol.info.vn/index.php/tdm) |
| [`binh2025microdoppler`](#binh2025microdoppler) | Nâng cao phân loại ảnh phổ m-D dưới nhiễu | 2025 | [DOI](https://doi.org/10.70879/e8LoeQEPS) |

---

## 1. Nền tảng Micro-Doppler & Radar Fall Detection

### `chen2006microdoppler`
- **Trích dẫn:** V. C. Chen, F. Li, S.-S. Ho, and H. Wechsler, "Micro-Doppler effect in radar: phenomenon, model, and simulation study," *IEEE Transactions on Aerospace and Electronic Systems*, vol. 42, no. 1, pp. 2–21, Jan. 2006.
- **Liên kết:** IEEE Log No. `T-AES/42/1/870577`
- **Áp dụng trong dự án:** Cơ sở vật lý hiệu ứng micro-Doppler $f_d = 2v / \lambda$ và phân tích thời gian–tần số (STFT).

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

### `wu2015radar`
- **Trích dẫn:** Q. Wu, Y. D. Zhang, W. Tao, and M. G. Amin, "Radar-based fall detection based on Doppler time–frequency signatures for assisted living," *IET Radar, Sonar & Navigation*, vol. 9, no. 2, pp. 164–172, 2015, doi: 10.1049/iet-rsn.2014.0250.
- **Liên kết:** https://doi.org/10.1049/iet-rsn.2014.0250
- **Áp dụng trong dự án:** Tham chiếu trong `ai/src/window_selection.py` cho hướng tiếp cận đặc trưng thời gian–tần số Doppler của nhóm Villanova.

```bibtex
@article{wu2015radar,
  author  = {Wu, Qisong and Zhang, Yimin D. and Tao, Wenbing and Amin, Moeness G.},
  title   = {Radar-based fall detection based on Doppler time--frequency signatures for assisted living},
  journal = {IET Radar, Sonar \& Navigation},
  year    = {2015},
  volume  = {9},
  number  = {2},
  pages   = {164--172},
  doi     = {10.1049/iet-rsn.2014.0250}
}
```

### `amin2016radarsig`
- **Trích dẫn:** M. G. Amin, Y. D. Zhang, F. Ahmad, and K. C. Ho, "Radar Signal Processing for Elderly Fall Detection: The future for in-home monitoring," *IEEE Signal Processing Magazine*, vol. 33, no. 2, pp. 71–80, Mar. 2016.
- **Áp dụng trong dự án:** Tham chiếu trong `ai/src/window_selection.py` về nền tảng xử lý tín hiệu radar phát hiện ngã và phân biệt với các động tác dễ nhầm (ngồi, quỳ).

```bibtex
@article{amin2016radarsig,
  author  = {Amin, Moeness G. and Zhang, Yimin D. and Ahmad, Fauzia and Ho, K. C.},
  title   = {Radar Signal Processing for Elderly Fall Detection},
  journal = {IEEE Signal Processing Magazine},
  year    = {2016},
  volume  = {33},
  number  = {2},
  pages   = {71--80},
  month   = mar
}
```

### `jokanovic2016deep`
- **Trích dẫn:** B. Jokanovic, M. Amin, and F. Ahmad, "Radar Fall Motion Detection Using Deep Learning."
- **Áp dụng trong dự án:** Tham khảo cách tiếp cận học sâu tự động trích xuất đặc trưng trên ảnh spectrogram thay cho PCA hoặc đặc trưng thủ công.

```bibtex
@misc{jokanovic2016deep,
  author      = {Jokanovic, Branka and Amin, Moeness and Ahmad, Fauzia},
  title       = {Radar Fall Motion Detection Using Deep Learning},
  institution = {Villanova University}
}
```

---

## 2. Tổng quan & So sánh phương pháp

### `erol_spie_comparison`
- **Trích dẫn:** B. Erol, M. Amin, F. Ahmad, and B. Boashash, "Radar Fall Detectors: A Comparison."
- **Áp dụng trong dự án:** Đối chiếu 4 nhóm đặc trưng phát hiện ngã bằng radar (spectrogram, wavelet, MFCC, Power Burst Curve).

```bibtex
@misc{erol_spie_comparison,
  author       = {Erol, Baris and Amin, Moeness and Ahmad, Fauzia and Boashash, Boualem},
  title        = {Radar Fall Detectors: A Comparison},
  howpublished = {SPIE}
}
```

### `hu2023survey`
- **Trích dẫn:** S. Hu, S. Cao, N. Toosizadeh, J. Barton, M. G. Hector, and M. J. Fain, "A Survey on Radar-Based Fall Detection," *arXiv preprint arXiv:2312.04037*, Dec. 2023.
- **Liên kết:** https://arxiv.org/abs/2312.04037
- **Áp dụng trong dự án:** Tổng quan 74 nghiên cứu phát hiện té ngã bằng radar từ năm 2000 (Micro-Doppler, Range-Doppler, ML/DL).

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

### `amin2020contiguous`
- **Trích dẫn:** M. G. Amin and R. G. Guendel, "Radar classifications of consecutive and contiguous human gross-motor activities," *IET Radar, Sonar & Navigation*, vol. 14, pp. 1417–1429, 2020, doi: 10.1049/iet-rsn.2019.0585.
- **Liên kết:** https://doi.org/10.1049/iet-rsn.2019.0585
- **Áp dụng trong dự án:** Tham khảo phương pháp phát hiện điểm bắt đầu/kết thúc động tác trong chuỗi hoạt động liên tiếp không khoảng nghỉ rõ ràng.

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

### `she2021radarspecaugment`
- **Trích dẫn:** D. She, X. Lou, and W. Ye, "RadarSpecAugment: A Simple Data Augmentation Method for Radar-Based Human Activity Recognition," *IEEE Sensors Letters*, vol. 5, no. 4, Art. no. 7001004, Apr. 2021, doi: 10.1109/LSENS.2021.3061561.
- **Liên kết:** https://doi.org/10.1109/LSENS.2021.3061561
- **Áp dụng trong dự án:** Cài đặt trực tiếp trong `ai/notebooks/scripts/radar_augmentation.py` (3 phép biến đổi trên lưới `64×64`: *time shift*, *frequency disturbance*, *frequency shift*), là cấu hình chính `radar_specaug` trong `ai/notebooks/model_eval.ipynb`.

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

### `howard2017mobilenets`
- **Trích dẫn:** A. G. Howard, M. Zhu, B. Chen, D. Kalenichenko, W. Wang, T. Weyand, M. Andreetto, and H. Adam, "MobileNets: Efficient Convolutional Neural Networks for Mobile Vision Applications," *arXiv preprint arXiv:1704.04861*, Apr. 2017.
- **Liên kết:** https://arxiv.org/abs/1704.04861
- **Áp dụng trong dự án:** Giới thiệu phép tích chập tách biệt theo chiều sâu (*depthwise separable convolution*), tiền thân của MobileNetV2.

```bibtex
@article{howard2017mobilenets,
  author  = {Howard, Andrew G. and Zhu, Menglong and Chen, Bo and Kalenichenko, Dmitry and Wang, Weijun and Weyand, Tobias and Andreetto, Marco and Adam, Hartwig},
  title   = {MobileNets: Efficient Convolutional Neural Networks for Mobile Vision Applications},
  journal = {arXiv preprint arXiv:1704.04861},
  year    = {2017},
  url     = {https://arxiv.org/abs/1704.04861}
}
```

### `sandler2018mobilenetv2`
- **Trích dẫn:** M. Sandler, A. Howard, M. Zhu, A. Zhmoginov, and L.-C. Chen, "MobileNetV2: Inverted Residuals and Linear Bottlenecks," *arXiv preprint arXiv:1801.04381*, 2018.
- **Liên kết:** https://arxiv.org/abs/1801.04381
- **Áp dụng trong dự án:** Kiến trúc xương sống chính dùng cho phân loại `fall` / `non-fall` (`ai/notebooks/scripts/train_model.py`, `raspberry_pi/src/model/`).

```bibtex
@article{sandler2018mobilenetv2,
  author  = {Sandler, Mark and Howard, Andrew and Zhu, Menglong and Zhmoginov, Andrey and Chen, Liang-Chieh},
  title   = {MobileNetV2: Inverted Residuals and Linear Bottlenecks},
  journal = {arXiv preprint arXiv:1801.04381},
  year    = {2018},
  url     = {https://arxiv.org/abs/1801.04381}
}
```

### `selvaraju2016gradcam`
- **Trích dẫn:** R. R. Selvaraju, M. Cogswell, A. Das, R. Vedantam, D. Parikh, and D. Batra, "Grad-CAM: Visual Explanations from Deep Networks via Gradient-based Localization," *arXiv preprint arXiv:1610.02391*, 2016.
- **Liên kết:** https://arxiv.org/abs/1610.02391
- **Áp dụng trong dự án:** Cơ sở cho trực quan hóa vùng spectrogram mà MobileNetV2 dựa vào khi phân loại té ngã.

```bibtex
@article{selvaraju2016gradcam,
  author  = {Selvaraju, Ramprasaath R. and Cogswell, Michael and Das, Abhishek and Vedantam, Ramakrishna and Parikh, Devi and Batra, Dhruv},
  title   = {Grad-CAM: Visual Explanations from Deep Networks via Gradient-based Localization},
  journal = {arXiv preprint arXiv:1610.02391},
  year    = {2016},
  url     = {https://arxiv.org/abs/1610.02391}
}
```

### `chattopadhyay2018gradcampp`
- **Trích dẫn:** A. Chattopadhyay, A. Sarkar, P. Howlader, and V. N. Balasubramanian, "Grad-CAM++: Improved Visual Explanations for Deep Convolutional Networks," *arXiv preprint arXiv:1710.11063*, Nov. 2018.
- **Liên kết:** https://arxiv.org/abs/1710.11063
- **Áp dụng trong dự án:** Mở rộng từ Grad-CAM sử dụng trọng số đạo hàm bậc cao dương để cải thiện độ chính xác khi trực quan hóa vùng spectrogram mà CNN chú ý; đã được cài đặt trực tiếp trong `ai/notebooks/model_eval.ipynb`.

```bibtex
@article{chattopadhyay2018gradcampp,
  author  = {Chattopadhyay, Aditya and Sarkar, Anirban and Howlader, Prantik and Balasubramanian, Vineeth N.},
  title   = {Grad-CAM++: Improved Visual Explanations for Deep Convolutional Networks},
  journal = {arXiv preprint arXiv:1710.11063},
  year    = {2018},
  url     = {https://arxiv.org/abs/1710.11063}
}
```

### `geirhos2020shortcut`
- **Trích dẫn:** R. Geirhos, J.-H. Jacobsen, C. Michaelis, R. Zemel, W. Brendel, M. Bethge, and F. A. Wichmann, "Shortcut learning in deep neural networks," *Nature Machine Intelligence*, 2020, doi: 10.1038/s42256-020-00257-z.
- **Liên kết:** https://doi.org/10.1038/s42256-020-00257-z | https://arxiv.org/abs/2004.07780
- **Áp dụng trong dự án:** Giải thích hiện tượng *shortcut learning* ("im → chuyển động ngắn → im") phát hiện khi chạy thử nghiệm thực tế trên Raspberry Pi, dẫn đến pipeline xuất hard-negative (`export_windows.py`, `build_live_dataset.py`).

```bibtex
@article{geirhos2020shortcut,
  author  = {Geirhos, Robert and Jacobsen, J{\"o}rn-Henrik and Michaelis, Claudio and Zemel, Richard and Brendel, Wieland and Bethge, Matthias and Wichmann, Felix A.},
  title   = {Shortcut learning in deep neural networks},
  journal = {Nature Machine Intelligence},
  year    = {2020},
  doi     = {10.1038/s42256-020-00257-z}
}
```

### `long2024tinyml`
- **Trích dẫn:** Phạm Nguyễn Quyết Long, Hoàng Đức Thắng, Bùi Thị Thanh Thương, Trần Văn Cường, và Mai Đức Thọ, "Thực thi hệ thống nhận dạng khuôn mặt sử dụng học sâu trên nền tảng TinyML," *Kỷ yếu Hội nghị Quốc gia lần thứ 27 về Điện tử, Truyền thông và Công nghệ Thông tin (REV-ECIT 2024)*, trang 477–482, 2024, ISBN: 978-604-80-3457-3.
- **Áp dụng trong dự án:** Tham khảo thực nghiệm triển khai MobileNetV2 trên phần cứng Raspberry Pi hạn chế tài nguyên.

```bibtex
@inproceedings{long2024tinyml,
  author    = {Phạm Nguyễn Quyết Long and Hoàng Đức Thắng and Bùi Thị Thanh Thương and Trần Văn Cường and Mai Đức Thọ},
  title     = {Thực thi hệ thống nhận dạng khuôn mặt sử dụng học sâu trên nền tảng TinyML},
  booktitle = {Hội nghị Quốc gia lần thứ 27 về Điện tử, Truyền thông và Công nghệ Thông tin (REV-ECIT 2024)},
  year      = {2024},
  pages     = {477--482},
  isbn      = {978-604-80-3457-3}
}
```

### `ayaz2025radar`
- **Trích dẫn:** F. Ayaz, B. Alhumaily, S. Hussain, M. A. Imran, K. Arshad, K. Assaleh, and A. Zoha, "Radar Signal Processing and Its Impact on Deep Learning-Driven Human Activity Recognition," *Sensors*, vol. 25, no. 3, Art. no. 724, Jan. 2025, doi: 10.3390/s25030724.
- **Liên kết:** https://doi.org/10.3390/s25030724
- **Áp dụng trong dự án:** Cơ sở so sánh lựa chọn **STFT + MobileNetV2** (cân bằng giữa độ chính xác và chi phí tính toán thời gian thực so với SPWVD, VGG, ResNet).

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

---

## 6. Hậu xử lý & Đánh giá mức sự kiện

### `yang2026lfnet`
- **Trích dẫn:** Z. Yang, L. Li, Z. Ren, Q. Meng, Y. Xue, C. Bu, L. Tao, K. Xiong, and D. Liu, "Lightweight Multi-channel Fall Detection on Smartphone Accelerometers with Probabilistic Calibration and Event-Level Evaluation," *Neural Processing Letters*, vol. 58, Art. no. 44, May 2026, doi: 10.1007/s11063-026-11851-4.
- **Liên kết:** https://doi.org/10.1007/s11063-026-11851-4
- **Áp dụng trong dự án:** Tham chiếu phương pháp tách đánh giá 2 tầng (mức cửa sổ và mức sự kiện) trong `ai/notebooks/postprocessing_eval.ipynb`.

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

### `oh2026fmcw`
- **Trích dẫn:** J.-H. Oh, Y.-J. Park, S.-I. Kim, J.-H. Kim, J.-Y. Lee, Y. Shankar, and E.-J. Kim, "Real-Time Fall Detection in Indoor Environments Using FMCW Radar and Lightweight Ensemble CNN on Edge Devices," *Sensors*, vol. 26, no. 19, Art. no. 6189, Sep. 2026, doi: 10.3390/s26196189.
- **Liên kết:** https://doi.org/10.3390/s26196189
- **Áp dụng trong dự án:** Tham chiếu thiết kế đánh giá mức sự kiện / phiên chạy và giảm báo nhầm trên thiết bị biên trong `ai/notebooks/postprocessing_eval.ipynb` và thực nghiệm trên Raspberry Pi.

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

### `taylor2021radar`
- **Trích dẫn:** W. Taylor, K. Dashtipour, S. A. Shah, A. Hussain, Q. H. Abbasi, and M. A. Imran, "Radar Sensing for Activity Classification in Elderly People Exploiting Micro-Doppler Signatures Using Machine Learning," *Sensors*, vol. 21, no. 11, Art. no. 3881, Jun. 2021, doi: 10.3390/s21113881.
- **Liên kết:** https://doi.org/10.3390/s21113881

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

### `saho2022restroom`
- **Trích dẫn:** K. Saho, S. Hayashi, M. Tsuyama, L. Meng, and M. Masugi, "Machine Learning-Based Classification of Human Behaviors and Falls in Restroom via Dual Doppler Radar Measurements," *Sensors*, vol. 22, no. 5, Art. no. 1721, Feb. 2022, doi: 10.3390/s22051721.
- **Liên kết:** https://doi.org/10.3390/s22051721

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

### `gianoglio2023onedge`
- **Trích dẫn:** C. Gianoglio, A. Mohanna, A. Rizik, L. Moroney, and M. Valle, "On Edge Human Action Recognition Using Radar-Based Sensing and Deep Learning," *IEEE Transactions on Industrial Informatics*, 2023, doi: 10.1109/TII.2023.3316164.
- **Liên kết:** https://doi.org/10.1109/TII.2023.3316164
- **Áp dụng trong dự án:** Đối chiếu triển khai trọn quy trình trên Raspberry Pi 4 (4 GB), so sánh fine-tune MobileNetV2, giao thức 5-fold CV và trực quan hóa Grad-CAM++ để phân tích lỗi trong `ai/notebooks/model_eval.ipynb`.

```bibtex
@article{gianoglio2023onedge,
  author  = {Gianoglio, Christian and Mohanna, Ammar and Rizik, Ali and Moroney, Laurence and Valle, Maurizio},
  title   = {On Edge Human Action Recognition Using Radar-Based Sensing and Deep Learning},
  journal = {IEEE Transactions on Industrial Informatics},
  year    = {2023},
  doi     = {10.1109/TII.2023.3316164}
}
```

### `tan2024har`
- **Trích dẫn:** T.-H. Tan, J.-H. Tian, A. K. Sharma, S.-H. Liu, and Y.-F. Huang, "Human Activity Recognition Based on Deep Learning and Micro-Doppler Radar Data," *Sensors*, vol. 24, no. 8, Art. no. 2530, Apr. 2024, doi: 10.3390/s24082530.
- **Liên kết:** https://doi.org/10.3390/s24082530

```bibtex
@article{tan2024har,
  author  = {Tan, Tan-Hsu and Tian, Jia-Hong and Sharma, Alok Kumar and Liu, Shing-Hong and Huang, Yung-Fa},
  title   = {Human Activity Recognition Based on Deep Learning and Micro-Doppler Radar Data},
  journal = {Sensors},
  year    = {2024},
  volume  = {24},
  number  = {8},
  pages   = {2530},
  month   = apr,
  doi     = {10.3390/s24082530}
}
```

### `cho2025bnn`
- **Trích dẫn:** H. Cho, S. Kang, Y. Sim, S. Lee, and Y. Jung, "Fall Detection Based on Continuous Wave Radar Sensor Using Binarized Neural Networks," *Applied Sciences*, vol. 15, no. 2, Art. no. 546, Jan. 2025, doi: 10.3390/app15020546.
- **Liên kết:** https://doi.org/10.3390/app15020546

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

### `cho2026fpga`
- **Trích dẫn:** H. Cho, S. Kang, and Y. Jung, "FPGA Implementation of a Radar-Based Fall Detection System Using Binarized Convolutional Neural Networks," *Sensors*, vol. 26, no. 8, Art. no. 2469, Apr. 2026, doi: 10.3390/s26082469.
- **Liên kết:** https://doi.org/10.3390/s26082469

```bibtex
@article{cho2026fpga,
  author  = {Cho, Hyeongwon and Kang, Soongyu and Jung, Yunho},
  title   = {FPGA Implementation of a Radar-Based Fall Detection System Using Binarized Convolutional Neural Networks},
  journal = {Sensors},
  year    = {2026},
  volume  = {26},
  number  = {8},
  pages   = {2469},
  month   = apr,
  doi     = {10.3390/s26082469}
}
```

### `seflek2026yolo`
- **Trích dẫn:** I. Seflek and M. Barstuğan, "Radar-Based Fall Detection Using Micro-Doppler Signatures: A Comparative Analysis of YOLO Architectures," *Sensors*, vol. 26, no. 9, Art. no. 2650, 2026, doi: 10.3390/s26092650.
- **Liên kết:** https://doi.org/10.3390/s26092650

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

### `okusa2026sim2real`
- **Trích dẫn:** K. Okusa, "Simulation-to-Real Trip-Fall Detection with Continuous-Wave Doppler Radar via Physics-Informed Kinematic Modeling and Domain Randomization," *Sensors*, vol. 26, no. 10, Art. no. 3211, May 2026, doi: 10.3390/s26103211.
- **Liên kết:** https://doi.org/10.3390/s26103211

```bibtex
@article{okusa2026sim2real,
  author  = {Okusa, Kosuke},
  title   = {Simulation-to-Real Trip-Fall Detection with Continuous-Wave Doppler Radar via Physics-Informed Kinematic Modeling and Domain Randomization},
  journal = {Sensors},
  year    = {2026},
  volume  = {26},
  number  = {10},
  pages   = {3211},
  month   = may,
  doi     = {10.3390/s26103211}
}
```

---

## 8. Tài liệu tiếng Việt tham khảo

### `nhut2025skeleton`
- **Trích dẫn:** Đỗ Trí Nhựt và Lê Thị Thủy, "Ứng dụng học sâu trong phát hiện té ngã dựa trên dữ liệu khung xương," *Tạp chí Khoa học Đại học Thủ Dầu Một*, số 4(77)-2025, trang 34–43, 2025.
- **Liên kết:** https://vjol.info.vn/index.php/tdm (ISSN in: 1859-4433, online: 2615-9635)
- **Áp dụng trong dự án:** Tham khảo số liệu bối cảnh té ngã người cao tuổi tại Việt Nam và đối chiếu hướng tiếp cận camera/khung xương.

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

### `binh2025microdoppler`
- **Trích dẫn:** Nguyễn Ngọc Bình và Nguyễn Thạc Dũng, "Nâng cao độ chính xác phân loại các hoạt động của con người dựa trên ảnh phổ có dấu hiệu micro-Doppler với sự tác động của nhiễu," *Tạp chí Khoa học* (số 4-2025), trang 8–15, 2025, doi: 10.70879/e8LoeQEPS.
- **Liên kết:** https://doi.org/10.70879/e8LoeQEPS

```bibtex
@article{binh2025microdoppler,
  author = {Nguyễn, Ngọc Bình and Nguyễn, Thạc Dũng},
  title  = {Nâng cao độ chính xác phân loại các hoạt động của con người dựa trên ảnh phổ có dấu hiệu micro-Doppler với sự tác động của nhiễu},
  year   = {2025},
  number = {4},
  pages  = {8--15},
  doi    = {10.70879/e8LoeQEPS}
}
```
