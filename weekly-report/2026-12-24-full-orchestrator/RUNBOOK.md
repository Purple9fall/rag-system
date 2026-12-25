> Đề xuất mới: thiếu nguồn vẫn có nhóm **GIẢ ĐỊNH khởi đầu** để bạn duyệt riêng bằng `chấp nhận giả định`; nhóm có citation dùng `chấp nhận đề xuất`. Xem [chi tiết](RAG-PROPOSALS.md).

# Chạy orchestrator từ CTKT

CLI hiện **bắt buộc** nhận CTKT qua `--request` hoặc `--request-file`. Không có đường tự tạo spec từ các ngưỡng mặc định nữa. Các lệnh cũ dùng `--metrics full`, `--max-el`, `--width`… đã bỏ; nhập những yêu cầu đó trong CTKT. CLI chỉ giữ tùy chọn vận hành như backend, budget, optimizer, lưới/số mẫu và nơi lưu.

Luồng: **CTKT → Qwen trích xuất → Python đổi đơn vị/kiểm tra → hỏi thiếu → người dùng xác nhận → RAG/plan → BO → solver → metrics/report**.

## 1. Môi trường và Qwen

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
python -m pip install -e ".[lc,bo,ui,dev]"
python -m pip install -e "../lumerical-automation[meep]"
```

`.env`:

```dotenv
LC_LLM_PROVIDER=openai_compatible
LC_LLM_MODEL=Qwen3.5-4B
LC_LLM_API_BASE=https://desktop-pi1ab3m.tail476a5e.ts.net/api/v1/openai
LC_LLM_API_KEY=YOUR_ANYTHINGLLM_API_KEY
LC_ANYTHINGLLM_WORKSPACE=my-workspace
LC_STRUCTURED_METHOD=prompt
LC_LLM_TIMEOUT=180
```

Key do người dùng tự thêm. AnythingLLM gửi chat theo workspace slug; model nền được cấu hình trên host. Giữ thinking như cấu hình hiện có. Kết nối Tailscale và bật API server trước khi gọi Qwen.

```bash
python scripts/check_llm.py --workspace-info
python scripts/check_llm.py --chat
```

## 2. Thử CTKT và một lượt synthetic

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, bandwidth tối thiểu 50 nm." --backend synthetic --no-retrieval --max-iter 1
```

LLM trích những gì bạn nói; trường chưa có được ghi CHƯA CÓ. Nhập bổ sung bằng lời. Có thể gõ **dùng mẫu thử** để chủ động nhận những giá trị còn thiếu đã được liệt kê. Đây là đề xuất cho bạn duyệt, không phải yêu cầu do CLI tự đặt. Sau khi đọc bảng spec, nhập **xác nhận** để chạy hoặc **hủy** để thoát.

Muốn nhập đầy đủ ngay từ đầu:

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm; dải khảo sát rộng 100 nm; EL tối đa 0.5 dB; imbalance tối đa 1 dB; IL tối đa 4.6 dB; sai số pha tối đa 5 độ; return loss tối thiểu 20 dB; bandwidth tối thiểu 50 nm; MMI rộng 4 µm; waveguide rộng 500 nm; chiết suất lõi hiệu dụng 2.85 và lớp bao 1.444." --backend synthetic --no-retrieval --max-iter 1
```

Đây là CTKT ví dụ do câu lệnh cung cấp, không phải bộ mặc định cho mọi thiết bị. Đặc biệt n_eff=2.85 cần hiệu chuẩn khi thiết kế thật. Synthetic là mô hình thử phần mềm, không phải mô phỏng vật lý. `--no-retrieval` tắt RAG nhưng vẫn gọi Qwen để hiểu CTKT.

## 3. Meep thật + RAG + Qwen

Terminal A, giữ mở:

```bash
python scripts/solver.py local
python scripts/solver.py serve
```

Terminal B:

```bash
python scripts/run_solver.py health
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, bandwidth tối thiểu 50 nm." --backend meep --llm --initial-points 4 --max-iter 10 --num-wavelengths 21
```

Bổ sung và xác nhận CTKT trước. Bỏ `--no-retrieval` để dùng funnel RAG đã cấu hình. `--llm` bật cố vấn biên/tóm tắt sau intake; intake luôn dùng LLM. Thêm `--human-approval` nếu muốn duyệt từng ứng viên trước simulation — đây là lần duyệt riêng với xác nhận CTKT.

Một lượt chỉ có điểm khởi tạo. Muốn GP đề xuất cần đủ quan sát hợp lệ `initial-points` và ngân sách lớn hơn số đó. Mỗi lượt lỗi/rejected cũng tính vào budget. Mặc định chạy hết budget; `--stop-on-pass` dừng khi tìm được thiết kế đạt.

Nếu RAG lỗi, graph ghi cảnh báo và chạy theo công thức; xem evidence/warnings để xác nhận retrieval thực sự thành công. Pha và phản xạ cần engine Meep mới; restart server đang mở để nạp code.

## 4. CTKT từ file và Chainlit

```bash
python scripts/lc_design.py --request-file requirements.txt --backend meep --llm --max-iter 10
python -m chainlit run scripts/chainlit_app.py -w
```

File requirements.txt chứa CTKT tự nhiên UTF-8, vẫn hỏi bổ sung và xác nhận. Trong Chainlit, chọn MMI, nhập yêu cầu trong chat rồi review/confirm. Nút duyệt settings là đường nhập cấu trúc thay thế, cũng phải xác nhận các giá trị trước khi chạy.

## 5. Chuyển PC và đọc kết quả

```bash
python scripts/solver.py pc
python scripts/run_solver.py health
```

PC phải có server/Meep code mới và Tailscale. Cùng lệnh `--request` dùng được khi đổi profile; restart app sau khi đổi `.env`/profile. `off` chặn kết nối mới sau reload, không hủy job đang chạy.

`data/processed/design_runs/<run>/` lưu history, report, convergence và best_spectra. Trường requirements lưu yêu cầu gốc, nguồn dữ kiện, đề xuất đã được chấp nhận và spec đã xác nhận. Artifact solver ở simulations. Không tự warm start dữ liệu cũ; chưa resume sau khi process chết.

## 6. Kiểm tra và giới hạn

```bash
python -m pytest -q
python scripts/diagnose_llm.py --chat --read-timeout 60
```

JSON/schema sai được yêu cầu sửa định dạng đúng một lần; vẫn sai hoặc thiếu dữ kiện thì chưa được xác nhận. Network timeout không auto-retry. Thinking có thể làm tăng thời gian; streaming có thông báo tiến độ. Các ngưỡng do CTKT quyết định; metric không được yêu cầu phải được người dùng nói rõ là bỏ nếu muốn không ràng buộc.

Model hiện hỗ trợ MMI 2x2 chia 50:50, paired imaging và mô hình hiệu dụng 2D; chưa tự chọn topology/PDK mới. Kiểm tra finite/ranges/geometry không thay thế hội tụ resolution/PML/thời gian, hiệu chuẩn n_eff hoặc xác minh 3D.

Chi tiết: [intake và bằng chứng](REQUIREMENTS-INTAKE.md), [chẩn đoán API](LLM-DIAGNOSTICS.md).

Ảnh trường: run synthetic không giải Maxwell nên chỉ có biểu đồ hội tụ/phổ metrics tổng hợp. Run Meep mới tự sao chép PNG artifact thật của các lượt thành công vào `solver_figures/`, nhúng vào report, ưu tiên ảnh của thiết kế tốt nhất. Không chạy lại solver để tạo ảnh khi thiếu artifact; báo cáo sẽ ghi rõ ảnh chưa có.
