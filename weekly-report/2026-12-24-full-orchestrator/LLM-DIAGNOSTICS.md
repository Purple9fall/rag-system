# Khoanh vùng Qwen/AnythingLLM chậm hoặc timeout

Chưa đủ dữ liệu để kết luận nguyên nhân gốc. API metadata/model phản hồi không chứng minh inference đang chạy tốt. Script mới đo từng giai đoạn, không in key, prompt hay thinking và không tự retry.

```bash
python scripts/check_llm.py --workspace-info
python scripts/diagnose_llm.py --chat --read-timeout 60
```

Lệnh đầu kiểm tra định tuyến workspace. Lệnh sau gửi một prompt rất ngắn và in thời điểm nhận headers, SSE event đầu, token đầu; kết quả JSON mặc định ở `data/processed/llm-diagnostic.json`. Chạy một lần, tránh gửi liên tục khi host còn request tồn đọng.

| Quan sát | Khoanh vùng tiếp |
|---|---|
| `/models` cũng lỗi/timeout | URL, Tailscale, TLS/proxy, server/API key |
| Chat trả 401/403/404 | Auth/quyền/đường dẫn, chưa phải đánh giá tốc độ model |
| Gửi request rồi timeout trước headers | Gateway/routing hoặc upstream chưa trả headers; xem log server cùng thời điểm |
| HTTP 200 SSE nhưng chưa có event/token | Gateway đã chấp nhận; xem xử lý workspace, retrieval/embedding, queue và model inference |
| Có event nhưng không có token | Có thể là event rỗng/heartbeat; chưa chứng minh model bắt đầu sinh |
| Token đầu chậm, sau đó chạy nhanh | Queue, load model, prefill/context là các khả năng cần đo trên host |
| Nhiều token thinking, câu trả lời cuối chậm | Giới hạn/tắt thinking ở backend nếu backend hỗ trợ; đo lại |
| Token có đều rồi đứt stream | Lỗi provider, OOM, network hoặc giới hạn thời gian; đối chiếu log |

Read timeout là thời gian chờ dữ liệu mạng, không phải bảo đảm tổng thời gian request. Nếu server gửi heartbeat thì có thể chưa timeout dù chưa có token; probe có deadline 600 giây kiểm tra khi nhận dòng. Trace ghi thời gian TCP/TLS và gửi body khi có sự kiện của HTTPX, không ghi nội dung headers. EOF thiếu finish/DONE báo incomplete_stream.

## Thử A/B trên máy host của bạn

1. Chat một câu “Reply OK” ngay trên UI AnythingLLM, workspace `my-workspace`. Ghi thời gian, xem provider/model thật có nhận request không.
2. Trong giao diện hoặc công cụ native của model provider, gửi cùng câu trực tiếp tới Qwen, nếu provider có đường gọi trực tiếp. Nếu cũng chậm: kiểm tra load model, RAM/VRAM, GPU/CPU, hàng đợi, log inference, context và thinking.
3. Nếu model trực tiếp nhanh nhưng workspace chậm: thử một workspace trống cùng model, không tài liệu và chat mới. So sánh log retrieval/embedding, độ dài context và lịch sử trước khi model sinh token. Không xóa workspace/tài liệu đang dùng để làm phép thử.
4. Nếu UI workspace nhanh nhưng API OpenAI-compatible chậm: xem log route `/api/v1/openai/chat/completions`, proxy và xử lý SSE. Thử native workspace chat API theo Swagger của host để so sánh nếu cần.
5. Nếu cùng API gọi ngay trên host nhanh nhưng từ Mac chậm: so sánh đường Tailscale/proxy. Khi HTTP headers đã về nhanh, không quy toàn bộ lỗi cho kết nối Tailscale mà chưa có đo đạc tiếp.

Log hữu ích cần giữ: thời điểm request tới AnythingLLM, thời điểm gửi tới provider, thời điểm model load xong, bắt đầu/kết thúc prefill, token đầu, tokens/second và lỗi OOM/timeout. Không cần gửi API key hoặc nội dung tài liệu cá nhân.

## So sánh prompt ngắn với prompt JSON

Sau khi prompt ngắn đã hoạt động, thử yêu cầu JSON nhỏ:

```bash
python scripts/diagnose_llm.py --chat --read-timeout 60 --prompt 'Return JSON only: {"center_wavelength_um":1.55}' --output data/processed/llm-diagnostic-json.json
```

Nếu ngắn nhanh còn CTKT chậm, tăng dần độ dài/schema để đo ảnh hưởng prefill/thinking; không thay cả model, context và prompt trong cùng một phép so sánh.

## Phép đo live ngày 24/12/2026

Đã chạy một request ngắn 31 ký tự (“Reply with exactly one word: OK”) trên `my-workspace`:

- GET models: HTTP 200, 0.063 giây.
- POST chat: HTTP 200 + headers SSE sau 0.009 giây.
- Event/content đầu tiên: 1.633 giây.
- Hoàn tất bình thường (`finish_reason=stop`): 74.230 giây.
- Nhận 569 events, 2325 ký tự content. Không lưu/in nội dung thinking.

Bằng chứng JSON ở `data/processed/llm-diagnostic-timing.json`. Kết quả chứng minh một request ngắn đã inference thành công qua gateway. Với phép đo này, phần lớn thời gian nằm sau content đầu tiên; không phải mất 74 giây để kết nối. Content dài bất thường so với yêu cầu một từ; cần so sánh thinking/context và tốc độ sinh ở host. Không dùng phép đo một prompt để khẳng định nguyên nhân của mọi request CTKT timeout; intake live vẫn cần kiểm tra riêng.


## Sau khi người dùng báo đã tắt thinking

File `data/processed/llm-diagnostic.json` mới: HTTP 200, headers 0.020 giây, content đầu 1.687 giây, hoàn tất 34.072 giây, 245 events và 935 ký tự content. So với phép đo trước 74.230 giây/2325 ký tự, tổng thời gian giảm khoảng 54%; độ trễ dữ liệu đầu gần như không đổi. Cải thiện đi kèm response ngắn hơn; một phép đo chưa chứng minh tốc độ sinh token tăng hoặc thinking đã được tắt hoàn toàn. `reasoning_chars=0` chỉ nghĩa API không dùng trường reasoning riêng; `<think>` nhúng trong content vẫn được đếm là content.


Người dùng xác nhận “tắt thinking” bằng `/no_think` trong system prompt. Theo model card Qwen3.5, soft switch của Qwen3 không được hỗ trợ chính thức; non-thinking dùng API/chat-template `enable_thinking=false` (cú pháp phụ thuộc runtime). Metadata model là GGUF qua anythingllm_lemond, nên không giả định tham số vLLM được passthrough bởi AnythingLLM. Cần cấu hình/kiểm chứng ở runtime host. Probe intake sau thay đổi prompt có dữ liệu đầu khoảng 3 giây và vẫn stream ở 275 giây; client probe đã được dừng, chưa xác nhận trích xuất. Dừng client không chứng minh inference trên host được hủy.

Nguồn chính thức: https://huggingface.co/Qwen/Qwen3.5-4B#instruct-or-non-thinking-mode
