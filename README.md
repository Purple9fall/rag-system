# RAG System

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
│   └── evaluate_rag.py       # đánh giá retrieval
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

**Chính sách journal hiện tại.** Crossref tìm và kiểm tra ISSN theo 16 journal trong `configs/collection/sources.yaml`, gồm Nature Photonics (ISSN 1749-4885 / 1749-4893) và Photonic Sensors (ISSN 1674-9251 / 2190-7439), được xuất bản trên SciOpen. Light: Science & Applications dùng ISSN 2047-7538. Bản ghi vượt qua bộ lọc và điểm chọn được đánh giá tự động; toàn văn của bài journal chỉ được chấp nhận vào ingestion khi manifest có giấy phép CC BY 4.0 hoặc CC0 được nhận diện. Các link toàn văn bổ sung do Crossref cung cấp phải ghi `content-version: vor`. Nguồn kỹ thuật có chính sách riêng. GDSFactory áp dụng cho `eda_automation` và `mmi_geometry`, còn hướng dẫn SciPy áp dụng cho `optimization_algorithms`.

**Bài cũ và độ mới.** Không có giới hạn năm cứng trong `constraints.yaml` (`published_from_year` và `published_through_year` đều là `null`). Trong `scoring.yaml`, bài xuất bản trong vòng 15 năm được 10/10 điểm độ mới; bài cũ hơn được 5/10, thiếu năm được 0. Ngưỡng chọn vẫn là 55/100. Crossref dùng `discovery_year_split` trong `sources.yaml` để dành khoảng 70% số dòng yêu cầu cho nhóm cũ, 30% cho nhóm gần đây, làm tròn theo từng journal. Với năm chạy 2026 và `recent_years: 4`, hai nhóm là đến hết 2022 và từ 2023 trở đi. Mốc năm tự dịch chuyển theo năm chạy. Mỗi journal/query có hai request thay vì một, tổng số dòng yêu cầu giữ nguyên; nếu chỉ có ngân sách một dòng thì không chia nhóm. Đây là phân bổ tìm kiếm, không bảo đảm tỷ lệ trong kết quả cuối hoặc khả năng lấy toàn văn. Giữ nguyên điều kiện journal, DOI, liên quan chủ đề và phiên bản tài liệu. Đặt `discovery_year_split.enabled: false` để quay về một request không chia năm.

Crawler ưu tiên toàn văn từ domain nhà xuất bản được allowlist, kiểm tra robots.txt và bằng chứng giấy phép. SciOpen được thêm làm publisher host cho Photonic Sensors. Nếu không lấy được toàn văn, hệ thống lưu abstract có nhãn **Abstract only**. ResearchGate và Sci-Hub hiện tắt trong cấu hình; nguồn phụ không được xem là nguồn toàn văn có quyền tái sử dụng đã xác minh. ChinaXiv là kho preprint, CAS IR Grid là kho bản lưu có quyền khác nhau theo từng item, còn NSTL giới hạn bản toàn văn được cấp theo điều khoản cá nhân; ba nguồn này không được bulk-ingest trong collector hiện tại.

Chỉ giấy phép CC BY 4.0 hoặc CC0 được nhận diện tự động là quyền tái sử dụng cho toàn văn bài journal. Nếu không nhận diện được giấy phép, crawler không ghi PDF/HTML toàn văn vào raw: nó lưu abstract với `content_scope: abstract_only` nếu có, nếu không thì bỏ qua file. Bước ingestion cũng chặn full-text không có giấy phép này kể cả khi manifest cũ còn ghi `accepted`. Lưu PDF miễn phí hoặc có nhãn open access tự nó chưa đủ để khẳng định quyền lưu và xử lý nội dung trong corpus.

Abstract được lưu với `content_scope: abstract_only`. Ingestion gắn scope rõ cho cả abstract và full text (`content_scope:abstract_only` / `content_scope:full_text`) và lưu title, DOI, URL nguồn trong PostgreSQL để citation truy ngược được. Abstract có thể được loại khỏi truy vấn kỹ thuật bằng `--content-scope full_text`. Nếu không có abstract/body thì ứng viên không vượt qua điều kiện hiện tại. Policy acquisition hiện tại là publisher-only; để thử lại các abstract đã lưu, dùng `--refresh-abstracts`.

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

`ingest.py --collection` nạp bản ghi có `review_status: accepted` và `file_path` trong manifest, gồm cả `abstract_only`. Abstract và toàn văn được gắn scope riêng; citation kèm title, DOI/URL, scope và chunk để kiểm tra nguồn. Các tag truyền cùng lúc được hiểu là phải khớp tất cả, do đó `--collection --topic ...` không rơi sang topic khác. Ví dụ chỉ truy vấn toàn văn: `python scripts/query.py "What is an MMI coupler?" --collection --topic mmi_coupler --content-scope full_text`. Sách chưa có `rights_status: approved`, preprint và bản ghi không hợp lệ cho ingestion vẫn bị bỏ qua và đếm ở `not_accepted`. PDF/HTML được parser trích xuất trực tiếp; nội dung trích xuất chuyển thành Markdown trong bộ nhớ trước khi chunking, không cần bước chuyển file sang `.md`. Bỏ `--topic` để nạp tất cả topic. Lịch trong `settings.yaml` chưa được nối với scheduler; các lệnh crawl hiện chạy thủ công.

Sau khi cập nhật code, chạy `python scripts/init_db.py` để thêm các cột metadata vào PostgreSQL. Muốn áp dụng title/DOI/content scope cho tài liệu đã ingest trước đây, chạy `python scripts/ingest.py --collection --force`; thao tác này sẽ parse và tạo embedding lại các tài liệu hợp lệ trong manifest.

#### Đánh giá citation

Citation trong câu trả lời được đối chiếu cấu trúc với các chunk đã truy xuất; kết quả in kèm danh mục `[n]` có title, DOI/URL, content scope và chunk. Độ đúng về mặt ý nghĩa vẫn cần người đánh giá gán nhãn: mỗi citation có hỗ trợ nhận định không, và phạm vi abstract/full text có phù hợp không. Lưu các nhãn JSONL theo cấu trúc sau rồi chạy `python scripts/evaluate_citations.py data/evaluation/citation_annotations.jsonl`:

```json
{"question_id":"q01","claims":[{"text":"...","requires_citation":true,"citations":[{"source_id":"doi:10.x/example","supports_claim":true,"scope_appropriate":true}]}]}
```

Script tổng hợp citation precision, tỷ lệ nhận định có citation, tỷ lệ nhận định có bằng chứng hỗ trợ và độ phù hợp của content scope. Chưa có bộ câu hỏi/nhãn chuẩn trong repo nên không ghi sẵn điểm đánh giá; cần gán nhãn trên cùng một bộ benchmark trước và sau thay đổi để so sánh.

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

`--refresh-abstracts` thử lại publisher để nâng cấp các abstract đã lưu; crawler không gọi ResearchGate hoặc Sci-Hub theo cấu hình hiện tại. Không dùng cờ này khi chỉ muốn đọc lại kết quả đã có. Trong JSON kết quả, `abstract_saved` và `full_text_saved` đếm file mới của hai loại; `downloaded` vẫn bao gồm cả abstract HTML. `failed` không tính lỗi truy cập publisher đã xử lý bằng cách lưu abstract; xem `retrieval_errors` trong metadata. `discovered` đếm DOI khác nhau trong mỗi topic/source; giới hạn `max_records_per_topic_per_source` được chia giữa các truy vấn topic. Mức hiện tại là 280 với allowlist 16 journal.

### Crawl lại với Nature Photonics và Photonic Sensors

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

Hai fallback ResearchGate và Sci-Hub đang tắt. Crawler chỉ tìm bài trong allowlist, truy cập các trang nhà xuất bản được cấu hình, và chỉ cho phép ingestion toàn văn bài journal khi có giấy phép CC BY 4.0 hoặc CC0 nhận diện được.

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
