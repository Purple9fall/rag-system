# Orchestrator thiết kế MMI và agent tri thức

CLI thiết kế chính là **`python scripts/lc_design.py`**, mặc định dùng Supervisor. `supervisor.py` là module điều phối bên trong. `scripts/supervised_design.py`, `scripts/design.py` và console command `rag-supervised-design` là alias của cùng CLI.

## Luồng thiết kế hiện tại

```text
lc_design.py → cli.py → Supervisor
                         ├─ Requirements: chuẩn hóa CTKT
                         ├─ Research: RAG và tổng hợp bằng chứng
                         ├─ Design: ứng viên W/L, BO, MEEP SiN 3D
                         └─ Review: metrics và kiểm tra số
                      → history.json, events.jsonl, report.md
```

Supervisor chọn specialist và phân bổ lượt solver trong ngân sách. Một nhiệm vụ Design có thể gồm nhiều ứng viên hoặc bước BO. Profile mặc định là `lumerical-automation/configs/sin350_baseline.json`: Si substrate, BOX 6 µm, SiN 350 nm; miền W/L và cấu hình số cũng lấy từ profile. Các ngưỡng rõ trong CTKT được chuẩn hóa và giữ trích dẫn; giá trị không nêu lấy từ giả định profile đã được cho phép.

Đây là mô phỏng SiN 3D, chưa phải thiết kế đã hiệu chuẩn/chốt chế tạo. Cấu hình baseline và ngân sách chi tiết nằm trong [runbook Supervisor](../weekly-report/2026-12-28-supervisor/README.md).

## Chạy từ thư mục `rag-system`

Dùng `python` đã có trong PATH và môi trường đã cài dependencies:

```bash
# Không có yêu cầu: chỉ ghi plan, không gọi API/solver
python scripts/lc_design.py

# Kiểm tra kết nối và native tool-calling của Supervisor, không chạy MEEP
python scripts/lc_design.py --mode probe --no-retrieval

# Chỉ chuẩn hóa CTKT, không gọi Supervisor hoặc solver
python scripts/lc_design.py --mode intake --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --no-retrieval

# Chạy campaign, tối đa một job, có checkpoint cho người dùng
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --solver-budget 1 --llm-budget 30 --human-in-the-loop
```

Có `--request`, `--request-file` hoặc `--use-profile-targets` thì mặc định chạy campaign. Muốn xem plan cho một yêu cầu trước khi chạy, thêm rõ `--mode plan`. `probe` và `intake` chỉ là tác vụ kiểm tra của cùng CLI.

Solver phải được chọn và backend chạy sẵn: xem [chuyển solver Mac/PC](solver-targets.md). Một job 3D gồm reference và device cho cả hai input, nên có thể chạy lâu. Không có `--output` thì tự sinh thư mục mới dưới `data/processed/design_runs/` và in đường dẫn.

| Cờ | Ý nghĩa |
| --- | --- |
| `--request` / `--request-file` | CTKT ngôn ngữ tự nhiên hoặc file UTF-8 |
| `--use-profile-targets` | Chạy với bộ chỉ tiêu profile đã chấp nhận |
| `--profile` | File cấu hình baseline |
| `--solver-budget` | Tổng số job exploration và verification |
| `--llm-budget` | Tổng số lần thử gọi model, kể cả sửa JSON/thất bại |
| `--verification-reserve` | Số job dành riêng cho kiểm chứng |
| `--batch-size` | Trần số job giao trong một nhiệm vụ worker |
| `--no-retrieval` | Tắt RAG cho campaign |
| `--human-in-the-loop` | Dừng trước khi giao việc và trước từng lần gửi solver |
| `--output` | Đặt tên thư mục kết quả mới, tùy chọn |

`--max-iter` là alias của `--solver-budget`; `--human-approval` là alias của `--human-in-the-loop`. Không cần chọn controller hoặc backend trong CLI chính. Các cờ 2D/synthetic như `--backend meep`, `--backend synthetic`, `--llm`, `--metrics` trước đây không áp dụng cho CLI Supervisor; không âm thầm bỏ qua chúng.

Tại checkpoint: Enter/`c` để tiếp tục, `status` để xem trạng thái, `stop` để dừng trước tác vụ kế tiếp. Ctrl+C dừng orchestration nhưng không đảm bảo hủy job đã gửi; phải kiểm tra backend nếu chưa rõ job hoàn thành chưa.

## Model và RAG

Cấu hình model từng role ở `AGENT_SUPERVISOR_*`, `AGENT_REQUIREMENTS_*`, `AGENT_RESEARCH_*`, `AGENT_DESIGN_*`, `AGENT_REVIEW_*` trong `.env`. Supervisor điều phối qua tool; Design/Review có tool solver và kiểm chứng trong quyền được giao. `LC_LLM_*` vẫn là cấu hình nền cho client tri thức và role kế thừa khi chưa có override riêng; không dùng để chọn controller CLI.

Research truy xuất qua pipeline hiện có: PostgreSQL lọc metadata, Qdrant hybrid search, reranker, rồi model tổng hợp bằng chứng. Không dùng câu trả lời LLM thay cho dữ liệu mô phỏng đo được. Nếu tổng hợp Research timeout sau khi retrieval thành công, các nguồn đã lấy vẫn được giữ trong campaign.

## Agent tri thức và code cũ

Hỏi đáp độc lập bằng `python scripts/lc_chat.py --no-eda`. Có thể dùng `--postgres --thread nhom-mmi` để lưu trí nhớ qua PostgreSQL. Đây là công cụ hỏi đáp.

Graph 2D, simulator tổng hợp và CLI trước Supervisor còn trong mã để hồi quy/tham khảo. `legacy_cli.py` không được gọi bởi entrypoint thiết kế chính. Phần MMI trên Chainlit vẫn dùng graph cũ và chưa được chuyển sang Supervisor. Các báo cáo/runbook trước ngày 30/12 có thể chứa lệnh cũ; dùng hướng dẫn hiện tại ở trang này.
