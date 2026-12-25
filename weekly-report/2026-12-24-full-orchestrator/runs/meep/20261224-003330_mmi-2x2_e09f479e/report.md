# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **exhausted** · simulator: `meep` · số lượt: 3
- Optimizer: `bayes` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 1.0 dB, imbalance ≤ 1.0 dB, băng thông ≥ 50.0 nm tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | failed | 21.631 | 0.700 | 0.700 | – | – | – | initial | không |
| 1 | ok | 21.093 | 0.765 | 0.696 | 3.937 | 2.2583 | 3.937 | sobol | không |
| 2 | ok | 24.563 | 0.470 | 0.949 | 3.9725 | 3.5562 | 8.2487 | sobol | không |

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
    "mmi_length_um": 21.09293373451233,
    "input_offset_um": 0.7648760468423366,
    "output_offset_um": 0.696234894350171,
    "wavelength_min_um": 1.5,
    "wavelength_max_um": 1.6
  },
  "metrics": {
    "center_wavelength_um": 1.54839,
    "excess_loss_db": 2.6063,
    "imbalance_db": 0.3123,
    "bar_transmission": 0.28423,
    "cross_transmission": 0.26451,
    "total_transmission": 0.54874,
    "excess_loss_db_worst": 3.937,
    "imbalance_db_worst": 2.2583,
    "num_wavelengths": 21,
    "input_1": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 2.6063,
      "imbalance_db": 0.3123,
      "bar_transmission": 0.28423,
      "cross_transmission": 0.26451,
      "total_transmission": 0.54874,
      "excess_loss_db_worst": 3.937,
      "imbalance_db_worst": 2.2583,
      "num_wavelengths": 21
    },
    "input_2": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 2.6063,
      "imbalance_db": 0.3123,
      "bar_transmission": 0.28423,
      "cross_transmission": 0.26451,
      "total_transmission": 0.54874,
      "excess_loss_db_worst": 3.937,
      "imbalance_db_worst": 2.2583,
      "num_wavelengths": 21
    },
    "path_insertion_loss_db": {
      "T31": 5.463300849347733,
      "T41": 5.775579044880626,
      "T32": 5.775579044880626,
      "T42": 5.463300849347733
    },
    "insertion_loss_db": 5.775579044880626,
    "insertion_loss_db_worst": 7.471227074362395,
    "return_loss_db": 18.97572601040214,
    "return_loss_db_worst": 7.188945489834269,
    "phase_error_deg": 1.7944318209489656,
    "phase_error_deg_worst": 22.854234854638033
  }
}
```

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- 2D FDTD effective-index approximation only; does not capture full 3D vertical confinement, sidewall roughness, or fabrication tolerances. Do not claim design sign-off without resolution/PML convergence checks and 3D cross-verification.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.
