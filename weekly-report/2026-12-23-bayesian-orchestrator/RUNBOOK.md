# Chạy lại orchestrator Bayesian Optimization

Các lệnh dưới đây chạy từ `rag-system` trên Mac, dùng `python` đã có trong PATH của bạn. Mỗi lệnh là một dòng hoàn chỉnh.

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
python --version
```

## 1. Dependencies và script chạy

Dependencies đã cài sẵn. Chỉ khi cần cài lại từ `pyproject.toml`, dùng Python hiện tại:

```bash
python -m pip install -e ".[lc,bo,ui,dev]"
python scripts/lc_design.py --help
```

Mac chạy Meep local cần thêm package sibling. Môi trường hiện tại đã có Meep 1.36.0 native.

```bash
python -m pip install -e "../lumerical-automation[meep]"
```

## 2. Kiểm tra loop offline trước

```bash
python scripts/lc_design.py --backend synthetic --no-retrieval --optimizer bayes --initial-points 4 --max-iter 20 --metric-scope band --seed 0
```

Không cần solver server, database hoặc LLM. Đây là dữ liệu tổng hợp dùng kiểm thử. Run đã ghi trong báo cáo đạt sau 13 lượt với stack thư viện được ghi lại; không bảo đảm mọi seed/budget đều đạt.

Kết quả mặc định ở `data/processed/design_runs/<timestamp>_mmi-2x2_<id>/`:

- `history.json`: cấu hình, versions, seed, bounds, proposal phase, từng lượt, best, job/artifact metadata.
- `report.md`: bảng kết quả và cảnh báo.

`--output-dir PATH` đổi nơi lưu. Điểm đầu là `initial`, tiếp theo `sobol`, rồi `bayes` khi đủ quan sát hợp lệ. Nếu budget ≤ initial_points thì chưa có lượt GP đề xuất; cần tăng budget để thực sự kiểm tra BO.

## 3. Chạy Meep trên local Mac

Terminal A, giữ mở trong lúc chạy solver:

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
python scripts/solver.py local
python scripts/solver.py serve
```

Terminal B:

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
python scripts/solver.py status
python scripts/run_solver.py health
python scripts/lc_design.py --backend meep --no-retrieval --optimizer bayes --initial-points 2 --max-iter 3 --resolution 10 --num-wavelengths 3 --metric-scope band --max-el 0.01 --max-imb 0.01
```

Lệnh cuối tái hiện smoke test nhanh. Ngưỡng cố ý rất chặt để loop không dừng sớm; kỳ vọng 3 lượt và `exhausted`, không kỳ vọng thiết kế đạt. Resolution 10 và 3 mẫu chỉ để kiểm tra kết nối, tải artifact và cập nhật GP.

Một campaign tìm kiếm với ngân sách lớn hơn:

```bash
python scripts/lc_design.py --backend meep --no-retrieval --optimizer bayes --initial-points 8 --max-iter 25 --resolution 20 --num-wavelengths 15 --metric-scope band --max-el 1 --max-imb 1 --seed 0
```

Đây là cấu hình khởi đầu để khảo sát, chưa phải cấu hình đã hội tụ lưới. `--human-approval` yêu cầu nhập `y` trước từng simulation nếu muốn duyệt ứng viên. Mặc định CLI tự chạy tuần tự đến khi đạt hoặc hết ngân sách.

## 4. Chuyển sang PC khi máy sửa xong

Bật EDA server/Meep runtime trên PC theo cấu hình hiện có và bảo đảm Tailscale kết nối. Sau đó trên Mac:

```bash
python scripts/solver.py pc
python scripts/run_solver.py health
python scripts/lc_design.py --backend meep --no-retrieval --optimizer bayes --initial-points 8 --max-iter 25 --num-wavelengths 15
```

Profile PC đọc `EDA_PC_SERVER_URL`/`EDA_PC_API_TOKEN`, fallback `EDA_SERVER_URL`/`EDA_API_TOKEN` hiện có trong `.env`. Không cần sửa code BO. Bắt đầu phiên mới sau khi đổi solver; không trộn dữ liệu giữa hai máy nếu version/fidelity khác nhau. Khởi động lại Chainlit sau khi đổi profile.

Tắt việc gửi job mới:

```bash
python scripts/solver.py off
```

`off` áp dụng khi ứng dụng nạp lại cấu hình; không hủy job đã gửi và không dừng server local. Dừng server local bằng Ctrl+C ở Terminal A. Profile hiện tại sau kiểm thử vẫn là `local`; server thử nghiệm đã được dừng.

## 5. Chainlit và retrieval/LLM

```bash
python -m chainlit run scripts/chainlit_app.py -w
```

Chọn profile MMI, mở settings và chọn `bayes`, scope `band` hoặc `center`, số điểm khởi tạo và ngân sách. Meep trong UI dừng chờ duyệt trước mỗi simulation. Các lựa chọn hình học/chiết suất có sẵn tiếp tục áp dụng.

Để CLI dùng retrieval đã cấu hình trên cloud, bỏ `--no-retrieval`. Muốn thêm LLM cố vấn/tóm tắt, thêm `--llm` sau khi cấu hình provider/model tương ứng trong project. BO tự tính điểm tiếp theo, không cần Qwen/AnythingLLM để hoạt động. Nếu retrieval lỗi, graph ghi cảnh báo và chạy theo công thức giải tích; không xem đó là một lần truy xuất thành công.

## 6. Đọc trạng thái và xử lý lỗi

| Trạng thái | Ý nghĩa / thao tác |
|---|---|
| `passed` | Các metric tại mẫu đánh giá đạt ngưỡng của phiên; vẫn cần xác minh vật lý |
| `exhausted` | Hết budget, best được lưu; chưa đạt không đồng nghĩa solver lỗi |
| `failed_constraints` | Miền/tham số không đáp ứng schema hoặc fabrication rules |
| `simulator_error` | Xem error và job ID trong history, kiểm tra profile và server |
| `optimizer_error` | Xem warning, kiểm tra `[bo]` và môi trường; loop đã dừng |
| `awaiting_simulation` | Phiên đang chờ người duyệt trong process hiện tại |
| `simulation_pending` / `awaiting_evaluation` | Snapshot giữa chừng; nếu process đã chết, kiểm tra server trước khi chạy lại |

Exit code CLI là 1 cho `optimizer_error`, `simulator_error`, `failed_constraints`; `passed`, `exhausted` và người dùng dừng chủ động trả 0. Đọc trường `status` để phân biệt kết quả thiết kế.

Nếu mạng/solver timeout, không tự chạy lại ngay: job có thể còn trên server. Snapshot chưa hỗ trợ resume sau khi đóng process, và chưa có idempotency cho submit. Tìm job theo ID trong error/history hoặc danh sách job của EDA API. Timeout phía client cấu hình bằng `EDA_JOB_WAIT_TIMEOUT` trong `.env` (mặc định 1800 giây); đọc lại cấu hình bằng cách khởi động phiên mới.

Muốn scope ở trung tâm nhưng yêu cầu thêm bandwidth:

```bash
python scripts/lc_design.py --backend synthetic --no-retrieval --metric-scope center --min-bw 50 --max-iter 20
```

Đổi `--core-index` chỉ khi có giá trị hiệu dụng phù hợp với stack. Giá trị mặc định 2.85 chưa được suy ra tự động từ MPB. Đổi fidelity/spec thì mở campaign mới; dữ liệu lịch sử chưa được tự warm start.

## 7. Chạy tests

```bash
python -m pytest -q
```

Suite cần extra `[lc,bo,ui,dev]`, không cần khởi động solver hoặc truy cập cloud. Test synthetic/BO không chứng minh độ chính xác của mô phỏng Meep; bằng chứng Meep thật nằm riêng trong báo cáo.

Bản full metrics + Qwen ngày 24/12/2026: [hướng dẫn hiện tại](../2026-12-24-full-orchestrator/RUNBOOK.md).
