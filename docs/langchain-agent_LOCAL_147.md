# Lớp LangChain / LangGraph cho RAG Photonic IC

Bộ khung này đặt **trên** pipeline RAG hiện có, không thay thế nó. Funnel (filter → hybrid → rerank), Qdrant, PostgreSQL, collection và ingestion giữ nguyên. Phần mới nằm trong `src/rag/lc/`.

Gồm hai thứ dùng được độc lập:

1. **Agent tri thức** (`scripts/lc_chat.py`): hỏi đáp có trích dẫn `[S#]`, có trí nhớ theo thread, thay cho vòng lặp tool-calling tự viết trong `rag/agent/agent.py`.
2. **Vòng kín thiết kế MMI 2x2** (`scripts/lc_design.py`): truy xuất tri thức → ước lượng giải tích → đề xuất tham số → kiểm ràng buộc → mô phỏng → đánh giá → lặp. Chạy được hoàn toàn offline bằng simulator tổng hợp.

```
retrieve ─► plan ─► propose ─► check ─► simulate ─► evaluate ─┬─► write_report
                      ▲          │ vi phạm                    │ chưa đạt
                      └──────────┴────────────────────────────┘
```

**Phân vai.** LLM (tuỳ chọn, cờ `--llm`) chỉ làm hai việc: thu hẹp biên tìm kiếm dựa trên bằng chứng và viết tóm tắt. Chọn điểm tiếp theo, kiểm ràng buộc, chạy mô phỏng và chấm đạt/không đạt đều tất định, nên chạy lại với cùng seed cho cùng kết quả.

## 1. Cài đặt

```bash
git add -A && git commit -m "trước khi thêm lớp LangChain"   # để dễ hoàn tác
# chép src/, scripts/, tests/, docs/ của bộ khung vào gốc repo (không ghi đè file cũ)
python scripts/apply_lc_patches.py            # xem trước các vá nhỏ cho code cũ
python scripts/apply_lc_patches.py --apply
pip install -e ".[lc,dev]"
pytest tests/test_lc_*.py
```

### Các vá cho code cũ

Script `apply_lc_patches.py` chỉ thay đúng các đoạn văn bản đã đối chiếu, báo lỗi nếu file đã khác, chạy lại nhiều lần an toàn.

| Vá | File | Lý do |
|---|---|---|
| `candidate-tags` | `models.py` | `Candidate` mang `tags` để biết chunk nào chỉ là abstract |
| `filters-match-all` | `models.py` | `SearchFilters.tags_match_all`, mặc định `False` nên không đổi hành vi cũ |
| `sql-tag-operator` | `storage/relational.py` | Lọc tag theo AND (`@>`) thay vì OR (`&&`) khi cần |
| `sql-select-tags` | `storage/relational.py` | `get_chunks` trả thêm `tags` |
| `funnel-tags` | `retrieval/funnel.py` | Funnel gắn `tags` vào `Candidate` |
| `toolbox-match-all` | `agent/tools.py` | Tool tìm kiếm của agent lọc tag theo AND |
| `toolbox-abstract-note` | `agent/tools.py` | Đánh dấu `[CHỈ ABSTRACT]` trong kết quả tool |
| `pyproject-lc-extra` | `pyproject.toml` | Extra `[lc]` |
| `final-top-k-default` (tuỳ chọn, `--include-final-top-k`) | `config.py` | Mặc định `FINAL_TOP_K` trong code là `50`, trong `.env.example` và README là `5` |

Không vá cũng chạy được, nhưng agent sẽ không biết chunk nào chỉ là abstract (`content_scope` = `unknown`) và lọc nhiều tag vẫn là OR.

## 2. Cấu hình `.env`

Dùng lại các biến sẵn có (`DATABASE_URL`, `QDRANT_URL`, `LLM_API_BASE`, `LLM_API_KEY`, `LLM_MODEL`, `EDA_SERVER_URL`...). Biến riêng của lớp này, đều tuỳ chọn:

```env
LC_LLM_PROVIDER=openai_compatible   # hoặc google_genai (cần GOOGLE_API_KEY, pip install langchain-google-genai)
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

`MeepMMI2x2Simulator` gọi `run_meep_mmi_2x2`, đọc phổ `T31`/`T41` từ `mmi_2x2_results.json` đã tải về, rồi tính excess loss và imbalance (cùng định nghĩa với Q038/Q039 của `pic_bench`). Mỗi lượt có thể mất nhiều phút; hãy giữ `--max-iter` nhỏ và bật `--human-approval`. Đây là mô hình 2D chiết suất hiệu dụng: chưa đủ để chốt thiết kế khi chưa kiểm tra hội tụ lưới/PML và đối chiếu 3D.

### 3.4 Hỏi đáp với agent tri thức

```bash
python scripts/lc_chat.py --verbose
python scripts/lc_chat.py --postgres --thread nhom-mmi    # trí nhớ lưu trong PostgreSQL
```

Agent có 3 tool tri thức (bọc `ToolBox`, giữ nguyên mã nguồn `[S#]`) và 2 tool EDA (`estimate_mmi_geometry`, `simulate_mmi`). Lệnh `/new` mở thread mới.

## 4. Cấu trúc

```
src/rag/lc/
  config.py            biến .env riêng của lớp này
  llm.py               build_chat_model (OpenAI-compatible hoặc Gemini trực tiếp)
  retriever.py         FunnelRetriever, NullRetriever
  tools.py             build_knowledge_tools, build_eda_tools
  knowledge_agent.py   build_knowledge_agent, ask
  design_graph.py      DesignState, build_design_graph, run_design, save_run
  runtime.py           build_runtime, build_simulator (lắp thành phần thật của repo)
  eda/
    formulas.py        beat length, chiều dài MMI, vị trí cổng
    metrics.py         excess loss, imbalance, băng thông từ phổ truyền qua
    spec.py            DesignSpec, evaluate_spec
    constraints.py     FabConstraints, check_candidate
    proposer.py        propose_next (tìm kiếm cục bộ có seed)
    simulators.py      SyntheticMMISimulator, MeepMMI2x2Simulator
scripts/  lc_chat.py  lc_design.py  apply_lc_patches.py
tests/    test_lc_*.py
```

## 5. Mở rộng

- **Thêm simulator** (ví dụ Lumerical qua REST): viết lớp có `name` và `simulate(params) -> {"status", "metrics", "meta", "error"}`, trong đó `metrics` đến từ `metrics_from_spectra`. Truyền vào `build_design_graph(simulator=...)`.
- **Đổi bộ tối ưu**: thay `propose_next` (cùng chữ ký) bằng Bayesian optimization. Giữ nguyên `check` và `evaluate`.
- **Ràng buộc thật**: `FabConstraints` đang là **placeholder** (độ rộng tối thiểu 0.2 µm, khe cổng tối thiểu 0.2 µm). Thay bằng design rule của PDK trước khi tin kết quả.
- **Thêm chỉ tiêu**: bổ sung vào `evaluate_spec` (ví dụ dung sai độ rộng, chạy mô phỏng ở ±Δw).
- **Thêm tool**: viết hàm có docstring rõ ràng với `@tool` rồi đưa vào danh sách tool của agent.
- **Đổi mặc định**: `DEFAULT_DEVICE` trong `eda/spec.py` lấy từ `run_solver.py`; `core_index=2.85` là chiết suất hiệu dụng **giả định** của mô hình 2D.

## 6. Trạng thái kiểm chứng

Đã chạy được: 30 test trong `tests/test_lc_*.py` (không cần mạng, DB hay LLM thật), và `lc_design.py --backend synthetic --no-retrieval` chạy trọn vòng. Kiểm tra với `langchain 1.7.0`, `langchain-core 1.9.5`, `langgraph 1.3.3`, `langchain-openai 1.8.10`. Test dùng model giả có kịch bản và simulator giả; công thức MMI được đối chiếu với giá trị mặc định của repo (L ≈ 21.6 µm, offset ≈ 0.70 µm cho W = 4 µm) và số liệu Meep thật trong `data/processed/simulations/`.

**Chưa kiểm chứng**, cần bạn thử trên máy của bạn:

- `runtime.py`, `lc_chat.py` và `FunnelRetriever` với funnel/PostgreSQL/Qdrant thật.
- Các vá trong `apply_lc_patches.py` trên file thật (test dùng file mô phỏng, đoạn gốc chép từ bản bạn gửi). Script báo lỗi rõ nếu file đã khác.
- LLM thật: cả `with_structured_output(DesignAdvice)` lẫn tool-calling.
- `MeepMMI2x2Simulator` với máy Windows thật (test dùng runner giả và cấu trúc JSON chép từ kết quả thật).
- Checkpointer PostgreSQL (`--postgres`).

## 7. Giới hạn và xử lý sự cố

- **Gemini 3 và `thought_signature`.** `rag/agent/agent.py` hiện giữ nguyên `extra_content` của Gemini qua từng lượt tool-call. `langchain-openai` có thể làm mất trường này, khiến lượt thứ hai báo lỗi. Thử một câu hỏi cần hai lượt tool-call; nếu lỗi, đặt `LC_LLM_PROVIDER=google_genai` hoặc đổi model.
- **`GraphRecursionError`.** Mỗi lượt thiết kế đi qua ~4 node; giới hạn mặc định của LangGraph (25) không đủ. Script đã đặt `4*max_iter + 12`; nếu tự gọi graph, truyền `recursion_limit`.
- **Kho chủ yếu là abstract.** RAG phù hợp để gợi ý quan hệ định tính và công thức chung, không đủ số liệu dung sai. Bằng chứng `abstract_only` bị cấm làm cơ sở cho số liệu cụ thể trong prompt; mọi con số thiết kế phải đến từ mô phỏng.
- **Biên của LLM chỉ được thu hẹp.** Biên nằm ngoài biên an toàn hoặc sai định dạng bị bỏ và ghi vào cảnh báo.
- **Bộ đề xuất đơn giản.** Tìm kiếm cục bộ ngẫu nhiên đủ cho vòng thử; với mô phỏng thật tốn kém hãy dùng Bayesian optimization.
- **Trí nhớ.** `InMemorySaver` mất khi thoát chương trình. `--postgres` dùng bảng riêng của LangGraph, không phải `chat_sessions`/`chat_turns` của `HistoryStore`.
- **API thay đổi theo phiên bản.** `knowledge_agent.py` dùng `langchain.agents.create_agent` (LangChain 1.x) và lùi về `langgraph.prebuilt.create_react_agent` nếu thiếu.
