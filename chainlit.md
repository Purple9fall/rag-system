# RAG–EDA · LangChain / LangGraph

| Chế độ | Kết quả |
|---|---|
| Hỏi đáp RAG | Câu trả lời dựa trên phễu truy xuất |
| Agent tri thức LangChain | Công cụ tìm kiếm, liệt kê tài liệu và đọc chunk |
| MMI — chỉ đề xuất | Dừng trước mô phỏng để xem ứng viên |
| MMI — chạy đầy đủ | Vòng thiết kế, kiểm tra, mô phỏng và đánh giá có giới hạn lượt |
| MMI — mô phỏng thủ công | Bảng tham số ở bên trái, số liệu và ảnh ở bên phải |

Với MMI tự động, chọn CTKT và backend trong cài đặt chat, bấm **Bắt đầu**. Mỗi node của LangGraph xuất bước riêng. Synthetic dùng dữ liệu tổng hợp. Meep dùng FDTD 2D trên PC và yêu cầu duyệt từng ứng viên. Bấm **Chạy ứng viên** hoặc **Dừng vòng lặp** khi graph chờ duyệt.

Với mô phỏng thủ công, nhập bảng và bấm chạy. Một bảng gửi một job. Các giá trị chiết suất mặc định là giả định 2D. Khi mất kết nối hãy kiểm tra job trên PC trước khi gửi lại.

Lịch sử và báo cáo mới được lưu trong `data/processed/design_runs/`. Checkpoint tương tác của graph tồn tại trong bộ nhớ phiên chat. Các báo cáo và dữ liệu mô phỏng đã lưu trước đây vẫn đọc được trên đĩa.
