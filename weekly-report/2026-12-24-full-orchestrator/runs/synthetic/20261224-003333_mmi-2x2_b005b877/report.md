# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **passed** · simulator: `synthetic` · số lượt: 20
- Optimizer: `bayes` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 1.0 dB, imbalance ≤ 1.0 dB, băng thông ≥ 50.0 nm tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | ok | 21.631 | 0.700 | 0.700 | 1.9891 | 1.1994 | 1.3957 | initial | không |
| 1 | ok | 21.093 | 0.765 | 0.696 | 1.5414 | 0.9239 | 1.0509 | sobol | không |
| 2 | ok | 24.563 | 0.470 | 0.949 | 6.8317 | 4.343 | 5.5993 | sobol | không |
| 3 | ok | 30.789 | 0.879 | 0.431 | 22.2338 | 13.9591 | 19.202 | sobol | không |
| 4 | ok | 18.451 | 0.382 | 0.879 | 1.286 | 0.8955 | 1.2453 | bayes | không |
| 5 | ok | 19.610 | 1.050 | 1.050 | 2.5577 | 1.8048 | 2.3272 | bayes | không |
| 6 | ok | 19.769 | 0.350 | 0.350 | 2.6328 | 1.8517 | 2.3761 | bayes | không |
| 7 | ok | 20.439 | 0.350 | 0.922 | 2.4222 | 1.6454 | 2.0505 | bayes | không |
| 8 | ok | 18.488 | 1.050 | 0.642 | 1.2348 | 0.8564 | 1.189 | bayes | không |
| 9 | ok | 11.406 | 0.350 | 1.050 | 8.5388 | 5.543 | 7.915 | bayes | không |
| 10 | ok | 19.674 | 0.747 | 0.698 | 0.6049 | 0.3366 | 0.75396 | bayes | có |
| 11 | ok | 19.054 | 0.350 | 0.672 | 1.3508 | 0.9263 | 1.2091 | bayes | không |
| 12 | ok | 20.223 | 1.050 | 0.637 | 1.915 | 1.2821 | 1.5811 | bayes | không |
| 13 | ok | 18.959 | 0.691 | 0.693 | 0.3168 | 0.1544 | 0.70385 | bayes | có |
| 14 | ok | 15.758 | 0.630 | 0.350 | 2.3539 | 1.5574 | 2.0071 | bayes | không |
| 15 | ok | 17.977 | 0.706 | 0.716 | 0.2682 | 0.1241 | 0.69883 | bayes | có |
| 16 | ok | 10.985 | 1.050 | 0.350 | 9.267 | 5.9982 | 8.6315 | bayes | không |
| 17 | ok | 18.612 | 0.692 | 0.632 | 0.2692 | 0.1294 | 0.7074 | bayes | có |
| 18 | ok | 17.119 | 0.696 | 0.747 | 0.5601 | 0.3086 | 0.75237 | bayes | có |
| 19 | ok | 17.845 | 0.634 | 0.684 | 0.3356 | 0.1707 | 0.71375 | bayes | có |

## Thiết kế tốt nhất

```json
{
  "params": {
    "mmi_width_um": 4.0,
    "wg_width_nm": 500.0,
    "core_index": 2.85,
    "cladding_index": 1.444,
    "resolution": 20,
    "num_wavelengths": 21,
    "port_length_um": 3.5,
    "pml_um": 1.0,
    "mmi_length_um": 17.976914866258312,
    "input_offset_um": 0.7057776303176887,
    "output_offset_um": 0.7158345495241589,
    "wavelength_min_um": 1.5,
    "wavelength_max_um": 1.6
  },
  "metrics": {
    "center_wavelength_um": 1.55,
    "excess_loss_db": 0.1722,
    "imbalance_db": 0.0641,
    "bar_transmission": 0.48412,
    "cross_transmission": 0.47702,
    "total_transmission": 0.96114,
    "excess_loss_db_worst": 0.2682,
    "imbalance_db_worst": 0.1241,
    "num_wavelengths": 21,
    "input_1": {
      "center_wavelength_um": 1.55,
      "excess_loss_db": 0.1722,
      "imbalance_db": 0.0641,
      "bar_transmission": 0.48412,
      "cross_transmission": 0.47702,
      "total_transmission": 0.96114,
      "excess_loss_db_worst": 0.2682,
      "imbalance_db_worst": 0.1241,
      "num_wavelengths": 21
    },
    "input_2": {
      "center_wavelength_um": 1.55,
      "excess_loss_db": 0.1722,
      "imbalance_db": 0.0641,
      "bar_transmission": 0.48412,
      "cross_transmission": 0.47702,
      "total_transmission": 0.96114,
      "excess_loss_db_worst": 0.2682,
      "imbalance_db_worst": 0.1241,
      "num_wavelengths": 21
    },
    "path_insertion_loss_db": {
      "T31": 3.1505044622775773,
      "T41": 3.2146343169423446,
      "T32": 3.2146343169423446,
      "T42": 3.1505044622775773
    },
    "insertion_loss_db": 3.2146343169423446,
    "insertion_loss_db_worst": 3.3409864156376607,
    "return_loss_db": 29.987621139071475,
    "return_loss_db_worst": 29.987621139071475,
    "phase_error_deg": 0.30584459137049114,
    "phase_error_deg_worst": 0.30584459137049114
  }
}
```

## Các chỉ tiêu tại khoảng đánh giá được chọn

| Metric | Giá trị | Ngưỡng | Đạt |
|---|---|---|---|
| excess_loss_db | 0.17215 | 1.0 | True |
| imbalance_db | 0.06413 | 1.0 | True |
| insertion_loss_db | 3.2146 | 4.6 | True |
| phase_error_deg | 0.30584 | 5.0 | True |
| return_loss_db | 29.988 | 20.0 | True |
| bandwidth_nm | 100 | 50.0 | True |
Khoảng chọn (µm): [1.55, 1.6]

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- Kết quả TỔNG HỢP để thử vòng lặp, không phải mô phỏng vật lý.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.

## Biểu đồ

![Convergence](convergence.png)

![Best spectra](best_spectra.png)
