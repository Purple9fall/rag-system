# Supervisor DeepSeek và các sub-agent bọc thành tool

Ngày 28/12/2026. Triển khai hướng 2 đã được người dùng chọn: Supervisor LLM điều phối động các specialist qua tool. **Một nhiệm vụ Design có thể gồm nhiều candidate/BO steps**, không bị ép trả về sau đúng một iteration. W/L tiếp tục là biến cần tìm; stack và các giả định vật lý lấy từ baseline SiN350.

## Kiến trúc đã triển khai

```mermaid
flowchart TD
    U[CTKT hoặc profile đã chấp nhận] --> S[Supervisor: DeepSeek]
    S <--> Q[requirements_agent]
    S <--> R[research_agent]
    S <--> D[design_agent]
    S <--> V[review_agent]
    R --> K[RAG]
    D --> B[Candidate hoặc BO batch W/L]
    B --> E[MEEP SiN 3D]
    V --> C[Metrics và kiểm tra số]
    C --> E
    E --> H[Journal đo đạc và ngân sách]
    H --> S
```

- Supervisor dùng `langchain.agents.create_agent`, tự chọn specialist/nhiệm vụ/thời điểm kết thúc theo kết quả tool. Không giữ chuỗi chuyển vai trò `if/elif` của controller cũ.
- Các worker được bọc bằng tool có input/output riêng. Design và Review dùng `create_agent` với các tool nội bộ, có vòng làm việc riêng.
- Requirement dùng Qwen trích xuất JSON có trích dẫn; Research dùng retrieval được thực thi bằng Python rồi Qwen tổng hợp. Hai worker này không bắt Qwen/AnythingLLM phải hỗ trợ native function calling. Research có tối đa 3 query được Supervisor cấp mỗi nhiệm vụ, không phải một ReAct agent nghiên cứu vô hạn.
- Worker context tách theo mỗi nhiệm vụ; journal đo đạc/budget/contract dùng chung. Kết quả trả về Supervisor để chọn bước tiếp theo.
- Các tool chạy tuần tự trong phiên đầu (`max_concurrency=1`); không khởi chạy nhiều job 3D song song trên Mac. Việc dùng sub-agent không tự đồng nghĩa chạy song song.

Pattern main-agent gọi sub-agent như tool phù hợp [hướng dẫn LangChain](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents). Không thêm dependency `langgraph-supervisor`; [tài liệu chuyển đổi](https://docs.langchain.com/oss/python/migrate/langgraph-supervisor) hướng sang `create_agent` và tool-wrapped workers.

## Vai trò, model và quyền tool

| Vai trò | Cấu hình hiện tại | Việc được làm |
| --- | --- | --- |
| Supervisor | **DeepSeek `deepseek-flash`** | Đọc trạng thái, giao Requirements/Research/Design/Review, phân bổ allowance trong budget, kết thúc |
| Requirements | Cấu hình Qwen hiện có | Trích xuất yêu cầu metric/đơn vị/trích dẫn; giữ profile cho phần không nêu rõ |
| Research | Cấu hình Qwen hiện có | Nhận query, truy xuất RAG, tổng hợp bằng chứng có E#; không sửa contract |
| Design | DeepSeek hiện có | Xem trial, đề xuất W/L cụ thể, gọi BO batch nhiều bước |
| Review | DeepSeek hiện có | Đánh giá độc lập và chạy bộ kiểm tra số tại một trial đo được |

Model/endpoint/workspace thực tế (không có key): [model-routing.json](model-routing.json).

Các tool Supervisor nhìn thấy: `campaign_status`, `requirements_agent`, `research_agent`, `design_agent`, `review_agent`, `finish_campaign`.

Design có `campaign_status`, `inspect_trial`, `evaluate_candidate`, `run_bo_batch`. Review có `campaign_status`, `inspect_trial`, `verify_trial`. Supervisor không có tool tùy ý chạy Python/shell hoặc sửa geometry/materials. Solver vẫn chạy qua adapter `SiNMMI3DSimulator` và workflow `meep_sin_mmi_3d`.

## Cấu hình DeepSeek trong `.env`

Đã thêm các trường riêng, không đưa credential vào báo cáo:

```dotenv
AGENT_SUPERVISOR_PROVIDER=deepseek
AGENT_SUPERVISOR_MODEL=deepseek-flash
AGENT_SUPERVISOR_API_BASE=https://api.deepseek.com
AGENT_SUPERVISOR_API_KEY=
AGENT_SUPERVISOR_TIMEOUT=300
```

Thứ tự tìm credential: `AGENT_SUPERVISOR_API_KEY` → `DEEPSEEK_API_KEY` → `AGENT_DESIGN_API_KEY` nếu Design cũng là DeepSeek và endpoint giống hệt. Không lấy key Qwen/local để gửi DeepSeek; đổi endpoint cần credential tương ứng. Có thể điền key Supervisor riêng sau này mà không đổi các role khác.

Supervisor/Design/Review dùng native DeepSeek tools với **`thinking.type=disabled` trong luồng mới**. Lý do: `ChatOpenAI` không giữ/round-trip `reasoning_content`, trong khi [DeepSeek thinking-mode tool calls yêu cầu truyền lại trường này](https://api-docs.deepseek.com/guides/thinking_mode/). Đã kiểm tra trực tiếp chế độ non-thinking tool calls. Cấu hình thinking của Qwen và client legacy không bị thay đổi.

Có biến giá tùy chọn `AGENT_SUPERVISOR_INPUT_USD_PER_MILLION` / `OUTPUT_USD_PER_MILLION` như các role khác. Để trống thì tiền ước lượng là `null`; không tự bịa đơn giá. Token được ghi theo provider; giá cấu hình đơn giản chưa tách cache discount.

## CTKT và profile

- Profile mặc định: `lumerical-automation/configs/sin350_baseline.json`: Si/BOX6/SiN350, silica cladding, strip etch hết, TE-like, access 1 µm, vật liệu đóng băng tại 1550 nm.
- W/L là biến, mặc định miền W=5–10 µm, L=20–200 µm; seed 6/40 µm không phải optimum.
- Chỉ tiêu không được nêu trong câu yêu cầu dùng giá trị profile đã cho phép giả định, có provenance `authorized_profile_assumption`; không hỏi lại n_core=2,85 hoặc ép cố định W/L.
- Ngưỡng người dùng nêu rõ phải có con số/đơn vị và trích dẫn nguyên văn. EL, imbalance, BW, IL nhánh, phase và RL được phân biệt. CTKT mâu thuẫn/khác nền công nghệ bị chặn trước solver, không âm thầm chuyển profile.
- Requirements có một lần sửa JSON khi lỗi định dạng. Không đủ/không hợp lệ thì ghi `requirements_blocked`, không lặp hỏi vô hạn và không gửi solver.
- Sau khi có lịch sử trial, contract không được worker sửa. Metadata giữ SHA-256 profile nguồn và contract đang dùng.

Nền vật lý giữ nguyên phạm vi [báo cáo baseline](../2026-12-28-sin-baseline/README.md): đầy đủ stack 3D nhưng epsilon vật liệu giữ cố định ở tâm; chưa process calibration hoặc fabrication robustness. Supervisor không khắc phục các hạn chế vật lý bằng nhận xét LLM.

## Ngân sách và số lần gọi

| Giới hạn mặc định | Giá trị | Đếm gì? |
| --- | --- | --- |
| Solver campaign | **10 job** | Tổng exploration và verification |
| Dự trữ verification | **5 job** nếu solver budget ≥6; nếu ít hơn thì 0 | Design không dùng phần dự trữ để exploration |
| Một nhiệm vụ worker | Tối đa **6 job** được giao | Có thể là một batch, không phải một iteration cố định |
| Tổng LLM | **80 attempts** | Cộng Supervisor và mọi worker, kể cả sửa JSON/thất bại |
| Supervisor | Tối đa **30 model calls** | Không phải 30 solver iterations |
| Mỗi vòng worker agent | Tối đa **8 model calls** | Design/Review có thể gọi nhiều tool bên trong |
| Retrieval | **10 search calls** cả campaign | Tối đa 3 query/nhiệm vụ Research |
| Token | **200.000 reported tokens** | Kiểm tra trước lần gọi tiếp; có thể vượt sau một response, không ước lượng token bị provider giấu |
| Solver timeout | **21.600 giây/job** | Timeout wait/worker, không phải thời gian chạy dự kiến |
| Wall budget | **86.400 giây** | Kiểm tra tại ranh giới model/tool calls; không phải cơ chế ngắt cứng một request đang chạy |

Một job W/L là **4 lượt FDTD** (reference + device cho từng input), nên 10 job có thể tương đương 40 lượt FDTD, cộng các mode solves. Cấu hình seed gần 59 triệu ô; toàn bộ campaign 3D vẫn nặng. Profile có `max_grid_cells`; điểm vượt giới hạn bị ghi nhận và không submit.

Mỗi solver job được journal trước khi gửi, không gửi lại duplicate. Nếu timeout/mất kết nối không rõ job có đang chạy, status là `solver_state_unknown` và dừng công việc vật lý; không tự retry. Ctrl+C trong lúc job chưa rõ kết quả cũng giữ trạng thái này. Cần đối chiếu job ở backend trước khi mở campaign thay thế.

## Review và kết luận

`verify_trial` cần 5 job trong allowance và campaign budget, giữ nguyên W/L/materials, lần lượt tăng:

1. Resolution FDTD.
2. Thời gian DFT.
3. Độ dày PML.
4. Mật độ mẫu phổ.
5. Chiều cao/lưới mode window.

Preflight cả bộ về tài nguyên trước khi gửi. Các tolerance diagnostic do dự án chọn: EL/imbalance/IL 0,1 dB; RL 1 dB; phase error 2°. Đây không phải ngưỡng mentor và chưa chứng minh hội tụ mode window theo chiều ngang.

Kết quả lưu `numerical_checks_passed` và `all_nominal_feasible` riêng. **`ready_for_signoff` luôn false** với baseline hiện tại. Supervisor không thể đổi status thành verified chỉ bằng câu trả lời. Khi chỉ tiêu nominal đạt, status là `nominal_feasible_unverified`; khi chưa đạt thì `finished_unverified` hoặc trạng thái lỗi/budget tương ứng.

## Cách chạy

Chạy các lệnh dưới đây từ thư mục `rag-system`. Lệnh `python` đã có trong PATH và dùng môi trường đã cài dependencies. Nếu bỏ `--output`, script tự tạo thư mục `data/processed/design_runs/supervisor_<mode>_<thời-gian>_<id>` và in đường dẫn. Có thể dùng `--output` để đặt tên riêng; thư mục đã tồn tại vẫn không bị ghi đè.

**1. Xem kế hoạch, không gọi API/solver:**

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
python scripts/lc_design.py --mode plan --use-profile-targets --output data/processed/design_runs/my_supervisor_plan
```

**2. Kiểm tra native tool-calling DeepSeek, không gọi worker/RAG/MEEP:**

```bash
python scripts/lc_design.py --mode probe --no-retrieval
```

**3. Chạy thử một job vật lý với CTKT tự nhiên:**

Chọn target solver bằng `scripts/solver.py local` hoặc `pc` như trước; backend phải có workflow SiN3D. Với local, terminal A chạy `python scripts/solver.py serve`. Terminal B:

```bash
python scripts/lc_design.py --mode run --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --solver-budget 1 --llm-budget 20 --no-retrieval --output data/processed/design_runs/my_supervisor_one_job
```

Đây là **job 3D đầy đủ**. CTKT mẫu rõ ràng có fast path Python; câu phức tạp và phần Research cần Qwen host hoạt động. Nếu muốn kiểm tra điều phối với chính bộ chỉ tiêu profile đã chấp nhận, thay `--request ...` bằng `--use-profile-targets` để bỏ phụ thuộc vào lần trích xuất đó.

**4. Campaign nhiều thí nghiệm, bật RAG khi agent cần:**

```bash
python scripts/lc_design.py --mode run --use-profile-targets --solver-budget 10 --llm-budget 80 --batch-size 6 --output data/processed/design_runs/my_supervisor_campaign
```

Không có số iteration cứng của Supervisor: agent có thể giao Design làm 2–5 thí nghiệm/BO steps trong một nhiệm vụ, gọi Review, quay lại Research/Design, rồi kết thúc trong ngân sách. `--verification-reserve 0` cho phép dùng toàn bộ solver budget cho exploration; khi đó có thể không còn ngân sách kiểm chứng.

**5. Một CLI duy nhất, Supervisor là mặc định:**

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB." --solver-budget 10 --human-in-the-loop
```

Từ ngày 30/12, `lc_design.py` gọi trực tiếp Supervisor; không cần `--controller`/`--backend`. Có `--request`, `--request-file` hoặc `--use-profile-targets` thì mặc định chạy campaign; không có thì chỉ tạo plan. `--mode plan`, `probe`, `intake`, `run` là các tác vụ của cùng CLI. `--max-iter` chỉ là alias của `--solver-budget`, không phải số vòng gọi Supervisor. Các tên cũ `supervised_design.py`, `design.py` cũng gọi đúng CLI này. Code CLI trước Supervisor được lưu nội bộ ở `legacy_cli.py` cho hồi quy, không là lựa chọn controller trong CLI chính. Chainlit chưa nối Supervisor. Xem [báo cáo gom CLI](../2026-12-30-cli-unification/README.md).

## Artifact và kiểm chứng thực tế

- Mỗi campaign có `history.json`: contract/profile, CTKT sources, model routing không có key, tasks/allowances, evidence, trial params/results, verification, budget và provider token usage.
- `report.md` là bản tóm tắt; kết luận LLM được ghi rõ không thay thế verdict số. Không lưu transcript model, reasoning hoặc API key. Checkpoint ứng dụng là journal atomic; chưa có auto-resume conversation/campaign sau khi tắt tiến trình.
- Tests dùng **LangChain graph/tool dispatch thật**, model/solver giả lập: multi-experiment delegation, Review độc lập, reserve 5 checks, token accounting, ngăn đổi stack/duplicate/budget, sửa delegation vượt budget, unknown-job không retry, CTKT có trích dẫn, routing CLI.
- Bộ hồi quy sau khi gom CLI ngày 30/12: **340 tests và 11 subtests đạt**. Các test giả lập không được dùng làm bằng chứng chất lượng thiết kế vật lý.
- DeepSeek API **thật** đã qua probe: **2 model calls, 1 tool call, 627 input +25 output =652 token**, **0 job solver**, không gọi worker/RAG. Xem [live-probe.json](live-probe.json).
- Chưa chạy campaign Supervisor + các model thật + MEEP 3D nặng. Kết quả fake trong tests chỉ xác nhận phần mềm, không được coi là thiết kế đạt vật lý.

Code chính: `src/rag/orchestration/cli.py` nhận lệnh; `supervisor.py` điều phối; `supervisor_contract.py` chuẩn hóa CTKT; config role ở `config.py`/`llm.py`. Entrypoint: `scripts/lc_design.py`. `supervisor_cli.py` chỉ re-export CLI để tương thích import cũ.

## Theo dõi terminal và human-in-the-loop

Terminal hiện in các event `model_started`, `model_finished`, `delegated`, `delegation_finished`, `retrieval_started`, `solver_submitted`, `solver_finished`, `tool_rejected`. Có role, thời gian tương đối, trial/W/L và kết quả J khi có. Đây là trạng thái/tác vụ công khai, không hiển thị reasoning của model. `--log-json` chuyển terminal sang JSON.

Mỗi campaign ghi thêm `events.jsonl` để xem ở terminal khác:

```bash
 tail -f data/processed/design_runs/my_supervisor_hitl/events.jsonl
```

Bật checkpoint trước mỗi nhiệm vụ specialist **và từng job solver bên trong batch**:

```bash
python scripts/lc_design.py --mode run --use-profile-targets --solver-budget 2 --human-in-the-loop --output data/processed/design_runs/my_supervisor_hitl
```

Tại checkpoint: Enter hoặc `c` tiếp tục; `status` xem trạng thái; `stop` dừng campaign, không gửi job kế tiếp. Nhập lệnh không hợp lệ giữ nguyên trạng thái tạm dừng. EOF cũng dừng. Pause này giữ tiến trình đang mở, không phải checkpoint tự resume sau khi tắt terminal.

Khi đang chờ API/solver, CLI chưa nhận lệnh tương tác tùy ý giữa chừng. Ctrl+C dừng orchestration; **không đảm bảo hủy job MEEP đã gửi ở backend**. Nếu job đã gửi nhưng chưa biết kết quả, lưu `solver_state_unknown`; kiểm tra backend trước khi chạy lại để tránh job trùng. Không dùng Ctrl+Z như cơ chế pause an toàn cho remote solver.

`--human-approval` là alias của `--human-in-the-loop` trong cùng CLI, ánh xạ sang checkpoint trên. Hai test mới kiểm tra stop trước submit không gửi job và checkpoint được gọi cho từng job trong batch.

## Sửa lỗi Requirements ngày 29/12

Các lần chạy cũ bị chặn vì model trích xuất sai định dạng hoặc tự sinh câu hỏi không cần thiết (ví dụ đòi literal `50:50` dù người dùng đã ghi “chia đều”). Các bản vá chỉ sửa từng định dạng trước đó chưa xử lý được quyền quyết định của model đối với dữ kiện đã rõ.

Requirements hiện là hybrid: nếu toàn bộ câu thuộc các mẫu CTKT rõ ràng, Python đọc số/đơn vị/trích dẫn và kiểm tra mâu thuẫn trực tiếp; không cần gọi Qwen cho câu đó. Phải nhận diện được toàn bộ nội dung mới dùng fast path. Thêm công nghệ/phân cực/điều kiện lạ sẽ chuyển sang Qwen; không âm thầm bỏ nội dung còn lại. Với nhánh Qwen, các fact rõ từ câu gốc được cung cấp trong prompt và giữ nguyên khi chuẩn hóa.

Test riêng bước Requirements, không khởi động campaign/MEEP:

```bash
python scripts/lc_design.py --mode intake --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm." --no-retrieval
```

Kỳ vọng `intake_passed`, solver jobs 0. Fast path không tiêu tốn lượt gọi LLM; câu phức tạp vẫn có thể cần Qwen và có thể bị chặn nếu thật sự mâu thuẫn/không được hỗ trợ.

Đã kiểm chứng ngày 29/12: câu mẫu gốc đạt `intake_passed` không cần LLM; câu mở đầu “Nhờ bạn thiết kế…” đi qua Qwen thật và đạt sau 1 call (1320 token), solver jobs 0 ở cả hai. Giá trị cuối được đối chiếu EL=0,5 dB, imbalance=0,2 dB, BW=80 nm; bằng chứng tại [intake-regression.json](intake-regression.json). Bộ hồi quy sau thay đổi parser: 330 tests +11 subtests đạt.
