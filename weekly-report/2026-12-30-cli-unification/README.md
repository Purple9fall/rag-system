# Gom CLI thiết kế về một entrypoint

Ngày 30/12/2026. Trước đây `lc_design.py` mặc định vào controller trước Supervisor, trong khi `supervised_design.py` chạy Supervisor. Hai hướng dẫn khác nhau khiến cùng yêu cầu thiết kế có thể đi qua hai quy trình khác nhau.

Hiện chỉ cần dùng **`python scripts/lc_design.py`**, mặc định vào Supervisor và các specialist. `supervisor.py` tiếp tục là engine điều phối nội bộ.

```text
scripts/lc_design.py → rag.orchestration.cli.main → SupervisorSession
                                                    ├─ Requirements
                                                    ├─ Research / RAG
                                                    ├─ Design / BO / MEEP
                                                    └─ Review
```

## Cách chạy

Từ thư mục `rag-system`, dùng `python` đã có trong PATH:

```bash
# Xem kế hoạch; không gọi model/RAG/solver
python scripts/lc_design.py

# Chỉ test Requirements
python scripts/lc_design.py --mode intake --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --no-retrieval

# Chạy Supervisor; tối đa một job, có checkpoint cho người dùng
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --solver-budget 1 --llm-budget 30 --human-in-the-loop
```

Có `--request`, `--request-file` hoặc `--use-profile-targets` thì mặc định chạy campaign. Không có nguồn yêu cầu thì chỉ ghi plan. `--mode plan`, `probe`, `intake`, `run` là các tác vụ trong cùng CLI. Kết quả tự tạo thư mục mới, không cần điền `--output`.

Không cần chọn `--controller` hoặc `--backend`. Profile mặc định tiếp tục là SiN350 3D; thay đổi entrypoint không thay stack, vật liệu, miền W/L, BO, model từng role hoặc cấu hình solver. Xem [runbook đầy đủ](../2026-12-28-supervisor/README.md) và [hướng dẫn CLI](../../docs/langchain-agent.md).

## Tương thích

- `scripts/supervised_design.py`, `scripts/design.py`, `rag-design` và `rag-supervised-design` gọi cùng `rag.orchestration.cli.main`.
- `supervisor_cli.py` chỉ re-export hàm CLI, không giữ parser hay logic chạy riêng.
- Lệnh cũ có `--controller supervisor --backend meep-sin3d` vẫn được nhận. `--max-iter` là alias cho `--solver-budget`; `--human-approval` là alias cho `--human-in-the-loop`.
- Các controller `agents`/`bo` và backend 2D/synthetic không còn được chọn qua CLI chính. Cờ không hỗ trợ bị báo lỗi; không tự chuyển solver hoặc bỏ qua cờ.
- Parser trước Supervisor chuyển vào `legacy_cli.py` để giữ hồi quy/tham khảo. Phần MMI trên Chainlit vẫn thuộc graph cũ, chưa nối Supervisor.

## Kiểm chứng

Tests mới kiểm tra default plan không khởi tạo model/campaign, cả ba nguồn yêu cầu mặc định gọi Supervisor, truyền ngân sách/checkpoint, alias trỏ cùng hàm và cả ba tên script có cùng help. Model, retrieval và solver trong kiểm thử được giả lập; không gửi API tính phí hay khởi chạy MEEP cho đợt gom CLI này.

Kết quả: **340 tests và 11 subtests đạt**, gồm 9 trường hợp kiểm tra CLI thống nhất. Lệnh kiểm tra: `python -m pytest -q`. Lần chạy trong sandbox bị PyTorch native abort khi import; chạy lại ngoài sandbox đạt toàn bộ. `git diff --check` không phát hiện lỗi khoảng trắng.
