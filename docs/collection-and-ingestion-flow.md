# Luồng thu thập tài liệu và đưa vào RAG

Tài liệu này mô tả luồng theo code hiện tại của project, từ lúc tìm bài báo/tài liệu đến lúc các chunk được truy xuất để trả lời câu hỏi. Điểm quan trọng: abstract-only hiện được phép vào RAG nếu `review_status` là `accepted`; hệ thống gắn tag riêng để nhận biết đó là abstract, không phải toàn văn.

## Sơ đồ tổng quan

```mermaid
flowchart TD
    A["Tìm ứng viên từ Crossref hoặc nguồn tài liệu"] --> B{"Qua lọc cơ bản?\nLoại tài liệu, tiêu đề, topic, năm"}
    B -- "Không" --> X["Bỏ qua"]
    B -- "Có" --> C["Với Crossref: thử lấy nội dung từ publisher\nTheo domain, robots.txt và bằng chứng truy cập"]
    C --> D{"Lấy được toàn văn?"}
    D -- "Có" --> E["Lưu PDF/HTML toàn văn"]
    D -- "Không" --> F{"Có abstract?"}
    F -- "Không" --> X
    F -- "Có" --> G["Lưu HTML chỉ chứa abstract"]
    E --> H["Chấm điểm chọn tài liệu\nNgưỡng thường là 55"]
    G --> H
    H --> I{"Đủ điểm?"}
    I -- "Không" --> X
    I -- "Có" --> J["Gán accepted; lưu cảnh báo trong validation_reasons"]
    J --> K{"Đủ điều kiện ingestion?"}
    K -- "Không" --> Y["Bỏ qua ingestion"]
    K -- "Có" --> L["Trích xuất văn bản → Markdown trong bộ nhớ"]
    L --> M["Chia chunk → tạo embedding"]
    M --> N["Lưu nội dung trong PostgreSQL\nLưu vector trong Qdrant"]
    N --> O["Query: filter → hybrid search → rerank → trả lời"]
```

## 1. Khởi chạy crawler và tìm ứng viên

`python scripts/collect_data.py --topic mmi_coupler` tạo `Collector` và gọi `Collector.run()` trong `src/collection/pipeline.py`.

Crawler đọc topics và sources từ `configs/collection/`. Với Crossref, `SearchMixin._discover_crossref()` trong `src/collection/search.py` truy vấn các journal cấu hình sẵn, xác minh ISSN trả về và tạo record gồm title, abstract, DOI, publisher, năm, citation count, link và thông tin license.

Với topic `mmi_coupler`, cấu hình trong `configs/collection/topics/mmi_coupler.yaml` gồm:

- Core terms: `multimode interference`, `MMI coupler`, `MMI splitter`.
- Context terms: `self imaging`, `beat length`, `split ratio`, `excess loss`, `bandwidth`.
- Exclude terms: `multimodal machine learning`, `microwave MMI`.

## 2. Lọc cơ bản và chấm điểm chọn

`valid_record()` trong `src/collection/relevance_filter.py` loại record khi loại tài liệu không được cấu hình, thiếu title, thiếu cả abstract lẫn body, không có core term trong title/abstract/body, hoặc năm nằm ngoài giới hạn cấu hình (nếu có).

Sau đó `score_record()` trong `src/collection/quality_scorer.py` tính điểm tổng thể dựa trên topic relevance, source authority, technical depth, citation signal và recency. Ngưỡng chọn hiện tại là 55 theo `configs/collection/scoring.yaml` (sách dùng ngưỡng chọn riêng trong `constraints.yaml`). Điểm này khác với `abstract_relevance_score` ở bước sau.

## 3. Thử lấy toàn văn hoặc tạo bản abstract-only

Với record Crossref, `Collector.run()` gọi `PublisherMixin._prepare_publisher_record()` trong `src/collection/publisher.py`.

Hàm thử trang publisher/DOI trên các domain được cấu hình và tuân thủ chính sách tải. Link TDM một mình không được xem là bằng chứng cho phép lấy toàn văn. Nếu lấy được nội dung toàn văn hợp lệ, record có `content_scope: full_text` và `access_status: full_text_retrieved`.

Nếu không lấy được toàn văn nhưng có abstract, `_set_html()` tạo file HTML có nhãn `Abstract only — not full text`, đặt `content_scope: abstract_only` và `document_version: abstract`. `access_status` có thể là:

- `full_text_retrieved`: đã lấy được toàn văn.
- `open_access_evidence_unavailable`: có bằng chứng OA nhưng chưa lấy được file.
- `unknown`: chưa xác định được trạng thái truy cập; không có nghĩa là đã kết luận bài bị paywall.

Nếu publisher cung cấp abstract còn Crossref không có, một số trang publisher có thể được dùng để bổ sung abstract trong `_read_publisher_page()`.

## 4. Đánh giá mức liên quan của abstract và đề xuất

`Collector.run()` gọi `assess_abstract()` trong `src/collection/abstract_screening.py` cho record Crossref. Hàm chỉ đo độ liên quan chủ đề của abstract, không tự xác nhận publisher uy tín.

Cách tính hiện tại:

1. Cộng 70 điểm nếu abstract có ít nhất một core term.
2. Cộng tối đa 30 điểm theo tỷ lệ context terms khớp.
3. Trừ 35 điểm nếu có ít nhất một exclude term.
4. So với ngưỡng `seek_full_text_threshold: 45` trong `configs/collection/scoring.yaml`.

Manifest ghi `abstract_relevance_score`, `abstract_relevance_band`, `abstract_relevance_reasons`, `acquisition_recommendation`, `acquisition_recommendation_reason` và `access_status`.

Các recommendation chính:

- `already_retrieved`: record đã có toàn văn.
- `seek_legal_access`: abstract đạt ngưỡng, record là bài journal từ Crossref, journal được allowlist và có DOI; đề xuất tìm bản toàn văn bằng con đường hợp pháp.
- `skip`: điểm thấp hoặc không đủ điều kiện áp dụng đề xuất tự động.
- `not_assessable`: không có abstract để chấm.

Đề xuất `seek_legal_access` không tự tải qua paywall và không thay thế kiểm tra quyền truy cập.

## 5. Gán `review_status` và lưu manifest

Sau khi record qua lọc cơ bản và đạt điểm chọn, `validate_automatically()` trong `src/collection/auto_validation.py` gán trạng thái và lý do. Trong code hiện tại, record bị đánh dấu retracted bị `rejected`; các record khác trả `accepted`, đồng thời giữ cảnh báo trong `validation_reasons`, chẳng hạn:

- `full text unavailable`
- `published research or review article type was not verified`
- `publisher is not in the trusted publisher allowlist`
- `score below automatic acceptance threshold`

Điều đó có nghĩa `accepted` hiện không đảm bảo mọi cảnh báo đã được giải quyết. Nó là điều kiện để record được xét tiếp ở ingestion. `review_status`, `validation_reasons` và các metadata khác được ghi vào manifest `data/metadata/documents.jsonl` khi chạy thật. `--dry-run` không ghi file/manifest.

## 6. Điều kiện ingestion

`ingest_collection()` trong `src/ingestion/collection.py` chọn bản ghi mới nhất theo identity và topic, sau đó áp dụng các điều kiện:

- Phải có `review_status: accepted` và `file_path`.
- Bỏ preprint, `sample_excerpt` và `metadata_only`.
- Bỏ sách nếu `rights_status` chưa là `approved`.
- `abstract_only` **không bị loại**.

Với abstract-only, ingestion thêm tag `content_scope:abstract_only`. Tag lưu nguồn gốc nội dung trong metadata nhưng không tự loại abstract khỏi tìm kiếm mặc định. Muốn loại chúng trong một truy vấn cần dùng filter theo tag.

## 7. Parser, Markdown trung gian và chunking

`Ingestor.ingest_file()` trong `src/rag/ingestion/pipeline.py` đọc file, tính SHA-256 để bỏ qua file đã nạp và gọi `parse_file()` trong `src/rag/ingestion/parsers.py`.

Với PDF/HTML, parser thử Docling trước, rồi fallback Unstructured và Tika. Docling xuất kết quả thành Markdown trong bộ nhớ. Không cần tạo file `.md` trung gian.

`chunk_text()` trong `src/rag/ingestion/chunker.py` chạy `MarkdownNodeParser` để tách theo heading, rồi `SentenceSplitter` để chia đoạn dài. Sau đó encoder tạo vector dense/sparse; nội dung chunks và metadata được lưu trong PostgreSQL, vector được lưu trong Qdrant.

## 8. Truy vấn RAG

`Funnel.search()` trong `src/rag/retrieval/funnel.py` thực hiện:

1. Filter tài liệu theo metadata nếu có filter.
2. Hybrid search trong Qdrant trên tập tài liệu phù hợp.
3. Lấy text chunk từ PostgreSQL.
4. Dùng reranker để xếp hạng lại và trả các chunk tốt nhất cho bước generation.

Vì abstract-only được ingestion và không mặc định bị filter bỏ, RAG có thể dùng abstract khi trả lời. Câu trả lời khi ấy chỉ dựa vào tóm tắt, không phải toàn văn.

## Ví dụ: bài về MMI coupler

Giả sử abstract có nội dung:

> We design an MMI coupler for silicon photonics. Self imaging depends on beat length and bandwidth.

Theo `mmi_coupler.yaml`:

- `MMI coupler` khớp một core term: 70 điểm.
- `self imaging`, `beat length`, `bandwidth` khớp 3/5 context terms: 18 điểm.
- Không có exclude term: không trừ điểm.

`abstract_relevance_score` = 70 + 18 = **88/100**. Vì 88 ≥ 45, nếu bài chưa có toàn văn, journal được allowlist và bài có DOI, recommendation là `seek_legal_access`.

Riêng `score_record()` vẫn tính điểm chọn tổng thể. Giả sử record qua lọc chủ đề và đạt ngưỡng chọn 55: crawler lưu abstract HTML và đặt `review_status: accepted`. Validation có thể ghi `full text unavailable` trong `validation_reasons`; cảnh báo này hiện không ngăn trạng thái accepted.

Khi chạy `python scripts/ingest.py --collection --topic mmi_coupler`, manifest record được phép ingestion. File HTML được parser trích xuất, chuyển thành Markdown trong bộ nhớ, chia chunk và gắn tag `content_scope:abstract_only`. Khi truy vấn về self imaging hoặc beat length, chunk từ abstract có thể được tìm thấy; nội dung trả lời chỉ phản ánh phần abstract.

## Lệnh thường dùng

```bash
python scripts/collect_data.py --topic mmi_coupler --dry-run
python scripts/collect_data.py --topic mmi_coupler
python scripts/ingest.py --collection --topic mmi_coupler
python scripts/query.py 'What determines beat length in an MMI coupler?' --collection --topic mmi_coupler
```

`--dry-run` vẫn gửi request và xử lý dữ liệu trong bộ nhớ nhưng không ghi file/manifest.
