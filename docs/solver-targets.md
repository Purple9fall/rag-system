# Chuyển solver giữa Mac và PC

Từ thư mục `rag-system`, kích hoạt venv chung và chọn nơi chạy solver.

```bash
source ../.venv/bin/activate
python scripts/solver.py local
python scripts/solver.py pc
python scripts/solver.py off
python scripts/solver.py status
```

Mỗi lệnh chọn ghi vào `.solver-target`, được Git bỏ qua. Lựa chọn áp dụng cho CLI, LangGraph và Chainlit khi nạp cấu hình. Khởi động lại ứng dụng đang mở sau khi chuyển chế độ. Các job đã gửi tiếp tục chạy trên server ban đầu. Chế độ `off` chặn client tạo kết nối solver mới sau khi nạp lại cấu hình. Backend tổng hợp `synthetic` vẫn dùng được khi solver tắt.

Để chạy trên Mac, chọn `local`, sau đó mở API trong một terminal riêng.

```bash
python scripts/solver.py serve
```

Giữ terminal này mở. Nhấn Ctrl+C để dừng server local. Lệnh `serve` dùng cùng Python với client, chạy Meep native và lấy token local. Lệnh này không thay đổi profile đã chọn. Chuyển sang `pc` hoặc `off` không tự tắt server local. Khi cần ngừng server, dùng Ctrl+C trong terminal đang chạy `serve`.

Trong terminal chạy client, kiểm tra và gọi solver như trước.

```bash
python scripts/run_solver.py health
python scripts/run_solver.py meep-mode --modes 1
python -m chainlit run scripts/chainlit_app.py -w
```

Profile `pc` dùng `EDA_SERVER_URL` và `EDA_API_TOKEN` hiện có trong `.env`, giữ nguyên địa chỉ PC. Có thể cấu hình riêng hai profile.

```dotenv
EDA_LOCAL_SERVER_URL=http://127.0.0.1:8002
EDA_LOCAL_API_TOKEN=
# Hai biến PC dưới đây tùy chọn, mặc định lấy EDA_SERVER_URL/EDA_API_TOKEN cũ.
# EDA_PC_SERVER_URL=http://100.x.y.z:8002
# EDA_PC_API_TOKEN=your-pc-token
```

Token PC không được gửi sang server local. Nếu để token local trống, API local chạy không xác thực và chỉ lắng nghe loopback. `serve` dùng cấu hình backend từ biến môi trường và giá trị mặc định, bỏ qua `.env` dành cho PC trong `lumerical-automation`. Khi PC được sửa xong, bật server trên PC như trước rồi chọn `pc` trên Mac.

Có thể ghi đè profile cho một lần chạy. Biến `EDA_SOLVER_TARGET` có ưu tiên cao hơn `.solver-target`.

```bash
EDA_SOLVER_TARGET=local python scripts/run_solver.py health
EDA_SOLVER_TARGET=pc python scripts/run_solver.py health
```
