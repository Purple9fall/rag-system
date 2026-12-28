> CLI thiết kế hiện bắt buộc CTKT: [hướng dẫn chạy hiện tại](weekly-report/2026-12-24-full-orchestrator/RUNBOOK.md). Các ví dụ flags thiết kế cũ phía dưới được thay bằng --request/--request-file.

# RAG System

Chọn solver Mac local, PC hoặc tắt bằng `python scripts/solver.py local|pc|off`. Xem [hướng dẫn chuyển solver](docs/solver-targets.md).

Hệ thống RAG xử lý tài liệu bằng **Docling / Unstructured / Apache Tika**, chunk và sinh câu trả lời bằng **LlamaIndex**, lưu trữ bằng **Qdrant** (vector database) và **PostgreSQL** (relational database). Truy xuất theo dạng **phễu**: `filter → hybrid search → rerank`.

## Kiến trúc

```
                        COLLECTION (tùy chọn)
API học thuật / trang tài liệu ──► tìm kiếm, lọc, chấm điểm
                              ──► data/raw/<topic>/ + data/metadata/*.jsonl

                         INGEST
 PDF / HTML / Office / text
      ──► parser (Docling → Unstructured → Tika, có fallback)
      ──► văn bản trung gian Markdown trong bộ nhớ
      ──► chunk (MarkdownNodeParser → SentenceSplitter, LlamaIndex)
      ──► encode (dense bge-m3 + sparse BM25)
      ──► PostgreSQL: documents + chunks (metadata, nội dung)
      ──► Qdrant   : dense + sparse vector, payload {doc_id, chunk_index}

                         QUERY (phễu)
 câu hỏi
   │
   ▼  Tầng 1 · FILTER   PostgreSQL lọc theo metadata → tập doc_id
   │                    (file_type, language, tags, file_name, khoảng thời gian)
   ▼  Tầng 2 · HYBRID   Qdrant dense + sparse, hợp nhất bằng RRF, chỉ trong tập doc_id
   │                    → top HYBRID_TOP_K chunk
   ▼  Tầng 3 · RERANK   Cross-encoder chấm lại (query, chunk) → top FINAL_TOP_K
   │
   ▼  Generation        LlamaIndex LLM trả lời, trích dẫn nguồn [n]
```

Phân vai hai database:

| Database | Lưu gì | Dùng ở đâu |
| --- | --- | --- |
| PostgreSQL | `documents` (metadata), `chunks` (nội dung văn bản) | Tầng 1 (filter), lấy nội dung chunk cho tầng 3 và generation |
| Qdrant | Dense vector, sparse vector, payload `doc_id` | Tầng 2 (hybrid search) |

`chunks.id` trong PostgreSQL trùng với point id trong Qdrant.

Crawler lưu file gốc theo định dạng lấy được, thường là PDF hoặc HTML; pipeline ingestion không yêu cầu lưu thêm bản `.md`. `parse_file` dùng Docling, Unstructured hoặc Tika để trích xuất nội dung; Docling xuất kết quả dạng Markdown trong bộ nhớ. Sau đó `MarkdownNodeParser` tách theo heading và `SentenceSplitter` chia thành các chunk. Vì vậy PDF và HTML vẫn có thể đi vào chunking trực tiếp.

## Cấu trúc thư mục

```
rag-system/
├── README.md
├── pyproject.toml            # dependencies, cài bằng pip install -e .
├── docker-compose.yml        # PostgreSQL + Qdrant
├── .env.example              # copy thành .env
├── sql/schema.sql            # bảng documents, chunks, index
├── configs/collection/       # nguồn, điều kiện, scoring, chủ đề
├── data/
│   ├── raw/                  # tài liệu theo chủ đề
│   ├── metadata/             # documents.jsonl, collection_log.jsonl
│   ├── temp/
│   └── processed/
├── scripts/
│   ├── init_db.py            # tạo schema + collection
│   ├── ingest.py             # nạp file hoặc collection manifest
│   ├── query.py              # hỏi đáp, hỗ trợ lọc collection/topic
│   ├── collect_data.py       # chạy collection
│   ├── evaluate_rag.py       # đánh giá retrieval
│   ├── lc_chat.py            # agent tri thức LangChain
│   └── lc_design.py          # vòng kín MMI bằng LangGraph
├── src/collection/           # tìm kiếm, crawl, tải, lọc, chấm điểm, metadata
├── src/ingestion/            # điều phối ingest corpus
├── src/retrieval/            # truy xuất và đánh giá corpus
├── src/rag/
│   ├── config.py             # đọc cấu hình từ .env
│   ├── models.py             # SearchFilters, Candidate, FunnelResult...
│   ├── factory.py            # lắp các thành phần
│   ├── ingestion/
│   │   ├── parsers.py        # Docling / Unstructured / Tika + fallback
│   │   ├── chunker.py        # LlamaIndex node parsers
│   │   └── pipeline.py       # Ingestor (dedup bằng sha256, đồng bộ 2 DB)
│   ├── embeddings/encoders.py    # dense (sentence-transformers) + sparse (fastembed BM25)
│   ├── storage/
│   │   ├── relational.py     # PostgresStore
│   │   └── vector.py         # QdrantStore (hybrid + RRF)
│   ├── retrieval/
│   │   ├── funnel.py         # phễu filter → hybrid → rerank
│   │   └── reranker.py       # CrossEncoderReranker
│   ├── generation/answer.py  # prompt + LlamaIndex LLM
│   ├── orchestration/        # LangChain agent + LangGraph thiết kế MMI
│   └── api/main.py           # FastAPI
└── tests/test_funnel.py      # test logic phễu bằng fake store
```

## Yêu cầu

- Python 3.10 trở lên
- Docker (cho PostgreSQL và Qdrant)
- Java 8 trở lên (Apache Tika)
- Một LLM API key (OpenAI hoặc dịch vụ tương thích OpenAI, xem mục "Dùng API và database miễn phí")

## Cài đặt và chạy

```bash
# 1. Môi trường
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 2. Cấu hình
cp .env.example .env        # sửa OPENAI_API_KEY, các tham số khác nếu cần

# 3. Database
docker compose up -d
python scripts/init_db.py

# 4. Nạp tài liệu
cp /duong/dan/tai-lieu/* data/raw/
python scripts/ingest.py data/raw --tags hop-dong 2025 --language vi

# 5. Hỏi đáp
python scripts/query.py "Điều khoản thanh toán là gì?"
python scripts/query.py "Điều khoản thanh toán là gì?" --file-type pdf --tag hop-dong --after 2025-01-01
python scripts/query.py "Điều khoản thanh toán là gì?" --no-answer     # chỉ xem kết quả truy xuất
```

Lần chạy đầu sẽ tải model (bge-m3, bge-reranker-v2-m3, BM25) và Docling tải model layout/OCR, nên mất thời gian.

### Orchestrator LangChain / LangGraph

Orchestrator được triển khai tại `src/rag/orchestration/`. LangChain gọi tool tri thức và LLM cố vấn. LangGraph chạy vòng thiết kế MMI 2×2 theo graph có feedback:

```text
retrieve → plan → propose → check → simulate → evaluate → write_report
                     ↑         │                     │
                     └─────────┴─────────────────────┘
```

Từ thư mục `rag-system` với venv chung:

```bash
source ../.venv/bin/activate
python -m pip install -e '.[lc,bo,ui,dev]'
# Chạy vòng thiết kế thử offline (dữ liệu tổng hợp)
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm" --backend synthetic --no-retrieval --max-iter 20
# Dùng RAG và LLM cố vấn
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm" --backend synthetic --llm
# Mô phỏng trên PC với Meep, duyệt mỗi ứng viên
python scripts/run_solver.py health
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm" --backend meep --human-approval --max-iter 4
# Agent hỏi đáp
python scripts/lc_chat.py --no-eda
```

`python scripts/design.py` cũng gọi CLI LangGraph mới. CLI nhận CTKT có cấu trúc qua các cờ `--max-el`, `--max-imb`, `--min-bw`, `--center`, `--span`, `--width`, `--core-index`, `--cladding-index`, `--wg-width-nm`, `--num-wavelengths`. Mô hình 2D mặc định dùng chiết suất hiệu dụng ví dụ chưa được xác minh. Xem [hướng dẫn chi tiết](docs/langchain-agent.md).

### Chat UI với Chainlit

```bash
PYTHONPATH=src chainlit run scripts/chainlit_app.py --host 127.0.0.1 --port 8000
```

Mở `http://127.0.0.1:8000`. Chọn chế độ:

| Chế độ | Hành vi |
|---|---|
| **Hỏi đáp RAG** | Retrieval → rerank → generation có nguồn |
| **Agent tri thức LangChain** | Gọi công cụ tìm kiếm, liệt kê tài liệu và đọc chunk lân cận |
| **MMI — chỉ đề xuất** | LangGraph dừng trước mô phỏng, hiển thị ứng viên để duyệt |
| **MMI — chạy đầy đủ** | Chạy vòng kín đến khi đạt, hết lượt hoặc lỗi; duyệt từng job Meep |
| **MMI — mô phỏng thủ công** | Điền bảng tham số, gửi một job Meep, xem số liệu và ảnh |

Chọn CTKT và backend trong cài đặt chat rồi bấm **Bắt đầu**. Synthetic là kết quả tổng hợp để thử vòng lặp. Meep là mô phỏng FDTD 2D trên PC. Mở các bước graph để xem dữ liệu truy xuất, ứng viên, kiểm tra, mô phỏng và đánh giá. Bản ghi `history.json` và `report.md` nằm trong `data/processed/design_runs/`; artifacts Meep nằm trong `EDA_DOWNLOAD_DIR`. Checkpoint graph trên UI ở bộ nhớ của phiên hiện tại. Các checkpoint `state.json` cũ thuộc kiến trúc trước, có thể đọc bằng file báo cáo cũ nhưng CLI mới không resume chúng. Trong chế độ thủ công, mỗi bảng chỉ gửi một job và vẫn hiển thị ảnh, kết quả JSON dạng bảng. Khi mất kết nối PC, kiểm tra trạng thái job trên PC trước khi gửi lại.

### Thu thập tài liệu PIC bằng crawler

Crawler cho collection `01_photonicICfundamental` có 11 topic trong `configs/collection/topics/`. Nguồn, điều kiện lọc, giới hạn request và điểm chọn tài liệu nằm trong bốn file YAML dùng chung ở `configs/collection/`. Crawler dùng `urllib` để tải và BeautifulSoup để đọc HTML. **Crawl và ingestion là hai bước riêng:** `collect_data.py` không tạo embedding, không kết nối PostgreSQL/Qdrant và không tự gọi `ingest.py`. Bạn có thể thử crawl trước khi khởi động database hoặc cấu hình LLM.

Sau khi cài project bằng `pip install -e .` như ở trên, đặt email liên hệ cho User-Agent trong môi trường shell. `collect_data.py` không tự đọc biến này từ `.env`:

```bash
export CRAWLER_CONTACT_EMAIL='you@example.com'
python scripts/collect_data.py --topic pic_fundamentals --dry-run
```

`--dry-run` vẫn gửi request và có thể tải nội dung vào bộ nhớ, nhưng không ghi file, manifest hoặc log. Khi kết quả phù hợp, chạy thật:

```bash
python scripts/collect_data.py --topic pic_fundamentals
python scripts/collect_data.py --topic mmi_coupler --topic mmi_geometry  # nhiều topic
python scripts/collect_data.py                                      # cả 11 topic
```

Kết quả JSON: `discovered` là số ứng viên; `selected` là số đạt bộ lọc và điểm; `saved` là số bản ghi/topic được lưu; `downloaded` là số file nội dung được xử lý (gồm cả HTML abstract, không đồng nghĩa toàn văn); `skipped` là số bỏ qua; `failed` là lỗi discovery/download không xử lý được. `auto_accepted` là số bản ghi được gán `accepted` tự động; `rejected` là số bị loại. `--dry-run` vẫn truy cập mạng và xử lý trong bộ nhớ nhưng không ghi file. Lỗi truy cập nhà xuất bản có thể được xử lý bằng abstract nên không nhất thiết tăng `failed`; xem `retrieval_errors` trong metadata.

**Chính sách journal hiện tại.** Crossref tìm và kiểm tra ISSN theo 15 journal trong `configs/collection/sources.yaml`, gồm Nature Photonics (ISSN 1749-4885 / 1749-4893). Bản ghi vượt qua bộ lọc và điểm chọn được gán `accepted` tự động; thiếu chứng cứ toàn văn hoặc loại bài xuất bản vẫn được ghi trong `validation_reasons`. Các link toàn văn bổ sung do Crossref cung cấp phải ghi `content-version: vor`. Nguồn kỹ thuật có chính sách riêng. GDSFactory áp dụng cho `eda_automation` và `mmi_geometry`, còn hướng dẫn SciPy áp dụng cho `optimization_algorithms`.

**Bài cũ và độ mới.** Không có giới hạn năm cứng trong `constraints.yaml` (`published_from_year` và `published_through_year` đều là `null`). Trong `scoring.yaml`, bài xuất bản trong vòng 15 năm được 10/10 điểm độ mới; bài cũ hơn được 5/10, thiếu năm được 0. Ngưỡng chọn vẫn là 55/100. Crossref dùng `discovery_year_split` trong `sources.yaml` để dành khoảng 70% số dòng yêu cầu cho nhóm cũ, 30% cho nhóm gần đây, làm tròn theo từng journal. Với năm chạy 2026 và `recent_years: 4`, hai nhóm là đến hết 2022 và từ 2023 trở đi. Mốc năm tự dịch chuyển theo năm chạy. Mỗi journal/query có hai request thay vì một, tổng số dòng yêu cầu giữ nguyên; nếu chỉ có ngân sách một dòng thì không chia nhóm. Đây là phân bổ tìm kiếm, không bảo đảm tỷ lệ trong kết quả cuối hoặc khả năng lấy toàn văn. Giữ nguyên điều kiện journal, DOI, liên quan chủ đề và phiên bản tài liệu. Đặt `discovery_year_split.enabled: false` để quay về một request không chia năm.

Crawler ưu tiên toàn văn từ nhà xuất bản, chỉ nhận domain cho phép, kiểm tra robots.txt và bằng chứng giấy phép mở. Nếu chưa có toàn văn, thử ResearchGate **chỉ nhận VoR**, sau đó Sci-Hub theo DOI. Hai provider được cấu hình tại `crossref.researchgate_fallback` và `crossref.full_text_fallback` trong `sources.yaml`. Các fallback chỉ nhận bài journal trong allowlist, PDF đọc được và tìm thấy DOI tương ứng trong ba trang đầu. Nếu vẫn thiếu toàn văn, lấy abstract từ Crossref hoặc trang bài báo và lưu HTML có nhãn **Abstract only**. Không dùng Unpaywall; arXiv và OpenAlex mặc định tắt.

ResearchGate phải có DOI của chính bài khớp DOI cần tìm và nhãn **VoR / Version of record gắn với link tải**. Nhắc đến VoR trong phần giải thích chung, bản accepted manuscript, preprint, preview hoặc DOI nằm trong danh mục tài liệu tham khảo không đủ điều kiện. Metadata ghi `full_text_provider: researchgate`, `document_version: published`, `full_text_version_label: VoR` và bằng chứng nhãn theo file trong `full_text_version_evidence`. Đây là phiên bản được nguồn gắn nhãn; không tự xác nhận quyền tái sử dụng. Auto-validation từ chối bản ghi ResearchGate thiếu bằng chứng VoR, dù điểm chọn cao.

Fallback kiểm tra lại và tái sử dụng PDF từ `data/temp/fulltext_trial/`. File chỉ vào raw khi DOI được khám phá lại và qua điều kiện chọn của collector. PDF fallback ghi `full_text_provider: scihub`, `document_version: unknown`, `full_text_doi_verified: true`, `reuse_rights_verified: false`; không coi là đã xác minh phiên bản xuất bản hoặc giấy phép. Auto-validation ghi cảnh báo trong `validation_reasons`.

Abstract được lưu với `review_status: accepted` và `content_scope: abstract_only`. Ingestion nạp abstract như nguồn kiến thức giới hạn, gắn tag `content_scope:abstract_only` để phân biệt với toàn văn. Nếu không có abstract/body thì ứng viên không vượt qua điều kiện hiện tại. Policy hiện tại là `publisher_researchgate_vor_then_scihub_v1`: bản ghi thuộc policy cũ được thử lại khi cần, toàn văn publisher cũ vẫn dùng lại. Để thử tiếp abstract đã mang policy hiện tại, dùng `--refresh-abstracts`. Không tự xóa dữ liệu arXiv đã tải trước đây.

Với bản ghi Crossref, manifest có thêm `abstract_relevance_score` (0–100), `abstract_relevance_band`, `abstract_relevance_reasons`, `access_status`, `acquisition_recommendation` và `acquisition_recommendation_reason`. Điểm abstract cộng 70 điểm nếu có ít nhất một core term, tối đa 30 điểm theo tỷ lệ context terms khớp, rồi trừ điểm nếu abstract có exclude term. Ngưỡng đề xuất cấu hình tại `scoring.abstract_screening.seek_full_text_threshold`. Đây là tín hiệu liên quan chủ đề, độc lập với điểm chất lượng tổng thể và allowlist journal. `seek_legal_access` chỉ đề xuất tìm bản toàn văn qua con đường hợp pháp khi abstract đạt ngưỡng, journal được allowlist và có DOI; hệ thống không tự vượt paywall. `already_retrieved` nghĩa là đã lấy được toàn văn; `open_access_evidence_unavailable` nghĩa là có dấu hiệu giấy phép mở nhưng crawler chưa lấy được file; `unknown` nghĩa là chưa xác định được trạng thái truy cập, không khẳng định bài bị khóa.

Tài liệu PDF/HTML được lưu ở `data/raw/<topic>/`; `pic_fundamentals` có thêm các thư mục `architecture`, `waveguides`, `propagation`, `modes`, `mode_interaction`. Metadata và log từng lượt nằm ở `data/metadata/documents.jsonl` và `data/metadata/collection_log.jsonl`. Hai file JSONL chỉ xuất hiện sau khi chạy thật. Kiểm tra kết quả bằng:

Một lượt chạy tất cả topic không bảo đảm mọi thư mục raw đều có file: còn phụ thuộc độ phủ journal, mức liên quan, điểm và truy cập nguồn. Coverage chỉ đếm bản ghi toàn văn mới nhất theo identity/topic, không đếm abstract.

```bash
find data/raw -type f ! -name .gitkeep | sort
tail -n 3 data/metadata/collection_log.jsonl
```

Nguồn Ansys giữ nguyên, chỉ áp dụng cho các topic kỹ thuật đã cấu hình. HTTP 403 khiến crawler ngừng gọi host trong lượt chạy. Bộ tải tuân thủ robots.txt; không vượt đăng nhập hoặc paywall. Crossref dùng API công khai không cần key; ngoại lệ robots chỉ áp dụng đúng endpoint API, không áp dụng trang nhà xuất bản.

Khi đã có file toàn văn hoặc abstract và muốn nạp chúng vào RAG, khởi động PostgreSQL/Qdrant, chạy `scripts/init_db.py` theo hướng dẫn ở trên, rồi gọi ingestion riêng:

```bash
python scripts/ingest.py --collection --topic pic_fundamentals
python scripts/query.py 'What is an optical waveguide mode?' --collection --topic pic_fundamentals
```

`ingest.py --collection` nạp bản ghi có `review_status: accepted` và `file_path` trong manifest, gồm cả `abstract_only`. Abstract được gắn tag `content_scope:abstract_only`; đó là tóm tắt bài báo, không phải bằng chứng toàn văn. Sách chưa có `rights_status: approved`, preprint và bản ghi không hợp lệ cho ingestion vẫn bị bỏ qua và đếm ở `not_accepted`. PDF/HTML được parser trích xuất trực tiếp; nội dung trích xuất chuyển thành Markdown trong bộ nhớ trước khi chunking, không cần bước chuyển file sang `.md`. Bỏ `--topic` để nạp tất cả topic. Lịch trong `settings.yaml` chưa được nối với scheduler; các lệnh crawl hiện chạy thủ công.

Mỗi dòng của bộ đánh giá JSONL cần `question` và `relevant_files` (danh sách tên file từ manifest), có thể thêm `topic_id`. Ví dụ:

```json
{"question":"How does self imaging work in an MMI coupler?","topic_id":"mmi_coupler","relevant_files":["<sha256>.pdf"]}
```

```bash
python scripts/evaluate_rag.py path/to/questions.jsonl --top-k 5 --output data/processed/01_photonicICfundamental/evaluation.json
```

Kết quả đánh giá gồm hit rate@k và MRR@k. Cấu hình lịch trong `settings.yaml` là thông số cho scheduler sẽ tích hợp sau; chạy các script trên là thủ công.

### API

```bash
uvicorn rag.api.main:app --reload

curl -X POST http://localhost:8000/query -H "Content-Type: application/json" -d '{
  "question": "Điều khoản thanh toán là gì?",
  "filters": {"file_types": ["pdf"], "tags": ["hop-dong"]},
  "top_k": 5
}'
```

Response gồm `answer`, `stats` (số tài liệu sau filter, số chunk hybrid, thời gian từng tầng) và `sources`.

## Cấu hình (`.env`)

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql://rag:rag@localhost:5432/rag` | Kết nối PostgreSQL |
| `QDRANT_URL`, `QDRANT_API_KEY` | `http://localhost:6333`, trống | Kết nối Qdrant |
| `QDRANT_COLLECTION` | `rag_chunks` | Tên collection |
| `DENSE_MODEL`, `DENSE_DIM` | `BAAI/bge-m3`, `1024` | Model dense và số chiều. Đổi model thì phải đổi `DENSE_DIM` và tạo lại collection |
| `SPARSE_MODEL` | `Qdrant/bm25` | Model sparse của fastembed |
| `RERANK_MODEL`, `ENABLE_RERANK` | `BAAI/bge-reranker-v2-m3`, `true` | Cross-encoder; đặt `false` để bỏ tầng 3 |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | `512`, `64` | Kích thước chunk (token) |
| `HYBRID_TOP_K` | `50` | Số chunk giữ lại sau tầng 2 |
| `FINAL_TOP_K` | `5` | Số chunk cuối cùng đưa vào LLM |
| `LLM_MODEL` | `gpt-4o-mini` | LLM của LlamaIndex |
| `DEFAULT_LANGUAGE` | `vi` | Ngôn ngữ gán cho tài liệu khi không truyền `--language` |
| `DEVICE` | trống | `cpu`, `cuda`, `mps` |

## Validation tự động tài liệu đã thu thập

Crawler dùng `auto_validation.py` và gán `review_status: accepted` cho bản ghi đã qua bộ lọc chủ đề và điểm chọn; bản ghi bị đánh dấu retracted được gán `rejected`. Các cảnh báo về điểm chấp nhận, toàn văn, nguồn và loại bài được giữ trong `validation_reasons`, không cần duyệt thủ công. Journal allowlist nằm ở `sources.yaml`; ngưỡng điểm và chính sách validation ở `constraints.yaml`. Citation chỉ cộng điểm. Ingestion nhận abstract với nhãn riêng, nhưng tiếp tục bỏ qua preprint và sách chưa được phê duyệt quyền sử dụng. Các bản ghi cũ có trạng thái `needs_review` đã được chuyển sang `accepted` trong manifest hiện tại.

## Dùng API và database miễn phí

Phần này hướng dẫn thay Docker local bằng dịch vụ cloud miễn phí và dùng LLM miễn phí. Các gói miễn phí và tên model đổi thường xuyên, hãy kiểm tra lại trên trang của từng nhà cung cấp.

### 1. LLM (API key)

1. Lấy key: Groq (console.groq.com), Google AI Studio (aistudio.google.com/apikey) hoặc Mistral (console.mistral.ai).
2. Mở `.env`, điền ba biến:

```env
# Groq
LLM_API_BASE=https://api.groq.com/openai/v1
LLM_API_KEY=dan-key-vao-day
LLM_MODEL=openai/gpt-oss-120b

# Gemini (chép đúng model ID từ AI Studio)
# LLM_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai/
# LLM_API_KEY=dan-key-vao-day
# LLM_MODEL=<model-id>
```

3. Cài thêm gói: `pip install -e .` (đã có `llama-index-llms-openai-like` trong `pyproject.toml`).
4. Thử: `python scripts/query.py "câu hỏi"`.

Gói miễn phí có giới hạn token mỗi phút. Nếu gặp lỗi 429, giảm `FINAL_TOP_K` trong `.env` hoặc đổi sang model/nhà cung cấp khác. Một số gói miễn phí cho phép nhà cung cấp dùng prompt để cải thiện sản phẩm, vì vậy không dùng cho tài liệu mật.

### 2. Qdrant Cloud (API key)

1. Đăng ký tại cloud.qdrant.io, tạo cluster gói Free.
2. Sao chép Cluster URL và tạo API key trong dashboard.
3. Điền vào `.env`:

```env
QDRANT_URL=https://xxxx.region.cloud.qdrant.io
QDRANT_API_KEY=dan-api-key-vao-day
```

4. Chạy `python scripts/init_db.py` để tạo collection trên cluster.

### 3. PostgreSQL miễn phí (chuỗi kết nối)

1. Tạo project tại neon.com (hoặc Supabase), sao chép connection string trong dashboard.
2. Điền vào `.env`, giữ nguyên `?sslmode=require`:

```env
DATABASE_URL=postgresql://USER:PASSWORD@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require
```

3. Nên dùng chuỗi kết nối trực tiếp (không có `-pooler` trong hostname) để chạy `init_db.py`.
4. Chạy `python scripts/init_db.py`, sau đó `ingest.py` và `query.py` như bình thường.

Lưu ý bảo mật: không commit file `.env` (đã nằm trong `.gitignore`), không dán key vào chat hay issue. Nếu lộ key, thu hồi và tạo key mới.

## Quyết định thiết kế

- **Filter trước, vector sau.** Tầng 1 thu hẹp phạm vi bằng SQL rồi truyền `doc_id` xuống Qdrant dưới dạng payload filter, nên hybrid search chỉ chạy trên tập đã lọc. Nếu filter trả về rỗng, phễu dừng ngay và không gọi Qdrant.
- **Hybrid bằng RRF phía Qdrant.** Dense và sparse được prefetch song song rồi hợp nhất bằng Reciprocal Rank Fusion, không cần tự chuẩn hóa điểm.
- **Nội dung chunk nằm ở PostgreSQL**, Qdrant chỉ giữ vector và id. Cách này giữ payload Qdrant nhỏ và cho phép sửa hoặc xóa nội dung tại một nơi.
- **Dedup bằng sha256.** File đã nạp sẽ bị bỏ qua, dùng `--force` để nạp lại.
- **Đồng bộ hai DB.** Ghi PostgreSQL trước, rồi Qdrant; nếu Qdrant lỗi thì xóa bản ghi PostgreSQL vừa ghi.
- **Chuỗi parser có fallback.** Docling cho PDF/Office/ảnh, Unstructured cho định dạng còn lại, Tika là phương án cuối.

## Hạn chế cần biết

- **BM25 và tiếng Việt.** Model `Qdrant/bm25` của fastembed mặc định dùng stemmer tiếng Anh và không tách từ tiếng Việt, nên nhánh sparse kém hơn nhánh dense với tiếng Việt. Muốn tốt hơn, tách từ trước (ví dụ underthesea, pyvi) hoặc dùng sparse của bge-m3.
- **Danh sách `doc_id` lớn.** Filter trả về hàng chục nghìn tài liệu sẽ làm payload filter của Qdrant nặng. Khi đó nên lưu thêm các trường lọc (file_type, tags...) vào payload Qdrant và lọc trực tiếp ở đó.
- **Kết nối PostgreSQL mở theo từng thao tác**, chưa dùng connection pool.
- **Không có ACL.** Chưa có phân quyền theo người dùng.
- **Chưa kiểm thử với dịch vụ thật.** Mới chạy unit test cho logic phễu (`pytest`) với store giả. Chưa chạy đầu-cuối với PostgreSQL, Qdrant và model thật. API của Docling, Unstructured, qdrant-client và fastembed đổi theo phiên bản, nếu gặp lỗi import hoặc tham số thì kiểm tra lại phiên bản.

## Kiểm thử

```bash
pytest
```

### Thu thập sách nền tảng (pilot)

Nguồn `curated_books` trong `configs/collection/sources.yaml` hiện bật PDF chính thức **Physics of Light and Optics** (BYU), dành cho `pic_fundamentals` và `simulation_solvers`. Hai sách Okamoto và Silicon Photonics Design được lưu làm mục tiêu nhưng chưa bật tải vì chưa có URL toàn văn được phép sử dụng. Nguồn Ansys và journal giữ nguyên.

```bash
python scripts/collect_data.py --source curated_books --topic pic_fundamentals --dry-run
python scripts/collect_data.py --source curated_books --topic pic_fundamentals
```

Sách được đọc bằng pypdf để đánh giá nội dung, giới hạn 50 MB/1.500 trang và tối thiểu 500 ký tự. Không tự OCR sách scan. Điểm chọn tối thiểu 25; ngưỡng điểm và trạng thái quyền sử dụng được ghi trong `validation_reasons`. BYU mặc định `rights_status: needs_review`; tải file và gán `accepted` trong metadata không đồng nghĩa được nạp RAG. ISBN không bắt buộc đối với sách miễn phí do tác giả phát hành; nhận diện hiện dùng URL chính thức. Chỉ nhận sách/chương từ URL đã cấu hình, không lấy mô tả hoặc mục lục làm toàn văn. `--source` không tự bật một nguồn đang tắt.

Collection chỉ trích xuất tối đa 30 trang đầu sách để screening; metadata ghi `screening_pages`. Toàn bộ PDF được giữ khi tải thành công, còn ingestion xử lý nội dung đầy đủ khi quyền sử dụng đã được phê duyệt.

### Khi journal chỉ lưu abstract hoặc publisher chặn truy cập

Crossref được dùng để tìm DOI và URL bài báo. Crawler ưu tiên URL nhà xuất bản có trong metadata Crossref, sau đó mới thử `doi.org`; URL HTTP của domain nhà xuất bản trong whitelist được nâng lên HTTPS. Khi Optica chuyển sang trang kiểm tra truy cập, crawler ngừng gọi host đó, thử fallback theo DOI rồi mới lưu abstract nếu có. Không vượt trang kiểm tra hoặc robots.txt. Bản ghi không có abstract lẫn toàn văn sẽ không trở thành tài liệu cho RAG.

```bash
# Chạy lại một topic và thử nâng cấp các abstract đã lưu thành toàn văn.
python scripts/collect_data.py --source crossref --topic mmi_coupler --refresh-abstracts
```

`--refresh-abstracts` thử lại publisher, ResearchGate VoR và fallback toàn văn khác (ưu tiên cache Sci-Hub đã có); có thể vẫn bị chặn và tốn thời gian. Không dùng cờ này khi chỉ muốn đọc lại kết quả đã có. Trong JSON kết quả, `abstract_saved` và `full_text_saved` đếm file mới của hai loại; `downloaded` vẫn bao gồm cả abstract HTML. `failed` không tính lỗi truy cập publisher đã xử lý bằng fallback; xem `retrieval_errors` của từng bản ghi để biết lý do. `discovered` đếm DOI khác nhau trong mỗi topic/source; giới hạn `max_records_per_topic_per_source` được chia giữa các truy vấn topic. Mức hiện tại là 280 với allowlist 15 journal.

### Crawl lại với Nature Photonics và fallback toàn văn

```bash
source ../.venv/bin/activate
export CRAWLER_CONTACT_EMAIL="email-cua-ban@example.com"

# Tất cả nguồn đang bật, tất cả topic.
python scripts/collect_data.py --refresh-abstracts

# Hoặc chỉ bài journal qua Crossref, tất cả topic.
python scripts/collect_data.py --source crossref --refresh-abstracts

# Hoặc chỉ một topic.
python scripts/collect_data.py --source crossref --topic mmi_coupler --refresh-abstracts
```

Chọn một lệnh crawl theo phạm vi cần chạy. Không cần xóa raw/metadata cũ: collector ghi nối manifest và lưu file mới. Collection chưa chạy ingestion; sau khi crawl xong mới nạp bằng `python scripts/ingest.py --collection`. HTML abstract đã ingest có thể vẫn còn trong DB vì PDF có hash khác; lượt crawl không tự dọn PostgreSQL/Qdrant.

Đặt cả `researchgate_fallback.enabled: false` và `full_text_fallback.enabled: false` để chỉ tìm toàn văn từ publisher. Các fallback mặc định giãn cách 3 giây/host; host bị chặn hoặc robots.txt không đọc được sẽ không được vượt qua.

### Thử riêng ResearchGate VoR

```bash
# Tất cả DOI journal hiện có trong manifest; không ghi lại manifest/raw.
python scripts/check_researchgate_access.py

# Hoặc một mẫu nhỏ theo topic.
python scripts/check_researchgate_access.py --topic mmi_coupler --limit 10
```

PDF thử và log nằm ở `data/temp/researchgate_trial/`. Script phân biệt DOI đã thử với DOI chưa thử vì host bị chặn; HTTP 403 khiến dừng host. Lượt thử ngày 06/12/2026: một truy vấn nhận 403, 124 DOI còn lại chưa thử, không tải được PDF; chưa đo được độ phủ VoR. Bộ nhận diện nhãn được kiểm tra bằng HTML/PDF giả lập, chưa xác minh trên trang ResearchGate truy cập được trong môi trường này.

ResearchGate là provider lấy toàn văn cho DOI từ Crossref, không phải nguồn discovery độc lập: dùng `--source crossref` khi muốn crawl journal. Điều kiện chỉ nhận VoR áp dụng cho ResearchGate; PDF Sci-Hub vẫn giữ phiên bản `unknown`, không được nâng nhãn VoR theo cấu hình mới.

### Kiểm tra nhanh 10 URL nhà xuất bản

Script chỉ đọc `scripts/check_publisher_access.py` chọn 10 DOI journal khác nhau từ manifest theo topic, lấy URL nhà xuất bản trực tiếp từ Crossref và gửi request GET kiểm tra. Nó không tải/lưu bài vào raw và không thay đổi manifest. Robots.txt được kiểm tra trước trang bài; nếu robots.txt không đọc được, script dừng URL đó thay vì thử vượt qua. Kết quả phân biệt `http_403` ở trang bài, `robots_http_406` hoặc `robots_access_challenge` ở robots.txt, `access_challenge` và các lỗi khác.

```bash
source ../.venv/bin/activate
python scripts/check_publisher_access.py --topic mmi_coupler
# Có thể thử topic khác hoặc tự cung cấp đúng 10 URL thuộc domain publisher cho phép:
python scripts/check_publisher_access.py --topic eda_automation
python scripts/check_publisher_access.py --help
```

Mặc định script cần ít nhất 10 DOI journal thuộc whitelist trong `data/metadata/documents.jsonl`; nếu topic chưa đủ, dùng `--limit N` (1–50) hoặc lặp `--url URL` đúng số lần `--limit`. `--url` kiểm tra URL trực tiếp, bỏ qua bước Crossref. Thời gian chờ mỗi request mặc định 10 giây; đổi bằng `--timeout`, `--interval` khi cần. Mẫu được chọn theo vòng giữa các journal có trong manifest, không đại diện cho tất cả journal hoặc cả topic. HTTP 406 hoặc HTTP 302 dẫn tới trang xác minh ở `robots.txt` không phải HTTP 403 của bài báo. Script báo `robots_access_challenge` khi robots.txt chuyển tới `validate.perfdrive.com` và không theo chuyển hướng đó.

Để kiểm tra **mọi DOI journal đã ghi trong manifest trên tất cả topic**, các URL Ansys trong config/manifest và sách đang bật (URL trùng chỉ kiểm tra một lần), chạy:

```bash
python scripts/check_publisher_access.py --all-topics --all-urls --interval 2 | tee publisher-access-all.log
```

Lệnh này chỉ đọc và có thể mất thời gian: mỗi DOI cần một lần tra URL Crossref và một hoặc nhiều request tới publisher/robots.txt. Nó chỉ bao phủ URL đã biết trong manifest hoặc config, không tự tìm DOI/trang con mới. Với dữ liệu hiện tại: 41 DOI journal, 2 seed Ansys và 1 PDF sách BYU. Kết quả `robots_access_challenge` nghĩa là trang robots.txt đã chuyển sang trang xác minh nên script không gọi trang bài.

### Thu thập tài liệu PyLumerical

Nguồn `pylumerical` lấy hướng dẫn và ví dụ từ tài liệu chính thức PyLumerical cho topic `eda_automation`. Crawler đọc các URL seed và theo liên kết HTML trong phạm vi cấu hình của bản stable. Cài dependency mới nếu venv chưa có Protego.

```bash
python -m pip install 'protego>=0.7.0'
python scripts/collect_data.py --source pylumerical --topic eda_automation --dry-run
```

Bỏ `--dry-run` để lưu kết quả.

### Solver MIT Meep / MPB qua Tailscale

Mac gửi job tới FastAPI trên PC Windows; Meep và MPB chạy trong WSL2 của PC. Trong `.env` của Mac, đặt `EDA_SERVER_URL` theo IP Tailscale và cổng **hiện tại** của PC (ví dụ `http://100.110.246.71:8002`), và đặt `EDA_API_TOKEN` giống token của server nếu bật xác thực. Không cần cài Meep trên Mac. Trên PC, khởi động lại server sau khi cập nhật các workflow Meep; kiểm tra `health` có `meep_ready: true` và `workflows` có cả `meep_mmi_2x2` trước khi gửi job.

```bash
source ../.venv/bin/activate
python -m pip install -e .
python scripts/run_solver.py health
python scripts/run_solver.py workflows
python scripts/run_solver.py meep-mode --width-nm 500 --height-nm 220 --wavelength-um 1.55
python scripts/run_solver.py meep-fdtd --length-um 12 --width-nm 500
python scripts/run_solver.py meep-mmi --length-um 14.5 --width-um 3 --offset-um 0.75
python scripts/run_solver.py meep-mmi-2x2 --length-um 22 --width-um 4 --wg-width-nm 500 --input-offset-um 0.7 --output-offset-um 0.7 --port-length-um 3 --wl-min 1.50 --wl-max 1.60 --num-wavelengths 7 --resolution 20 --pml-um 1.0
```

`meep-mode` gọi MPB để tìm mode; `meep-fdtd` tính truyền qua waveguide 2D; `meep-mmi` tính MMI 1×2 2D; `meep-mmi-2x2` kích độc lập hai đầu vào của MMI 2×2 và trả về bốn phổ công suất `T31`, `T41`, `T32`, `T42`. Mặc định workflow 2×2 còn tính ma trận truyền phức **thuận** `[[S31,S32],[S41,S42]]`; dùng `--no-s-matrix` nếu chỉ muốn phổ công suất. Đây không phải toàn bộ S-matrix bốn cổng. Các ví dụ FDTD dùng `core_index=2.85` như chiết suất hiệu dụng **giả định**, không phải giá trị vật liệu Si khối; mô hình 2D cần kiểm chứng hội tụ và đối chiếu 3D cho thiết kế cuối. CLI gửi `POST /api/v1/jobs`, poll trạng thái và tải artifact JSON/PNG vào `data/processed/simulations/YYYYMMDD-HHMMSS_<loại>_<ID-ngắn>/` theo giờ Việt Nam, ví dụ `20261211-142749_meep-mmi-2x2_d80fa70f/`. File `job.json` trong đó giữ ID đầy đủ, tên workflow và thời gian server tạo job. Các thư mục cũ khác không bị đổi tên hàng loạt. Thêm `--no-download` nếu chỉ cần kết quả JSON trả về từ server. Job `failed` hoặc server chưa có `meep_ready` khiến CLI thoát với mã lỗi khác 0.

Trong `scripts/chat.py`, `/sim-health`, `/sim-mode`, `/sim-wg`, `/sim-mmi`, `/sim-mmi-2x2` gọi server Meep/MPB. RAG API có `/eda/health`, `/eda/simulate`, `/eda/jobs/{job_id}`; `/eda/simulate` chấp nhận bốn workflow `meep_*`. Orchestrator `src/rag/orchestration/` dùng LangChain cho tool tri thức và LangGraph cho vòng thiết kế MMI 2×2. Các lệnh CLI cũ `mode` và `waveguide` cho Lumerical vẫn còn để tương thích, và sẽ cần license Lumerical hợp lệ.

Nếu `health` timeout, kiểm tra server, IP Tailscale và cổng trên PC. Ví dụ khởi động từ thư mục `lumerical-automation` trên Windows: `python scripts/run_server.py --host tailscale --port 8002`. Nếu `health` trả về nhưng `meep_ready` thiếu hoặc sai, server PC vẫn chạy bản cũ hoặc WSL2/Meep chưa sẵn sàng; kiểm tra lại sau khi khởi động bản server mới.

Vòng thiết kế MMI đã tích hợp Bayesian Optimization (BoTorch), dùng chung runner cho CLI và Chainlit. Xem [báo cáo và hướng dẫn chạy BO](weekly-report/2026-12-23-bayesian-orchestrator/README.md).

Bản full metrics + Qwen ngày 24/12/2026: [hướng dẫn hiện tại](weekly-report/2026-12-24-full-orchestrator/RUNBOOK.md).



# Module B — PatchCore → Region Extraction → ResNet50

Scaffold độc lập cho nhánh **wafer surface defect inspection**:
1. PatchCore-style anomaly detector học memory bank từ ảnh wafer **normal**.
2. OpenCV tách connected components từ anomaly heatmap.
3. ResNet50 phân loại từng crop defect; confidence thấp trả về `unknown`.
4. FastAPI cung cấp endpoint inference.

> Ghi chú: phần `PatchCoreEngine` là triển khai PatchCore-style tối giản bằng ResNet18 pretrained + nearest-neighbor memory bank để scaffold có thể chạy độc lập, không phải implementation chính thức của Anomalib. Có thể thay adapter này bằng Anomalib PatchCore sau khi chốt version/deployment target.

## 1. Cài đặt

Từ thư mục repo chính:

```bash
pip install -e ".[vision]"
```

Nếu chưa có extra `vision`, cài các dependencies trong `PATCH_pyproject.toml.txt`.
Cài PyTorch/torchvision đúng CUDA runtime từ trang hướng dẫn chính thức của PyTorch.

Kiểm tra thiết bị:

```bash
python scripts/wafer/check_device.py
```

## 2. Chuẩn bị dữ liệu

```text
data/wafer_surface/
├── normal/
│   ├── train/
│   │   ├── wafer_001.png
│   │   └── ...
│   └── validation/             # optional: normal + defect để chọn threshold
└── classification/
    ├── train/
    │   ├── scratch/
    │   ├── crack/
    │   ├── particle/
    │   └── stain/
    └── val/
        ├── scratch/
        ├── crack/
        ├── particle/
        └── stain/
```

- `normal/train`: chỉ ảnh bề mặt bình thường, dùng xây memory bank.
- `classification/train` và `val`: crop defect đã được chuyên gia gán nhãn. Crop cần có vùng lỗi và một ít ngữ cảnh.
- Không dùng ảnh MVTec để kết luận model đã học được defect wafer; chỉ dùng để thử nghiệm pipeline.

## 3. Train

```bash
python scripts/wafer/build_patchcore_bank.py \
  --normal-dir data/wafer_surface/normal/train \
  --output models/wafer/patchcore_memory.pt

python scripts/wafer/train_resnet50.py \
  --train-dir data/wafer_surface/classification/train \
  --val-dir data/wafer_surface/classification/val \
  --output models/wafer/resnet50_defects.pt
```

ResNet50 dùng ImageNet pretrained để khởi tạo, sau đó fine-tune trên crop defect wafer. Không sử dụng checkpoint ImageNet như một defect classifier đã hoàn chỉnh.

## 4. Chạy API

```bash
cp PATCH_env.example.txt .env
# cập nhật đường dẫn model trong .env nếu cần
uvicorn rag.api.main:app --reload
```

Áp dụng patch `PATCH_main.py.txt` để include router trong FastAPI app hiện có. Kiểm tra đúng tên biến `app` và import path trong repo trước khi ghép.

Endpoints:
- `GET /wafer/health`
- `POST /wafer/surface/predict` — multipart `file`

## 5. Diễn giải kết quả

Mỗi region có:
- `bbox`: `[x1, y1, x2, y2]` theo pixel ảnh gốc.
- `anomaly_score`: điểm bất thường PatchCore-style.
- `defect_type`: class dự đoán hoặc `unknown`.
- `classification_confidence`: confidence của ResNet50.

`anomaly_threshold` và `classification_confidence_threshold` phải được hiệu chỉnh trên validation set của chính quy trình chụp ảnh. Không dùng ngưỡng mặc định trong scaffold như ngưỡng sản xuất.

## 6. Hạn chế / checklist trước production

- Triển khai memory bank hiện tại dùng `torch.cdist`; phù hợp prototype, có thể tốn RAM/VRAM khi memory bank lớn. Cần coreset sampling và/hoặc FAISS cho quy mô lớn.
- Threshold anomaly cần calibration theo camera, ánh sáng, magnification và loại wafer.
- Region extraction dựa connected components; cần tinh chỉnh morphology/min-area theo kích thước defect.
- ResNet50 chỉ phân loại các class có trong `classes` của checkpoint. Class mới/unknown cần human review.
- Bổ sung đánh giá image-level AUROC, pixel-level AUROC/AUPRO, classification macro-F1, confusion matrix, latency và false-negative rate.
- Không để model tự động kết luận wafer đạt chất lượng nếu confidence/coverage chưa được validation.
