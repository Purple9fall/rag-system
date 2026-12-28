# Dựng mặt cắt danh định Si / BOX6 / SiN350

Ngày 28/12/2026. Đã thêm workflow backend `meep_sin_cross_section`: dựng block MEEP thực, khởi tạo lưới và đọc vật liệu tại bước sóng khảo sát. Đây là phần geometry của baseline roadmap; chưa hoàn thành baseline truyền sóng MMI.

| Hạng mục | Kết quả |
| --- | --- |
| Stack đứng | Đế Si; BOX SiO₂ đủ 6 µm; lõi SiN 350 nm |
| Vật liệu | `meep.materials.Si`, `fused_quartz`, `Si3N4_NIR`; có nguồn/dải hợp lệ trong JSON |
| 1550 nm | n vật liệu xấp xỉ Si 3,477724; SiO₂ 1,444024; SiN 1,996280 |
| Lớp phủ trên | Bắt buộc chọn `air` hoặc `silica`, chưa xem là đã được mentor xác nhận |
| Bề rộng | Người gọi cung cấp; ví dụ kiểm tra 1 µm, không phải thông số tối ưu |
| Lưới ví dụ | 40 pixel/µm; đế số 2 µm, đệm trên/hai bên 2 µm; chưa kiểm tra hội tụ |
| Kết quả | PNG/SVG, JSON provenance và mẫu epsilon, NPZ lưới tọa độ/vật liệu, epsilon MEEP tại bước sóng |
| Kiểm chứng | 22 kiểm thử backend đạt; kiểm tra thực air/silica trên native MEEP 1.36.0 |

Hình minh họa: [air](../../../lumerical-automation/artifacts/mentor_sin350/air_w1/cross_section.png), [silica](../../../lumerical-automation/artifacts/mentor_sin350/silica_w1/cross_section.png). Artifact sinh tự động nằm ngoài Git, có thể tạo lại bằng script.

## Chạy lại

Không cần activate venv:

```bash
cd /Users/dqbach/Downloads/ai-projects/lumerical-automation
../.venv/bin/python scripts/build_sin_cross_section.py --width-um 1 --upper-cladding air --output artifacts/my_sin350_air
```

Đổi `air` thành `silica` để kiểm tra phủ SiO₂; chọn output mới cho mỗi lần chạy. Xem [hướng dẫn đầy đủ](../../../lumerical-automation/docs/SIN350_CROSS_SECTION.md) để hiểu tham số, tọa độ và các mảng đầu ra. Backend cũng công bố schema workflow này qua API hiện có.

## Phạm vi còn thiếu

Geometry giả định lõi strip chữ nhật etch hết, vách đứng; model vật liệu thư viện chưa hiệu chuẩn theo process. Cần chốt upper cladding, phân cực, access width/profile etch; tiếp đó giải/nhận diện mode và kiểm tra hội tụ, dựng MMI có W/L và các cổng, chuẩn hóa nguồn/monitor, rồi nối tối ưu W/L. Workflow mặt cắt không tạo n_eff, IL/EL hay kết luận đạt CTKT.

MMI FDTD 2D và vòng BO hiện có chưa chuyển sang stack mới; chạy lại lệnh thiết kế cũ không tự sử dụng geometry này. Cấu hình mentor trong `configs/design/mentor_sin350.json` vẫn giữ những trường chưa xác nhận, không tự đánh dấu đã hiệu chuẩn.
