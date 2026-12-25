# Báo cáo vòng thiết kế MMI 2x2

- Trạng thái: **exhausted** · simulator: `meep` · số lượt: 3
- Optimizer: `bayes` · metric scope: `band`
- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.
- Yêu cầu: excess loss ≤ 0.01 dB, imbalance ≤ 0.01 dB tại 1.55 µm

## Lịch sử

| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |
|---|---|---|---|---|---|---|---|---|---|
| 0 | ok | 21.631 | 0.700 | 0.700 | 4.2289 | 8.3277 | 832.77 | initial | không |
| 1 | ok | 21.093 | 0.765 | 0.696 | 3.6806 | 7.2091 | 720.91 | sobol | không |
| 2 | ok | 20.763 | 0.805 | 0.694 | 3.7225 | 1.1244 | 372.25 | bayes | không |

## Thiết kế tốt nhất

```json
{
  "params": {
    "mmi_width_um": 4.0,
    "wg_width_nm": 500.0,
    "core_index": 2.85,
    "cladding_index": 1.444,
    "resolution": 10,
    "num_wavelengths": 3,
    "port_length_um": 3.5,
    "pml_um": 1.0,
    "mmi_length_um": 20.763220977597243,
    "input_offset_um": 0.8045340956985403,
    "output_offset_um": 0.6938671074520864,
    "wavelength_min_um": 1.5,
    "wavelength_max_um": 1.6
  },
  "metrics": {
    "center_wavelength_um": 1.54839,
    "excess_loss_db": 3.3285,
    "imbalance_db": 1.1244,
    "bar_transmission": 0.26225,
    "cross_transmission": 0.20243,
    "total_transmission": 0.46468,
    "excess_loss_db_worst": 3.7225,
    "imbalance_db_worst": 1.1244,
    "num_wavelengths": 3,
    "input_1": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 3.3285,
      "imbalance_db": 1.1244,
      "bar_transmission": 0.26225,
      "cross_transmission": 0.20243,
      "total_transmission": 0.46468,
      "excess_loss_db_worst": 3.7225,
      "imbalance_db_worst": 1.1244,
      "num_wavelengths": 3
    },
    "input_2": {
      "center_wavelength_um": 1.54839,
      "excess_loss_db": 3.3285,
      "imbalance_db": 1.1244,
      "bar_transmission": 0.26225,
      "cross_transmission": 0.20243,
      "total_transmission": 0.46468,
      "excess_loss_db_worst": 3.7225,
      "imbalance_db_worst": 1.1244,
      "num_wavelengths": 3
    }
  }
}
```

## Bằng chứng truy xuất

- (không có)

## Giới hạn và cảnh báo

- Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.
- 2D FDTD effective-index approximation only; does not capture full 3D vertical confinement, sidewall roughness, or fabrication tolerances. Do not claim design sign-off without resolution/PML convergence checks and 3D cross-verification.
- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.
