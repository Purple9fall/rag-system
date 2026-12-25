## CTKT đang thu thập

| Yêu cầu | Giá trị chuẩn hóa | Nguồn | Trích dẫn |
|---|---|---|---|
| Loại thiết bị (hiện hỗ trợ MMI 2x2) | mmi_2x2  | user | MMI 2x2 |
| Tỷ lệ chia (hiện hỗ trợ 50:50) | 50:50  | user | chia đều |
| Bước sóng trung tâm | 1.55 um | user | 1550 nm |
| Độ rộng dải khảo sát | CHƯA CÓ um | thiếu |  |
| EL tối đa | 0.5 dB | user | EL tối đa 0.5 dB |
| Imbalance tối đa | CHƯA CÓ dB | thiếu |  |
| IL tối đa mỗi nhánh | CHƯA CÓ dB | thiếu |  |
| Sai số pha tối đa | CHƯA CÓ deg | thiếu |  |
| Return loss tối thiểu | CHƯA CÓ dB | thiếu |  |
| Bandwidth tối thiểu chứa center | CHƯA CÓ nm | thiếu |  |
| Độ rộng MMI | CHƯA CÓ um | thiếu |  |
| Độ rộng waveguide | CHƯA CÓ nm | thiếu |  |
| Chiết suất lõi hiệu dụng 2D | CHƯA CÓ  | thiếu |  |
| Chiết suất lớp bao | CHƯA CÓ  | thiếu |  |

Cấu hình kỹ thuật: paired imaging, {'num_wavelengths': 21, 'resolution': 20}, PML 1 µm, port length 3.5 µm. Chiết suất 2.85 nếu chấp nhận đề xuất là GIẢ ĐỊNH hiệu dụng 2D, chưa được hiệu chuẩn.

Cần bổ sung: Độ rộng dải khảo sát, Imbalance tối đa, IL tối đa mỗi nhánh, Sai số pha tối đa, Return loss tối thiểu, Bandwidth tối thiểu chứa center, Độ rộng MMI, Độ rộng waveguide, Chiết suất lõi hiệu dụng 2D, Chiết suất lớp bao
Có thể nhập “dùng đề xuất” để chấp nhận rõ các giá trị còn thiếu sau đây:
```json
{
  "wavelength_span_um": 0.1,
  "max_imbalance_db": 1.0,
  "max_insertion_loss_db": 4.6,
  "max_phase_error_deg": 5.0,
  "min_return_loss_db": 20.0,
  "min_bandwidth_nm": 50.0,
  "mmi_width_um": 4.0,
  "wg_width_nm": 500.0,
  "core_index": 2.85,
  "cladding_index": 1.444
}
```
- What is the wavelength span (endpoints or center and span)?
- What is the maximum imbalance?
- What is the maximum insertion loss?
- What is the maximum phase error?
- What is the minimum return loss?
- What is the minimum bandwidth?
- What is the MMI width?
- What is the waveguide width?
- What is the core refractive index?
- What is the cladding refractive index?