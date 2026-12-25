# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **exhausted** · simulator: `synthetic` · số lượt: 1
- Optimizer: `random` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 0.5 dB, imbalance ≤ 1.0 dB, băng thông ≥ 50.0 nm tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | ok | 21.631 | 0.700 | 0.700 | 1.9891 | 1.1994 | 2.7913 | random | không |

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
    "mmi_length_um": 21.6314,
    "input_offset_um": 0.7001,
    "output_offset_um": 0.7001,
    "wavelength_min_um": 1.5,
    "wavelength_max_um": 1.6
  },
  "metrics": {
    "center_wavelength_um": 1.55,
    "excess_loss_db": 1.3957,
    "imbalance_db": 0.8285,
    "bar_transmission": 0.39706,
    "cross_transmission": 0.3281,
    "total_transmission": 0.72516,
    "excess_loss_db_worst": 1.9891,
    "imbalance_db_worst": 1.1994,
    "num_wavelengths": 21,
    "input_1": {
      "center_wavelength_um": 1.55,
      "excess_loss_db": 1.3957,
      "imbalance_db": 0.8285,
      "bar_transmission": 0.39706,
      "cross_transmission": 0.3281,
      "total_transmission": 0.72516,
      "excess_loss_db_worst": 1.9891,
      "imbalance_db_worst": 1.1994,
      "num_wavelengths": 21
    },
    "input_2": {
      "center_wavelength_um": 1.55,
      "excess_loss_db": 1.3957,
      "imbalance_db": 0.8285,
      "bar_transmission": 0.39706,
      "cross_transmission": 0.3281,
      "total_transmission": 0.72516,
      "excess_loss_db_worst": 1.9891,
      "imbalance_db_worst": 1.1994,
      "num_wavelengths": 21
    },
    "path_insertion_loss_db": {
      "T31": 4.011430208847376,
      "T41": 4.839976921650145,
      "T32": 4.839976921650145,
      "T42": 4.011430208847376
    },
    "insertion_loss_db": 4.839976921650145,
    "insertion_loss_db_worst": 5.640339802886984,
    "return_loss_db": 30.0,
    "return_loss_db_worst": 30.0,
    "phase_error_deg": 0.0,
    "phase_error_deg_worst": 0.0
  }
}
```

## Các chỉ tiêu tại khoảng đánh giá được chọn

| Metric | Giá trị | Ngưỡng | Đạt |
|---|---|---|---|
| excess_loss_db | 1.3957 | 0.5 | False |
| imbalance_db | 0.82855 | 1.0 | True |
| insertion_loss_db | 4.84 | 4.6 | False |
| phase_error_deg | 0 | 5.0 | True |
| return_loss_db | 30 | 20.0 | True |
| bandwidth_nm | 0 | 50.0 | False |
Khoảng chọn (µm): [1.5, 1.55]

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- Kết quả TỔNG HỢP để thử vòng lặp, không phải mô phỏng vật lý.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.

## Biểu đồ

![BO convergence](convergence.png)

![Best spectra](best_spectra.png)
