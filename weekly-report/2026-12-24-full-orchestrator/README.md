# Orchestrator đầy đủ metrics — 24/12/2026

[Hướng dẫn chạy đầy đủ và cấu hình Qwen](RUNBOOK.md).

Đã nối bốn chỉ tiêu IL, bandwidth, sai số quadrature và return loss vào vòng LangGraph/BO, cùng EL và imbalance sẵn có. CLI và Chainlit dùng chung runner. Đây là graph thiết kế MMI với Qwen cố vấn, retrieval, simulator và evaluation; không có Supervisor nhiều agent độc lập.

## Những thay đổi chính

- Meep chạy riêng input 1 và 2, thêm monitor phản xạ ở cửa sổ input, trừ trường DFT reference, xuất R11/R22. Dùng cửa sổ thời gian DFT giống nhau, 400 đơn vị sau nguồn, cho reference/device. Ma trận truyền phức được bật để đo pha.
- IL tính từ Tij; pha cross/bar có target +90° và wrap về [−180°,180°]; RL = −10log10(R). RL là flux phản xạ qua cửa sổ cùng cổng, không phải full 4-port S-matrix hoặc tổng mode phản xạ.
- Full spec mặc định: EL 1 dB, imbalance 1 dB, IL 4.6 dB, pha 5°, RL 20 dB, bandwidth 50 nm chứa 1550 nm; quét 21 mẫu trên 1500–1600 nm. Đây là ngưỡng thử, cần thay theo yêu cầu thiết bị.
- Full evaluator tìm cửa sổ đủ 50 nm chứa center và tối thiểu hóa tỷ số vi phạm lớn nhất trên mọi metric/input/path. Với RL dùng R/R_limit. Objective ≤1 là khả thi trên mẫu. BW được tính từ pass mask chung của mọi chỉ tiêu, dải liên tục chứa center; không lấy dải đạt xa center.
- BO dùng SingleTaskGP, Y=−objective, qLogNEI, Sobol khởi tạo. Không cộng IL/EL/imbalance bằng trọng số bằng nhau. Mặc định chạy hết budget, giữ best khả thi rồi so objective; không dừng ngay lần đầu đạt. Đây là minimax một objective; chưa triển khai giai đoạn tối thiểu EL riêng hoặc Pareto.
- Lượt thiếu/sai/không hữu hạn không đi vào GP. History lưu đầy đủ phổ metrics mỗi lượt, interval, checks, pass mask và best. Có convergence.png và best_spectra.png, nhúng trong report.md.
- Qwen dùng LC_* config riêng trong `.env`; AnythingLLM routing dùng workspace slug. Adviser JSON qua prompt không phụ thuộc tool-calling của gateway. Có scripts/check_llm.py để liệt kê workspace và thử chat.

## Kiểm chứng

**138 tests passed, 11 subtests passed.** Gồm từng metric độc lập làm thất bại spec, thiếu phản xạ không bị coi đạt, bandwidth chứa center, GP thật, HTTP chat OpenAI-compatible giả lập xuyên suốt adviser → graph → synthetic → summary, config workspace, giữ spectrum và tạo hình.

| Kiểm tra thật | Kết quả |
|---|---|
| Synthetic, seed 0, initial 4, budget 20, full spec | Chạy 20 lượt; thiết kế đạt đầu tiên ở trial 10 (đánh số từ 0), best ở trial 15, J≈0.698834 |
| Meep 1.36.0 local, resolution 20, 21 mẫu, initial 2, budget 3 | 3 lượt ok; lượt thứ ba phase bayes; cả sáu metric có dữ liệu; exhausted vì chưa đạt |
| Swagger AnythingLLM qua Tailscale | Đọc được schema: base /api/v1/openai; model phải workspace slug từ /models |
| Live Qwen | Chưa gọi: LC_LLM_API_KEY và LC_ANYTHINGLLM_WORKSPACE chờ người dùng điền; check_llm.py báo thiếu key rõ ràng |

Bằng chứng phiên cuối:

- [Synthetic report](runs/synthetic/20261224-003333_mmi-2x2_b005b877/report.md), [history](runs/synthetic/20261224-003333_mmi-2x2_b005b877/history.json).
- [Meep report](runs/meep-final/20261224-003733_mmi-2x2_8e1dc022/report.md), [history](runs/meep-final/20261224-003733_mmi-2x2_8e1dc022/history.json).

Meep có J lần lượt 3.46556, 3.93855, 4.32908. Job IDs: aaaa6773830e4788, bc2d3cec31244b8d, c72a2ccf16d0405b. Best ở lượt 0; trong khoảng chọn 1509.43–1563.52 nm, EL≈3.46556 dB, imbalance≈3.00034 dB, IL≈7.77180 dB, phase error≈15.0558°, RL≈15.5750 dB, bandwidth đạt spec=0. Không tuyên bố Meep đã hội tụ thiết kế hoặc BO cải thiện với budget 3.

## Giới hạn đo và vận hành

Một lượt thử trước đó bị loại vì reflection chuẩn hóa >1 ở mép phổ khi cửa sổ DFT reference/device kết thúc khác nhau. Một thử nghiệm decay 1e−8 chạy chậm đã được dừng; phiên cuối dùng cửa sổ DFT hữu hạn đồng nhất và có đủ metric hợp lệ. Các thư mục runs/meep và runs/meep-validated giữ bằng chứng điều tra, không dùng làm kết quả cuối. DFT 400 vẫn cần kiểm tra tăng thời gian, resolution/PML và monitor để chứng minh hội tụ. Không suy ra accuracy vật lý từ tests phần mềm.

Core index 2.85 vẫn là giả định hiệu dụng 2D; pha cần hiệu chuẩn quy ước mode/mặt phẳng. Return loss rất cao cần kiểm tra sàn nhiễu, không xem floor 1e−12 là bằng chứng phản xạ bằng 0. Synthetic phase/reflection là mô hình kiểm thử. Thử PC và live Qwen/retrieval thực chưa được thực hiện trong lần kiểm tra này.

Server kiểm thử riêng cổng 18002 đã dừng; không dừng server người dùng trên 8002. `.env` giữ key trống để người dùng tự thêm, và không thay thông tin cloud database/PC. Restart server local đang mở trước khi chạy để nạp engine mới. Snapshot chưa có resume sau khi process chết và submit chưa idempotent.

Tệp thay đổi chính: eda/extended_metrics.py, eda/spec.py, eda/simulators.py, design_graph.py, session.py, plots.py, cli.py, config.py, llm.py, scripts/chainlit_app.py, scripts/check_llm.py và engine.py ở lumerical-automation.

[Kiến trúc hiện tại — HTML](architecture.html) · [SVG](orchestrator-current.svg) · [PDF](orchestrator-current.pdf).

Bổ sung: [nhập CTKT tự nhiên, hỏi bổ sung và xác nhận](REQUIREMENTS-INTAKE.md).

Cập nhật intake: đã kiểm chứng Qwen live repair → chuẩn hóa/kiểm tra → hỏi thiếu → xác nhận giả lập trong harness → một lượt synthetic; **176 tests passed**. Chi tiết và lệnh chạy: [REQUIREMENTS-INTAKE.md](REQUIREMENTS-INTAKE.md).

[Đề xuất CTKT dựa trên RAG: cách dùng, nguồn và giới hạn kiểm chứng](RAG-PROPOSALS.md).
