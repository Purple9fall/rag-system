# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **exhausted** · simulator: `meep` · số lượt: 3
- Optimizer: `bayes` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 1.0 dB, imbalance ≤ 1.0 dB, băng thông ≥ 50.0 nm tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | ok | 21.631 | 0.700 | 0.700 | 4.1929 | 6.0782 | 3.4656 | initial | không |
| 1 | ok | 21.093 | 0.765 | 0.696 | 3.9386 | 2.2065 | 3.9386 | sobol | không |
| 2 | ok | 21.961 | 0.660 | 0.702 | 3.9945 | 5.175 | 4.3291 | bayes | không |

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
    "center_wavelength_um": 1.54839,
    "excess_loss_db": 2.7221,
    "imbalance_db": 1.8235,
    "bar_transmission": 0.32243,
    "cross_transmission": 0.21188,
    "total_transmission": 0.53431,
    "excess_loss_db_worst": 4.1929,
    "imbalance_db_worst": 6.0782,
    "num_wavelengths": 21,
    "input_1": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 2.7221,
      "imbalance_db": 1.8235,
      "bar_transmission": 0.32243,
      "cross_transmission": 0.21188,
      "total_transmission": 0.53431,
      "excess_loss_db_worst": 4.1929,
      "imbalance_db_worst": 6.0782,
      "num_wavelengths": 21
    },
    "input_2": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 2.7221,
      "imbalance_db": 1.8235,
      "bar_transmission": 0.32243,
      "cross_transmission": 0.21188,
      "total_transmission": 0.53431,
      "excess_loss_db_worst": 4.1929,
      "imbalance_db_worst": 6.0782,
      "num_wavelengths": 21
    },
    "path_insertion_loss_db": {
      "T31": 4.915645567294952,
      "T41": 6.739100357364399,
      "T32": 6.739100357364399,
      "T42": 4.915645567294952
    },
    "insertion_loss_db": 6.739100357364399,
    "insertion_loss_db_worst": 10.113072974501833,
    "return_loss_db": 16.924417069546504,
    "return_loss_db_worst": 11.471891841783577,
    "phase_error_deg": 14.67895489821746,
    "phase_error_deg_worst": 19.54763353456895
  }
}
```

## Các chỉ tiêu tại khoảng đánh giá được chọn

| Metric | Giá trị | Ngưỡng | Đạt |
|---|---|---|---|
| excess_loss_db | 3.4656 | 1.0 | False |
| imbalance_db | 3.0003 | 1.0 | False |
| insertion_loss_db | 7.7718 | 4.6 | False |
| phase_error_deg | 15.056 | 5.0 | False |
| return_loss_db | 15.575 | 20.0 | False |
| bandwidth_nm | 0 | 50.0 | False |
Khoảng chọn (µm): [1.50943, 1.56352]

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- 2D FDTD effective-index approximation only; does not capture full 3D vertical confinement, sidewall roughness, or fabrication tolerances. Do not claim design sign-off without resolution/PML convergence checks and 3D cross-verification.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.

## Biểu đồ

![Convergence](convergence.png)

![Best spectra](best_spectra.png)
