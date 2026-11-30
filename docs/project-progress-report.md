# Báo cáo tiến độ project RAG cho Photonic IC

Tài liệu này tổng hợp các hạng mục đã triển khai trong project.

| Hạng mục | Nội dung đã triển khai |
|---|---|
| Thu thập tài liệu | Crawler tìm tài liệu theo topic; với Crossref, kiểm tra loại bài và ISSN của journal cấu hình. |
| Lọc và chấm điểm | Lọc theo loại tài liệu, nội dung liên quan topic và điều kiện cấu hình; chấm điểm relevance, source authority, độ sâu kỹ thuật, citation và recency. |
| Lấy nội dung publisher | Thử lấy toàn văn theo domain, robots.txt và thông tin giấy phép; nếu không lấy được toàn văn thì lưu abstract khi có. |
| Abstract screening | Tính điểm liên quan abstract, lưu term khớp và đề xuất tìm bản toàn văn hợp pháp cho bài phù hợp. |
| Validation tự động | Gán trạng thái và lưu các cảnh báo/lý do validation vào metadata. |
| Lưu file và metadata | Lưu tài liệu theo topic và ghi metadata vào collection manifest. |
| Ingestion | Đọc PDF/HTML, trích xuất nội dung, chia chunk, tạo embedding; gắn tag riêng cho nội dung abstract-only. |
| Lưu trữ cho RAG | PostgreSQL lưu metadata và nội dung chunk; Qdrant lưu vector. |
| Retrieval | Tìm kiếm theo luồng filter, hybrid search và rerank. |
| Generation | Gửi câu hỏi và các chunk retrieval tới LLM để tạo câu trả lời có trích dẫn nguồn. |
| Tài liệu hướng dẫn | Cập nhật README và bổ sung tài liệu mô tả luồng crawl, validation, ingestion, chunking và retrieval. |

## Luồng xử lý tổng thể

```text
Crawl → chọn/lưu tài liệu → ingest → retrieval → generation
```
