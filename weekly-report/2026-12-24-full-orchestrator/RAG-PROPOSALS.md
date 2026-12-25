> **Cập nhật: chế độ đề xuất thực dụng.** RAG vẫn kiểm tra nguồn chặt để tránh trích sai, nhưng thiếu bằng chứng không còn chặn việc đề nghị cấu hình khởi đầu. Sau `đề xuất`, xem hai nhóm: `proposals` có nguồn → `chấp nhận đề xuất`; `assumptions` không có nguồn → `chấp nhận giả định`. Cuối cùng vẫn cần `xác nhận` toàn spec. Các mô tả chỉ cho phép nhập tay khi không có bằng chứng ở phần lịch sử dưới đây đã được thay bằng cơ chế mới này.

# Đề xuất CTKT có bằng chứng RAG

## Luồng hiện tại

CTKT tự nhiên → Qwen trích dữ kiện → Python chuẩn hóa → các trường thiếu → **RAG truy xuất → Qwen đề xuất có citation → Python kiểm tra → người dùng chấp nhận đề xuất → review/xác nhận spec → thiết kế**.

| Lệnh trong intake | Hành động |
|---|---|
| `đề xuất` hoặc `dùng đề xuất` | Truy xuất RAG và hiển thị đề xuất có nguồn; chưa điền vào spec |
| `chấp nhận đề xuất` | Đưa các đề xuất hợp lệ vừa xem vào các trường còn thiếu; giữ nguyên dữ kiện người dùng |
| `xác nhận` | Kiểm tra spec đầy đủ/hợp lệ và bắt đầu phiên thiết kế |
| `dùng mẫu thử` | Chọn rõ bộ cấu hình demo cố định; không phải đề xuất RAG, không được coi là dữ liệu vật lý đã kiểm chứng |
| `hủy`, `huỷ`, `huy` | Hủy cục bộ, không gửi LLM |

Nếu dùng `--no-retrieval` hoặc tắt retrieval trong UI, đề xuất RAG bị tắt. Không tự dùng bộ mẫu thay cho tài liệu.

## Cách thử

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB." --backend synthetic --max-iter 1
```

Nhập `đề xuất` khi bảng CTKT còn thiếu. Kiểm tra giá trị, tên tài liệu, chunk, trích dẫn, lý do và giả định. Nhập `chấp nhận đề xuất` nếu đồng ý. Các trường không có bằng chứng vẫn phải bổ sung. Sau cùng nhập `xác nhận`. Dùng backend meep khi muốn chạy solver thật; việc xác nhận CTKT vẫn bắt buộc.

Đề xuất được nối vào **RetrievalFunnel hiện có**, gồm PostgreSQL/Qdrant, embeddings và rerank theo config. Factory chỉ nạp khi người dùng yêu cầu đề xuất. CLI và Chainlit đều dùng cùng logic. Retrieval trong bước plan sau đó vẫn hoạt động như trước.

## Giới hạn được kiểm tra

- Phải có loại thiết bị, tỷ lệ chia và bước sóng người dùng muốn trước khi tìm nguồn tương ứng. Không dùng bài báo để quyết định hộ người dùng muốn thiết kế gì.
- Đề xuất chỉ cho các ngưỡng metric còn thiếu và hình học phù hợp; không tự điền core/cladding index hay dải khảo sát. Chiết suất hiệu dụng cần người dùng/PDK/hiệu chuẩn mô phỏng cung cấp.
- Các giá trị số chỉ được đề xuất từ chunk `full_text`; abstract và scope unknown không làm bằng chứng số.
- Mỗi giá trị phải có ref tồn tại, số/đơn vị nằm trong trích dẫn nguồn, điều kiện nguồn khớp MMI 2x2, 50:50 và center wavelength. Hình học còn cần bằng chứng cùng core/cladding indices đã biết. Không mặc nhiên áp kích thước của một stack khác.
- Metric đọc từ bài báo chỉ trở thành **mục tiêu gợi ý** để người dùng duyệt, không phải customer spec hoặc cam kết thiết kế hiện tại đạt được.
- Không ghi đè trường đã nhập, không tự bỏ metric. Nguồn bịa, quote sai, context khác hoặc nhiều giá trị đề xuất xung đột cho cùng field bị loại.
- Khi draft thay đổi sau đề xuất, hash không khớp sẽ chặn chấp nhận; cần đề xuất lại.
- Đề xuất không tự mở gate chạy. Confirm toàn spec và kiểm tra hình học vẫn là bước sau khi chấp nhận.
- Kiểm tra tự động xác nhận trích dẫn/số/bối cảnh, không chứng minh diễn giải của LLM đúng 100%. Người dùng vẫn cần đọc nguồn, xem độ tương đồng nền tảng và duyệt.

`history.json → requirements` lưu `proposal_history` (evidence, notes, các đề xuất bị loại), và `sources[field]` có kind `accepted_rag_proposal`, ref, file/chunk, quote, raw value/unit, rationale và điều kiện áp dụng. Bộ mẫu đã đổi tên `EXAMPLE_SPEC`, source kind `accepted_example` để phân biệt rõ.

## Kiểm chứng

Tests bao phủ retrieval được gọi, nguồn/quote giả bị loại, abstract/unknown không cấp giá trị số, sai bước sóng bị loại, không ghi đè CTKT, đề xuất cũ không được chấp nhận sau sửa draft, thiếu chỉ số vật liệu không đề xuất hình học, lỗi retrieval không fallback mẫu, factory nạp lazy và citation lưu qua một lượt synthetic tới history.

Đã thử đường RAG cloud thật: truy xuất timeout trước khi có evidence (`rag-proposals-live-check.json`). Trường thiếu được giữ nguyên và UI/CLI có ghi lỗi; không tạo spec hoặc job solver. Chưa xác nhận luồng live RAG cloud → Qwen đề xuất thành công trong lần kiểm tra này. Các ca thành công dùng retriever/model fixture để kiểm chứng hợp đồng tích hợp; không trình bày chúng như nguồn khoa học thật.

Kết quả cuối: **229 tests passed, 11 subtests passed**. Lỗi chấp nhận khi chưa có đề xuất chỉ báo cục bộ, không biến thành lỗi LLM hoặc làm hỏng draft hợp lệ.

## Chẩn đoán lại khi chat.py vẫn dùng được

`chat.py` và đề xuất intake cùng gọi `build_funnel`, không gọi LLM generation bên trong retrieval. Đã thêm `scripts/diagnose_rag.py` đo từng bước mà không gọi generation hoặc solver.

Phép đo live mới: embedding_dense_sparse 0.580s, Qdrant 0.423s, Postgres chunks 1.494s, rerank 58.542s; toàn truy xuất thành công, trả 5 đoạn. JSON ở `data/processed/rag-diagnostic.json`. API reranker có read timeout mặc định 60 giây cho mỗi request; thời gian rerank toàn bước gần 59 giây nhưng có thể gồm nhiều batch, không chứng minh request nào của lần timeout trước bị lỗi. Hiện bằng chứng chỉ cho thấy rerank chiếm phần lớn độ trễ; lần timeout trước không có trace nên chưa thể quy kết chắc chắn cùng nguyên nhân.

```bash
python scripts/diagnose_rag.py --query "MMI 2x2 50:50 excess loss imbalance insertion loss phase error return loss bandwidth"
```

Trong chat.py có thể nhập `/noanswer`, rồi dùng cùng câu query để kiểm tra retrieval độc lập với Gemini/Qwen generation. Câu hỏi, số lượng/độ dài chunks, trạng thái dịch vụ và bộ lọc khác nhau có thể làm latency khác; một lần chat thành công không mâu thuẫn với timeout ở một request khác. Không cần đổi model generation để khắc phục chậm rerank.

## Giảm ứng viên rerank xuống 15

Đã đặt HYBRID_TOP_K=15 trong .env và .env.example, FINAL_TOP_K giữ 5. Cùng query chẩn đoán: rerank giảm từ 58.542s (30 ứng viên cấu hình) xuống 26.323s (15), khoảng 55% trong cặp đo này; retrieval vẫn trả 5 đoạn. Các lần đo không đồng thời nên chưa loại trừ biến động tải API. Top 5 thay đổi, chưa có nhãn relevance để kết luận chất lượng giữ nguyên. Bằng chứng: data/processed/rag-diagnostic-top15.json. Restart chat.py/Chainlit để nạp cấu hình mới.

## Sửa lặp “thiếu loại thiết bị/tỷ lệ chia”

Intake nhận trực tiếp các cụm thiết bị/tỷ lệ rõ ràng từ nguyên văn người dùng: MMI 2x2/2×2, 50:50 hoặc chia đều/chia đôi. Nguồn vẫn kind=user, extraction=literal_context, giữ quote thực. Không phụ thuộc Qwen có chọn quote đủ dài hay không cho hai field định danh này. Các ngưỡng số/chiết suất vẫn đi qua kiểm tra LLM+đơn vị/bằng chứng như trước.

Khi yêu cầu đề xuất, có thể khôi phục hai field định danh còn thiếu từ raw_inputs của phiên hiện tại, kể cả lần trích JSON trước thất bại. Không tự suy ra center/chiết suất hoặc thiết bị khác; yêu cầu 70:30/1x2 không chuyển thành 50:50/2x2. Lỗi JSON khác vẫn chặn xác nhận, không bị thao tác đề xuất xóa đi. Cần khởi động lại CLI để nạp parser mới; process cũ không tự reload.


## Đề xuất thực dụng có giả định được duyệt riêng

Các ngưỡng chất lượng là quyết định/spec của người dùng; không bắt buộc có bài báo chứng minh từng ngưỡng mới được chạy tìm kiếm. RAG hỗ trợ tham khảo. Khi nguồn thiếu, khác context hoặc retrieval lỗi, hệ thống hiển thị profile khởi đầu `project_starting_profile_v1` trong nhóm **GIẢ ĐỊNH**, không gắn citation giả và không tự điền vào draft.

Ví dụ khi chỉ biết MMI 2x2 50:50:

```text
đề xuất
chấp nhận giả định
xác nhận
```

Cần đọc bảng trước khi chấp nhận. Các giá trị profile vẫn là 1550 nm, span 100 nm, EL 1 dB, imbalance 1 dB, IL 4.6 dB, phase 5°, RL 20 dB, BW 50 nm, MMI width 4 µm, access width 500 nm, n_eff 2.85, n_cladding 1.444. Giữ nguyên mọi giá trị người dùng đã nêu và mọi đề xuất có nguồn đang chờ duyệt. Span/BW khởi đầu điều chỉnh theo span/BW người dùng đã cho để không tự tạo mâu thuẫn rõ ràng. Các ràng buộc khác vẫn được kiểm tra khi xác nhận.

`chấp nhận giả định` không đồng thời chấp nhận nhóm có nguồn; nếu còn nhóm đó, nhập `chấp nhận đề xuất` sau khi đọc trích dẫn. Nguồn lưu `accepted_engineering_assumption`, basis profile và ref=null. History giữ nguyên bảng đề xuất trước khi chấp nhận. Không tự chọn loại thiết bị/tỷ lệ chia khi người dùng chưa xác định. Không bỏ qua lỗi trích xuất/mâu thuẫn chưa giải quyết; nếu có lỗi đó cần sửa CTKT.

Profile không đại diện một PDK/stack vật lý đã hiệu chuẩn. Đặc biệt n_eff, cladding và access width phải được xem lại khi thiết kế thật. Chấp nhận giả định cho phép khảo sát một mô hình thử, không phải chứng nhận khả năng chế tạo. Việc chưa có center chỉ chặn đối chiếu số liệu nguồn theo wavelength, không chặn đề xuất center giả định để người dùng chọn.

Kiểm chứng chế độ giả định: toàn suite **242 tests passed, 11 subtests passed**; sau rút gọn review, **98 tests intake/đề xuất passed**. Các ca mới kiểm tra thiếu center không chặn giả định, duyệt riêng hai nhóm, giữ nguyên dữ kiện người dùng, span/BW nhất quán và không xóa lỗi trích xuất. Không có phép đo RAG live mới trong thay đổi này.
