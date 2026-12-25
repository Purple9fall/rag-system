# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **passed** · simulator: `synthetic` · số lượt: 13
- Optimizer: `bayes` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 1.0 dB, imbalance ≤ 1.0 dB tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | ok | 21.631 | 0.700 | 0.700 | 1.9891 | 1.1994 | 1.9891 | initial | không |
| 1 | ok | 21.093 | 0.765 | 0.696 | 1.5414 | 0.9239 | 1.5414 | sobol | không |
| 2 | ok | 24.563 | 0.470 | 0.949 | 6.8317 | 4.343 | 6.8317 | sobol | không |
| 3 | ok | 30.789 | 0.879 | 0.431 | 22.2338 | 13.9591 | 22.234 | sobol | không |
| 4 | ok | 18.367 | 0.405 | 0.888 | 1.1916 | 0.8257 | 1.1916 | bayes | không |
| 5 | ok | 19.149 | 1.050 | 1.050 | 2.3754 | 1.6909 | 2.3754 | bayes | không |
| 6 | ok | 19.236 | 0.350 | 0.350 | 2.4056 | 1.7097 | 2.4056 | bayes | không |
| 7 | ok | 20.161 | 0.350 | 1.050 | 2.8456 | 1.9848 | 2.8456 | bayes | không |
| 8 | ok | 18.609 | 1.050 | 0.672 | 1.2365 | 0.8549 | 1.2365 | bayes | không |
| 9 | ok | 10.816 | 0.350 | 1.050 | 9.5715 | 6.1884 | 9.5715 | bayes | không |
| 10 | ok | 19.245 | 0.350 | 0.701 | 1.4089 | 0.9618 | 1.4089 | bayes | không |
| 11 | ok | 19.636 | 1.050 | 0.681 | 1.5721 | 1.0642 | 1.5721 | bayes | không |
| 12 | ok | 18.562 | 0.702 | 0.694 | 0.2213 | 0.0946 | 0.2213 | bayes | có |

## Thiết kế tốt nhất

```json
{
  "params": {
    "mmi_width_um": 4.0,
    "wg_width_nm": 500.0,
    "core_index": 2.85,
    "cladding_index": 1.444,
    "resolution": 20,
    "num_wavelengths": 7,
    "port_length_um": 3.5,
    "pml_um": 1.0,
    "mmi_length_um": 18.562330723091183,
    "input_offset_um": 0.7015455909358579,
    "output_offset_um": 0.6937097343755118,
    "wavelength_min_um": 1.5,
    "wavelength_max_um": 1.6
  },
  "metrics": {
    "center_wavelength_um": 1.55,
    "excess_loss_db": 0.154,
    "imbalance_db": 0.0525,
    "bar_transmission": 0.4855,
    "cross_transmission": 0.47966,
    "total_transmission": 0.96516,
    "excess_loss_db_worst": 0.2213,
    "imbalance_db_worst": 0.0946,
    "num_wavelengths": 7
  }
}
```

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- Kết quả TỔNG HỢP để thử vòng lặp, không phải mô phỏng vật lý.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.
