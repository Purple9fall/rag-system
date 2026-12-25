# Bayesian Optimization cho orchestrator MMI 2×2

Ngày kiểm tra: 23/12/2026. Hướng dẫn chạy lại nằm trong [RUNBOOK.md](RUNBOOK.md).

Đã tích hợp BO vào loop LangGraph và gom cách thực thi CLI/Chainlit vào `DesignSession` trong package `rag.orchestration`. Solver tiếp tục dùng profile `local` / `pc` / `off`. LLM là thành phần tùy chọn để tư vấn biên và tóm tắt; BO không cần LLM, Postgres hay Qdrant khi chạy `--no-retrieval`.

## Kiến trúc đã triển khai

```mermaid
flowchart TD
    CLI[rag-design CLI] --> Session[DesignSession - audit snapshots]
    UI[Chainlit] --> Session
    Session --> Retrieve[retrieve - tài liệu tùy chọn]
    Retrieve --> Plan[plan - công thức + biên hình học]
    Plan --> Propose[propose - initial / Sobol / GP qLogNEI]
    Propose --> Check[check - API schema + fabrication rules]
    Check -->|hợp lệ, duyệt nếu bật| Sim[simulate - synthetic hoặc Meep API]
    Check -->|vi phạm, còn ngân sách| Propose
    Sim --> Eval[evaluate - metrics + objective + best]
    Eval -->|chưa đạt, còn ngân sách| Propose
    Eval -->|đạt / hết lượt / lỗi solver| Report[write_report]
    Propose -->|lỗi optimizer| Report
    Check -->|hết lượt / lỗi constraints| Report
```

Đây là graph điều phối các node, chưa phải kiến trúc nhiều agent độc lập với một Supervisor. Các sơ đồ cũ trong `weekly-report` mô tả định hướng rộng hơn.

| Thành phần | Trách nhiệm |
|---|---|
| `src/rag/orchestration/eda/optimizer.py` | `OptimizerConfig`, Sobol, fit GP, qLogNEI, tránh lặp điểm |
| `src/rag/orchestration/eda/spec.py` | Scope phổ và hàm mục tiêu thống nhất với điều kiện đạt |
| `src/rag/orchestration/design_graph.py` | Điều phối, ràng buộc, lỗi, best/history, báo cáo |
| `src/rag/orchestration/session.py` | Runner chung và ghi snapshot sau từng node |
| `src/rag/orchestration/cli.py` | CLI đóng gói, entry point `rag-design` |
| `scripts/lc_design.py`, `scripts/design.py` | Giữ tương thích với lệnh cũ |
| `src/rag/ui/design_session.py` | Import tương thích cho code UI cũ |
| `scripts/chainlit_app.py` | Chọn optimizer, scope, số điểm khởi tạo và ngân sách |

## Cách BO hoạt động

Ba biến tối ưu là `mmi_length_um`, `input_offset_um`, `output_offset_um`. Các tham số còn lại cố định trong một phiên, gồm width, chiết suất hiệu dụng, waveguide, dải bước sóng, số mẫu, resolution và PML.

1. Điểm đầu lấy từ công thức self-imaging, cắt vào biên tìm kiếm.
2. Lấy các điểm tiếp theo bằng scrambled Sobol đến đủ `initial_points` quan sát hợp lệ, mặc định 4 tính cả điểm đầu.
3. Fit `SingleTaskGP` trên X chuẩn hóa về [0,1], Y = −J, double precision CPU, chuẩn hóa đầu ra bằng `Standardize`.
4. Tối đa hóa `qLogNoisyExpectedImprovement`, q=1, rồi kiểm tra hình học trước khi gọi solver.
5. Cập nhật lịch sử, best và dừng khi đạt, hết ngân sách hoặc có lỗi cần dừng.

GP chỉ dùng quan sát `ok`, objective hữu hạn và tọa độ không trùng. Lượt lỗi/rejected không được gán penalty giả. Điểm đã thử, kể cả lỗi, được bỏ qua với độ chính xác dedup 1e−6 µm. Khi acquisition trả điểm trùng/không hữu hạn, lấy điểm Sobol chưa thử và ghi lý do. Lỗi fit GP dừng với `optimizer_error`, không âm thầm đổi thuật toán. Seed và phiên bản thư viện được lưu trong `history.json`.

Biên công thức được giao với giới hạn hình học/API khả thi; `check` vẫn kiểm tra mọi ứng viên. Khi không có miền khả thi, loop dừng theo lỗi ràng buộc. Design rules hiện tại là placeholder, cần thay bằng PDK thật.

`--optimizer random` giữ baseline tìm kiếm cục bộ cũ để đối chiếu. Hàm mục tiêu mới áp dụng cho cả hai optimizer.

## Metric và hàm mục tiêu

CLI/UI mặc định `metric_scope=band`. Meep tính EL/imbalance cho hai kích thích độc lập rồi lấy giá trị xấu nhất trên các mẫu bước sóng trong dải yêu cầu. `center` dùng mẫu gần bước sóng trung tâm nhất. API Python `DesignSpec()` vẫn mặc định `center` để giữ tương thích code gọi trực tiếp.

Với ngưỡng EL/Imb dương và không ràng buộc bandwidth:

```text
J = max(EL / EL_limit, Imbalance / Imbalance_limit)
```

Công thức tổng quát cho mỗi chỉ tiêu giới hạn trên là `1 + (value − limit) / max(limit, 0.001)`. Với bandwidth tối thiểu, thêm thành phần `1 + (limit − value) / max(limit, 0.001)`. Lấy max các thành phần, tối thiểu hóa J. Như vậy xử lý được ngưỡng bằng 0 và J ≤ 1 tương ứng mọi điều kiện đạt. Kiểm tra `passed` vẫn so trực tiếp từng chỉ tiêu.

Bandwidth là khoảng liên tục dài nhất đạt cả hai ngưỡng trên các mẫu đã quét, không bảo đảm chứa bước sóng trung tâm. Không suy diễn tính đạt giữa các mẫu; cần quét đủ dày để xác minh.

## Dữ liệu mô phỏng có sẵn

Trước kiểm thử mới, 7 artifact MMI trong `data/processed/simulations` chỉ có 2 hình học, khác số mẫu phổ 7/15/21 và có nhiều lần lặp. Chưa tự nhập dữ liệu này làm warm start. Mỗi phiên BO học từ dữ liệu của chính phiên đó, tránh trộn synthetic với Meep hoặc trộn fidelity/dải phổ. Import dữ liệu lịch sử có kiểm tra tương thích và resume sau khi process chết chưa triển khai.

## Kết quả kiểm tra

- Regression suite: **125 tests passed, 11 subtests passed**. Gồm BO thật, tính lặp lại theo seed, bỏ mẫu lỗi/trùng, scope band, bandwidth, ngưỡng 0, dừng lỗi optimizer, approval và snapshot trước solver.
- Môi trường: Python 3.11.18, BoTorch 0.17.2, GPyTorch 1.15.2, PyTorch 2.16.0, Meep 1.36.0, Mac Apple Silicon.
- CLI đóng gói `rag-design --help` hoạt động. Test chạy bằng venv chung `../.venv`.

| Run | Thiết lập | Kết quả |
|---|---|---|
| Synthetic | seed 0, initial 4, budget 20, band, EL/Imb ≤ 1 dB | Đạt sau 13 lượt; J từ 1.9891 xuống 0.2213; worst EL 0.2213 dB, worst Imb 0.0946 dB |
| Meep thật local | initial 2, budget 3, resolution 10, 3 mẫu, band, ngưỡng 0.01 dB để ép đi hết loop | Cả 3 job succeeded; lượt thứ 3 do GP đề xuất; trạng thái `exhausted` |

Meep smoke có worst EL/Imb lần lượt: (4.2289, 8.3277), (3.6806, 7.2091), (3.7225, 1.1244) dB. Đây là kiểm thử tích hợp nhanh với lưới thưa, không phải kết luận tối ưu hình học hay đạt spec. Kết quả synthetic chỉ dùng kiểm thử thuật toán, không phải mô phỏng vật lý.

Bằng chứng:

- [Synthetic report](runs/synthetic/20261223-220223_mmi-2x2_e75823e7/report.md), [history](runs/synthetic/20261223-220223_mmi-2x2_e75823e7/history.json).
- [Meep smoke report](runs/meep-smoke/20261223-220219_mmi-2x2_9a6048a7/report.md), [history](runs/meep-smoke/20261223-220219_mmi-2x2_9a6048a7/history.json).
- Job Meep: `2d4986975162490b`, `f7631a29f7c841f4`, `888fdf29a94642f5`; artifact gốc ở `data/processed/simulations/20261223-2202*`.

## Lưu trạng thái và giới hạn vận hành

Mỗi node ghi `history.json` bằng file tạm rồi rename; lưu ứng viên trước khi mô phỏng. Lịch sử chứa cấu hình, seed, bounds, nguồn đề xuất, metrics, objective, job ID/artifact khi có. `report.md` ghi khi dừng chờ duyệt hoặc kết thúc. Ngân sách `max-iter` tính cả rejected và failed, không chỉ số job thành công.

Meep timeout/mất phản hồi dừng loop để tránh tự gửi job khác trong khi job cũ có thể đang chạy. Sau khi process bị tắt, snapshot là hồ sơ audit, chưa phải checkpoint cho resume; cần kiểm tra job trên server trước khi chạy phiên mới. Không tự hủy job khi đóng UI/terminal. Chưa có submit idempotency hoặc durable checkpoint cho graph.

`core_index=2.85` vẫn là giả định hiệu dụng cho mô hình **2D FDTD**, chưa có bước MPB tự tính/hiệu chuẩn chiết suất theo stack. Cần kiểm tra hội tụ resolution/PML, tăng mật độ phổ, hiệu chuẩn chiết suất và đối chiếu 3D trước khi dùng thiết kế thật. PC chưa kiểm thử lại vì máy đang hỏng; đường API local đã được kiểm tra end-to-end.

Tham khảo API thư viện: [BoTorch Getting Started](https://botorch.org/docs/getting_started), [qLogNEI API](https://botorch.readthedocs.io/en/latest/acquisition.html).

[Báo cáo lý thuyết HTML: Meep → metrics → BO](metric-theory.html) — công thức, dữ liệu solver và bài toán tối ưu mở rộng.
