# Lớp LangChain / LangGraph cho RAG Photonic IC

Bộ khung này đặt **trên** pipeline RAG hiện có, không thay thế nó. Funnel (filter → hybrid → rerank), Qdrant, PostgreSQL, collection và ingestion giữ nguyên. Phần mới nằm trong `src/rag/orchestration/`.

Gồm hai thứ dùng được độc lập:

1. **Agent tri thức** (`scripts/lc_chat.py`): hỏi đáp có trích dẫn `[S#]`, có trí nhớ theo thread, dùng các công cụ truy xuất của `KnowledgeToolBox`.
2. **Vòng kín thiết kế MMI 2x2** (`scripts/lc_design.py`): truy xuất tri thức → ước lượng giải tích → đề xuất tham số → kiểm ràng buộc → mô phỏng → đánh giá → lặp. Chạy được hoàn toàn offline bằng simulator tổng hợp.

```
retrieve ─► plan ─► propose ─► check ─► simulate ─► evaluate ─┬─► write_report
                      ▲          │ vi phạm                    │ chưa đạt
                      └──────────┴────────────────────────────┘
```

**Phân vai.** LLM (tuỳ chọn, cờ `--llm`) chỉ làm hai việc: thu hẹp biên tìm kiếm dựa trên bằng chứng và viết tóm tắt. BO chọn điểm từ dữ liệu mô phỏng bằng seed; kiểm ràng buộc và chấm đạt dùng công thức. Tái lập cần giữ nguyên cấu hình, phiên bản thư viện và solver; bật LLM có thể làm thay đổi biên.

## 1. Cài đặt

```bash
source ../.venv/bin/activate
python -m pip install -e '.[lc,bo,dev,ui]'
pytest tests/test_lc_*.py
```

Các vá cho `models.py`, `storage/relational.py`, `retrieval/funnel.py` và `pyproject.toml` đã áp dụng. `KnowledgeToolBox` trong `src/rag/orchestration/toolbox.py` nối trực tiếp funnel và PostgreSQL; repo này không có các package `rag.agent` và `rag.memory` mà scaffold ban đầu tham chiếu. `scripts/apply_lc_patches.py` có thể kiểm tra lại các vá bằng dry-run.

## 2. Cấu hình `.env`

Dùng lại các biến sẵn có (`DATABASE_URL`, `QDRANT_URL`, `LLM_API_BASE`, `LLM_API_KEY`, `LLM_MODEL`, `EDA_SERVER_URL`...). Biến riêng của lớp này, đều tuỳ chọn:

```env
LC_LLM_PROVIDER=openai_compatible   # hoặc google_genai (dùng GOOGLE_API_KEY hoặc LLM_API_KEY)
LC_TOP_K=5                          # số chunk mỗi lần retriever trả về
LC_MAX_ITER=8                       # số lượt tối đa của vòng thiết kế
EDA_BACKEND=synthetic               # synthetic | meep
```

## 3. Cách dùng

### 3.1 Chạy thử vòng thiết kế offline (không DB, không LLM, không máy Windows)

```bash
python scripts/lc_design.py --backend synthetic --no-retrieval
```

In báo cáo Markdown và lưu `report.md` + `history.json` vào `data/processed/design_runs/<thời gian>/`. Tuỳ chọn thường dùng:

| Cờ | Ý nghĩa |
|---|---|
| `--max-el 0.5 --max-imb 0.3 --min-bw 40` | Yêu cầu thiết kế (dB, dB, nm) |
| `--width 4.0 --interference paired` | Độ rộng MMI (µm), kiểu giao thoa `paired`/`general` |
| `--max-iter 12 --seed 1` | Số lượt tối đa, seed của bộ đề xuất |
| `--llm` | Bật LLM cố vấn và tóm tắt (cần cấu hình LLM) |
| `--human-approval` | Dừng hỏi `y/N` trước mỗi lần mô phỏng |
| `--no-retrieval` | Bỏ truy xuất tài liệu |

Mô hình `synthetic` là **tổng hợp, không phải vật lý**: tối ưu của nó cố tình lệch so với công thức giải tích để vòng lặp có việc phải tìm. Dùng để kiểm tra luồng, đừng dùng kết quả để thiết kế.

### 3.2 Dùng RAG thật

Cần PostgreSQL/Qdrant đã ingest (xem README chính):

```bash
python scripts/lc_design.py --backend synthetic --llm
```

Retriever dùng funnel của bạn; các đoạn truy xuất được ghi vào báo cáo (kèm `abstract_only`/`full_text` nếu đã vá). Mất kết nối DB hoặc LLM lỗi không làm hỏng vòng lặp: chỉ thêm cảnh báo và chạy tiếp bằng công thức giải tích.

### 3.3 Dùng Meep trên máy Windows

```bash
python scripts/run_solver.py health            # kiểm tra meep_ready trước
python scripts/lc_design.py --backend meep --human-approval --max-iter 4
```

`MeepMMI2x2Simulator` gọi `run_meep_mmi_2x2`, đọc phổ `T31`/`T41` và `T42`/`T32` từ `mmi_2x2_results.json` đã tải về, rồi tính excess loss và imbalance (cùng định nghĩa với Q038/Q039 của `pic_bench`). Mỗi lượt có thể mất nhiều phút; hãy giữ `--max-iter` nhỏ và bật `--human-approval`. Đây là mô hình 2D chiết suất hiệu dụng: chưa đủ để chốt thiết kế khi chưa kiểm tra hội tụ lưới/PML và đối chiếu 3D.

### 3.4 Hỏi đáp với agent tri thức

```bash
python scripts/lc_chat.py --verbose
python scripts/lc_chat.py --postgres --thread nhom-mmi    # trí nhớ lưu trong PostgreSQL
```

Agent có 3 tool tri thức (bọc `KnowledgeToolBox`, dùng mã nguồn `[S#]`) và 2 tool EDA synthetic (`estimate_mmi_geometry`, `simulate_mmi`). Lệnh `/new` mở thread mới. Với backend Meep thật, dùng CLI vòng thiết kế để duyệt từng mô phỏng.

## 4. Cấu trúc

```
src/rag/orchestration/
  config.py            biến .env riêng của lớp này
  llm.py               build_chat_model (OpenAI-compatible hoặc Gemini trực tiếp)
  retriever.py         FunnelRetriever, NullRetriever
  tools.py             build_knowledge_tools, build_eda_tools
  knowledge_agent.py   build_knowledge_agent, ask
  design_graph.py      DesignState, build_design_graph, run_design, save_run
  session.py           DesignSession dùng chung CLI/UI, audit từng node
  cli.py               entry point rag-design
  runtime.py           build_runtime, build_simulator (lắp thành phần thật của repo)
  eda/
    formulas.py        beat length, chiều dài MMI, vị trí cổng
    metrics.py         excess loss, imbalance, băng thông từ phổ truyền qua
    spec.py            DesignSpec, evaluate_spec
    constraints.py     FabConstraints, check_candidate
    optimizer.py       OptimizerConfig, Sobol + SingleTaskGP + qLogNEI
    proposer.py        baseline tìm kiếm cục bộ có seed
    simulators.py      SyntheticMMISimulator, MeepMMI2x2Simulator
scripts/  lc_chat.py  lc_design.py  apply_lc_patches.py
tests/    test_lc_*.py
```

## 5. Mở rộng

- **Thêm simulator** (ví dụ Lumerical qua REST): viết lớp có `name` và `simulate(params) -> {"status", "metrics", "meta", "error"}`, trong đó `metrics` đến từ `metrics_from_spectra`. Truyền vào `build_design_graph(simulator=...)`.
- **Chọn bộ tối ưu**: `--optimizer bayes` (mặc định) hoặc `random`. BO dùng `--initial-points` quan sát hợp lệ trước khi fit GP. CLI/UI mặc định đánh giá worst-case theo các mẫu trong dải (`--metric-scope band`).
- **Ràng buộc thật**: `FabConstraints` đang là **placeholder** (độ rộng tối thiểu 0.2 µm, khe cổng tối thiểu 0.2 µm). Thay bằng design rule của PDK trước khi tin kết quả.
- **Thêm chỉ tiêu**: bổ sung vào `evaluate_spec` (ví dụ dung sai độ rộng, chạy mô phỏng ở ±Δw).
- **Thêm tool**: viết hàm có docstring rõ ràng với `@tool` rồi đưa vào danh sách tool của agent.
- **Đổi mặc định**: `DEFAULT_DEVICE` trong `eda/spec.py` lấy từ `run_solver.py`; `core_index=2.85` là chiết suất hiệu dụng **giả định** của mô hình 2D.

## 6. Kiểm chứng

Xem báo cáo migration trong `history-report/2026-12-21-migration-langchain-orchestrator.md` để biết kết quả kiểm thử ở repo hiện tại. Bộ test scaffold mô phỏng LLM/solver bằng fixture. LLM, database thật và Meep từ xa cần môi trường tương ứng để chạy trực tiếp.

## 7. Giới hạn và xử lý sự cố

- **Gemini 3 và `thought_signature`.** `langchain-openai` có thể làm mất trường này, khiến lượt thứ hai báo lỗi. Thử một câu hỏi cần hai lượt tool-call; nếu lỗi, đặt `LC_LLM_PROVIDER=google_genai` hoặc đổi model.
- **`GraphRecursionError`.** Mỗi lượt thiết kế đi qua ~4 node; giới hạn mặc định của LangGraph (25) không đủ. Script đã đặt `4*max_iter + 12`; nếu tự gọi graph, truyền `recursion_limit`.
- **Kho chủ yếu là abstract.** RAG phù hợp để gợi ý quan hệ định tính và công thức chung, không đủ số liệu dung sai. Bằng chứng `abstract_only` bị cấm làm cơ sở cho số liệu cụ thể trong prompt; mọi con số thiết kế phải đến từ mô phỏng.
- **Biên của LLM chỉ được thu hẹp.** Biên nằm ngoài biên an toàn hoặc sai định dạng bị bỏ và ghi vào cảnh báo.
- **Ngân sách BO.** Budget phải lớn hơn `initial_points` để có lượt GP đề xuất. Không bảo đảm hội tụ trong ngân sách nhỏ; dữ liệu cũ chưa tự warm start.
- **Trí nhớ.** `InMemorySaver` mất khi thoát chương trình. `--postgres` của agent tri thức dùng bảng riêng của LangGraph, không phải dữ liệu documents/chunks của RAG.
- **API thay đổi theo phiên bản.** `knowledge_agent.py` dùng `langchain.agents.create_agent` (LangChain 1.x) và lùi về `langgraph.prebuilt.create_react_agent` nếu thiếu.

## 8. Thay đổi so với kiến trúc trước

Kiến trúc LlamaIndex Orchestrator cũ đã được thay thế bằng LangChain/LangGraph trong `src/rag/orchestration`. `scripts/design.py` trỏ đến CLI mới. Checkpoint `state.json` cũ giữ trên đĩa, giao thức resume trước không tương thích với graph mới. Các phiên mới lưu history/report và UI dùng InMemorySaver trong phiên. CTKT nhập bằng cờ CLI hoặc cài đặt UI, LLM chỉ làm cố vấn.

Bản cập nhật BO ngày 23/12/2026, kết quả kiểm thử Meep local và hướng dẫn chạy lại: [weekly report](../weekly-report/2026-12-23-bayesian-orchestrator/README.md).
