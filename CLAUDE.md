# CLAUDE.md

Hướng dẫn cho Claude khi làm việc trong repo `rag-system`. Trả lời người dùng bằng tiếng Việt.

## Quy tắc đọc file (bắt buộc)

- Không mở file model và dữ liệu nặng: `.pt`, `.pth`, `.ckpt`, `.bin`, `.safetensors`, `.gguf`, `.onnx`, `.pkl`, `.h5`, index vector, file nén.
- Không đọc nội dung trong `models/`, `data/`, `outputs/`.
- Khi tìm kiếm, loại trừ các thư mục trên. File trên 1 MB thì hỏi trước.
- Không mở hay in `.env`. Xem `.env.example` để biết tên biến.

## Tổng quan

RAG hỗ trợ nghiên cứu và thiết kế mạch quang tử tích hợp (PIC), trọng tâm là bộ ghép MMI 2×2. Có thêm module phát hiện lỗi bề mặt wafer, còn ở dạng thử nghiệm.

## Kiến trúc

| Đường dẫn | Vai trò |
|---|---|
| `src/collection/`, `configs/collection/` | Crawler, lọc và chấm điểm tài liệu |
| `src/ingestion/`, `src/rag/ingestion/` | Đọc file (Docling → Unstructured → Tika), chia đoạn (LlamaIndex) |
| `src/rag/storage/` | PostgreSQL (metadata, nội dung), Qdrant (vector dense + sparse) |
| `src/rag/retrieval/` | Phễu: lọc metadata → tìm kiếm lai (RRF) → rerank |
| `src/rag/generation/`, `src/rag/api/` | Trả lời có trích dẫn, FastAPI |
| `src/rag/orchestration/` | LangChain/LangGraph: agent tri thức, vòng thiết kế MMI, 4 agent |
| `src/rag/integrations/` | Gọi server mô phỏng Meep/Lumerical từ xa |
| `src/rag/wafer/`, `scripts/wafer/` | PatchCore → cắt vùng lỗi → ResNet50 |
| `scripts/` | Điểm chạy: CLI và Chainlit |

`src/rag/lc/` có vẻ là bản cũ trùng với `orchestration/` (suy đoán). Code mới viết vào `orchestration/`.

## Cài đặt

Cần Python 3.10+, Docker, Java (cho Tika).

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,lc,bo,ui]"
cp .env.example .env                                # tự điền cấu hình và key
docker compose up -d
python scripts/init_db.py
```

Module wafer cần thêm các gói liệt kê trong `PATCH_pyproject.toml.txt`.

## Chạy

```bash
# Nạp tài liệu và hỏi đáp
python scripts/ingest.py --collection --topic pic_fundamentals
python scripts/query.py "What is an optical waveguide mode?" --collection --topic pic_fundamentals

# Thu thập tài liệu (cần biến CRAWLER_CONTACT_EMAIL; --dry-run vẫn truy cập mạng)
python scripts/collect_data.py --topic pic_fundamentals --dry-run

# Thiết kế MMI (cần LLM để đọc yêu cầu, sẽ hỏi xác nhận trước khi chạy)
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm" --backend synthetic --no-retrieval

# API và giao diện
uvicorn rag.api.main:app --reload
PYTHONPATH=src chainlit run scripts/chainlit_app.py
```

- `--controller agents` là mặc định (4 agent); `--controller bo` là vòng cố định với tối ưu Bayes.
- `--backend synthetic` là số liệu giả để thử luồng, không dùng làm kết quả thiết kế.
- `--backend meep` cần server mô phỏng; kiểm tra bằng `python scripts/run_solver.py health`.

## Test

```bash
pytest
```

Khi sửa lỗi, chỉ chạy lại các test đã lỗi: `pytest --lf`.

## Lỗi đã biết (tại commit `a7c0d92`)

- `tests/test_lc_design_graph.py`, `test_lc_eda.py`, `test_lc_retriever_tools.py` còn dấu merge `>>>>>>>`, bị lỗi cú pháp.
- Module wafer chưa dùng được qua API: router chưa gắn trong `src/rag/api/main.py`, `pyproject.toml` thiếu extra `vision`, đường dẫn mặc định của ResNet50 không khớp file trong repo (đặt `WAFER_RESNET50_CHECKPOINT`).
- README có đoạn cũ. Ưu tiên tin code và `docs/langchain-agent.md`.

## Lưu ý khi sửa code

- Không commit model, ảnh kết quả, file `.orig`, `.swp`, `*_BACKUP_*`, log.
- Không đưa key, token hay địa chỉ máy chủ vào code và tài liệu (repo đang public).
- Kết quả mô phỏng 2D chưa phải kiểm chứng vật lý; không tuyên bố thiết kế đã đạt nếu chưa xác minh.
- Hỏi trước khi gửi job mô phỏng thật hoặc ghi vào database cloud.
