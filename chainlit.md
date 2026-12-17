# RAG–EDA · MMI 2×2

Chọn chế độ ở góc trên của chat:

| Chế độ | Kết quả |
|---|---|
| Hỏi đáp RAG | Câu trả lời có nguồn, không chạy solver |
| MMI — chỉ đề xuất | Tìm tài liệu, đề xuất và validation; dừng ở `planned` |
| MMI — chạy đầy đủ | Đề xuất hợp lệ → Meep trên PC → đánh giá CTKT |
| MMI — mô phỏng thủ công | Tự điền tham số MMI 2×2, gọi PC trực tiếp, xem JSON và hình |

**Thủ công:** điền trực tiếp bảng **Thông số / Đơn vị / Giá trị** ở đầu chat,
rồi bấm **Chạy mô phỏng** dưới bảng. Không cần viết lệnh, JSON hoặc tin nhắn.
Không gọi Gemini/RAG.
Giá trị mẫu giống CLI, chỉ dùng thử mô hình 2D. Xem phản hồi PC và từng JSON trong các bước mở rộng,
ảnh PNG ngay trong chat. Chưa có ngưỡng CTKT nên không tự kết luận thiết kế đạt yêu cầu.

Mở cài đặt cạnh ô nhập để chọn **platform profile**, checkpoint cần **resume**, hoặc chủ động **gia hạn deadline**. Profile `unverified` dùng khảo sát 2D, chưa được xác minh cho chế tạo. Không tự dùng SOI cho SiN.

Mở từng bước agent để xem CTKT, nguồn, tham số, giả định và chỉ số. Tin nhắn sau `needs_input` bổ sung cho cùng run. Một chat gắn với một run; tạo chat mới cho yêu cầu khác.

**Stop** dừng điều phối/chờ và giữ checkpoint; PC có thể vẫn chạy. **Hủy job PC** gửi yêu cầu hủy và kiểm tra trạng thái thực. Mỗi run tối đa một job; resume job có ID bằng GET, không tự gửi lại POST chưa rõ kết quả.

Checkpoint và báo cáo nằm trong `data/processed/design_runs/`. Artifact nằm trong thư mục simulations đã cấu hình. Lịch sử chat không lưu vào PostgreSQL. Giao diện dành cho một người dùng local.
