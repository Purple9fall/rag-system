> Đề xuất mới: thiếu nguồn vẫn có nhóm **GIẢ ĐỊNH khởi đầu** để bạn duyệt riêng bằng `chấp nhận giả định`; nhóm có citation dùng `chấp nhận đề xuất`. Xem [chi tiết](RAG-PROPOSALS.md).

> Chi tiết bản mới: [đề xuất CTKT từ RAG](RAG-PROPOSALS.md).

> **Cập nhật lệnh đề xuất:** “đề xuất”/“dùng đề xuất” hiện truy xuất RAG và hiển thị đề xuất có nguồn; “chấp nhận đề xuất” mới áp dụng. Bộ mẫu cố định chỉ qua lệnh riêng “dùng mẫu thử”. Các ghi chép cũ bên dưới phản ánh phiên bản trước.

# Tiếp nhận CTKT bằng ngôn ngữ tự nhiên

Đã thêm luồng dùng chung CLI/Chainlit:

**Yêu cầu tự nhiên → Qwen trích facts có trích dẫn → Python đổi đơn vị/kiểm tra → hỏi phần thiếu → người dùng xác nhận → DesignSession → RAG/plan/BO/Meep.**

## CLI: thử một iteration

Từ `rag-system`, sau khi cấu hình Qwen/key/workspace trong `.env`:

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, excess loss tối đa 0.5 dB, bandwidth tối thiểu 50 nm." --backend synthetic --no-retrieval --max-iter 1
```

Qwen trích xuất các yêu cầu đã nói. Script hiển thị bảng số chuẩn hóa, đơn vị, nguồn và câu trích dẫn; các trường còn thiếu ghi CHƯA CÓ. Nhập tiếp bằng lời, ví dụ:

```text
Khảo sát độ rộng phổ 100 nm; imbalance tối đa 1 dB; IL tối đa 4.6 dB; sai số pha tối đa 5 độ; return loss tối thiểu 20 dB. MMI rộng 4 µm, waveguide rộng 500 nm, chiết suất lõi hiệu dụng 2.85, lớp bao 1.444.
```

Có thể nhập **dùng đề xuất** để chấp nhận giá trị đề xuất cho các trường còn thiếu. Script không tự áp chúng trước khi nhận lệnh này. Sau khi xem bảng lần nữa, nhập **xác nhận** mới tạo graph và chạy. Nhập **hủy** để kết thúc trước khi tạo phiên. Nếu có lỗi/mâu thuẫn, cần nêu lại giá trị đúng; dùng đề xuất không xóa lỗi trích xuất hoặc câu hỏi chưa giải quyết.

Đổi Meep thật, bật RAG và cố vấn Qwen trong vòng thiết kế:

Terminal A:

```bash
python scripts/solver.py local
python scripts/solver.py serve
```

Terminal B:

```bash
python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, bandwidth tối thiểu 50 nm." --backend meep --llm --max-iter 1 --num-wavelengths 21
```

Bổ sung/xác nhận như trên. Không có `--metrics full` hoặc các flags spec trong CLI hiện tại: spec lấy từ CTKT đã xác nhận. Các flags vận hành backend, budget, seed, optimizer, resolution, num-wavelengths, output-dir vẫn dùng được và được hiển thị khi review. `--llm` bật cố vấn biên/tóm tắt sau intake; bản thân `--request` luôn cần LLM để trích xuất. `--no-retrieval` chỉ tắt retrieval, không tắt LLM trích xuất.

Một lượt chỉ chạy điểm khởi tạo, chưa đủ dữ liệu để GP đề xuất. Dùng initial-points 4 và budget >4 khi muốn thử BO thật.

Có thể đọc yêu cầu từ file UTF-8:

```bash
python scripts/lc_design.py --request-file requirements.txt --backend synthetic --no-retrieval --max-iter 1
```

Xác nhận spec và duyệt mỗi simulation là hai bước riêng. `--human-approval` bổ sung lần duyệt ứng viên trước từng job.

## Chainlit

```bash
python -m chainlit run scripts/chainlit_app.py -w
```

Chọn profile MMI. Nhập CTKT trong chat; model trích JSON và UI hiển thị bảng review. Nhập câu bổ sung hoặc dùng đề xuất. Khi đủ và hợp lệ, xuất hiện nút **Xác nhận CTKT và bắt đầu**. Chưa có nút hợp lệ thì chưa được chạy.

Nút **Duyệt CTKT từ settings** là đường nhập cấu trúc thay thế: xem lại giá trị settings rồi xác nhận. Settings không tự trộn vào CTKT tự nhiên để lấp phần thiếu. Khi đổi settings, draft/token cũ bị hủy; cần trích xuất hoặc duyệt lại. Sau khi phiên đã bắt đầu, tạo chat mới để đổi CTKT. Double-click và token cũ không tạo phiên thứ hai.

## Đơn vị và ràng buộc

- Schema chỉ cho phép các field CTKT của MMI 2×2 chia 50:50 đang hỗ trợ; không mở rộng topology/taper hoặc vật liệu tự động.
- LLM trả chuỗi số gốc, đơn vị gốc và câu trích nguyên văn; Python kiểm tra quote có trong câu người dùng và số/đơn vị đi cùng nhau.
- Python chuyển nm/µm/um/mm/m về đơn vị chuẩn; độ/rad cho phase; loss phải ghi dB. Không suy ra n_eff từ tên “silicon” hay “SOI”.
- Những field vật lý cần biết gồm center, span, các ngưỡng metric, MMI width, waveguide width, core/cladding index. Các ngưỡng IL/phase/RL/BW có thể bỏ nếu người dùng nói rõ “bỏ …”; EL/imbalance vẫn bắt buộc.
- Đề xuất n_core=2.85 là giả định hiệu dụng 2D. Các tham số kỹ thuật được liệt kê khi review: paired imaging, số mẫu, resolution, PML và port length.
- DesignSpec, MMIParameters và fabrication constraints kiểm tra finite/ranges, core>cladding, bandwidth không vượt span, bước sóng và hình học khởi tạo. Đây là kiểm tra hợp đồng phần mềm, không chứng minh thiết kế chế tạo được với PDK thật.
- Yêu cầu đã xác nhận kèm SHA-256 của spec; DesignSession từ intake từ chối receipt chưa xác nhận hoặc spec bị sửa sau xác nhận.
- LLM vẫn có thể hiểu sai ý dù quote/đơn vị hợp lệ. Bảng review và xác nhận người dùng là bắt buộc. Nội dung sửa ở lượt sau thay giá trị cũ; hai giá trị khác nhau trong cùng lượt bị coi mâu thuẫn.

## Audit và lỗi

`history.json` có trường `requirements`: các lượt hội thoại, values, sources, confirmed_spec, confirmed và spec_sha256. Receipt chỉ ghi vào run sau xác nhận; hủy trước đó không tạo solver/session. CLI hiện bắt buộc --request/--request-file; đường chạy mặc định/flags spec cũ đã bỏ.

JSON sai, unsupported/ambiguous hoặc timeout không mở gate xác nhận; có thông báo và có thể nhập lại/hủy. Nếu lỗi quyền/kết nối thì kiểm tra bằng `python scripts/check_llm.py --chat`. Model thinking có thể chậm. Có thể cấu hình:

```dotenv
LC_LLM_TIMEOUT=180
```

Thời gian chờ tính bằng giây, phải hữu hạn và dương. Không tự retry sau timeout. Việc request chat timeout không chứng minh inference trên host đã dừng; kiểm tra host trước khi gửi lại liên tục.

## Kiểm thử

Các tests gồm: đổi đơn vị; từ chối số/đơn vị không có bằng chứng; thiếu field không tự điền; proposal phải chấp nhận; mâu thuẫn cần sửa; skip optional phải rõ; invalid JSON/geometry; hủy CLI không tạo graph; xác nhận rồi chạy một lượt synthetic; audit persisted; UI chống stale/double click. Xem `tests/test_requirements.py`.

## Kết quả kiểm chứng triển khai

- Toàn repo: **162 tests passed, 11 subtests passed**.
- CLI thực được gọi trong test với model fixture: nhập thiếu → chấp nhận đề xuất → xác nhận → chạy 1 lượt synthetic → lưu receipt/spec; hủy trước xác nhận không tạo DesignSession.
- Callback UI được test: review không tạo graph; nút cũ bị từ chối; confirm hợp lệ tạo đúng 1 session, double click không tạo thêm.
- Đã cập nhật sơ đồ `architecture.html` và các bản PNG/SVG/PDF để có bước intake/confirm.
- **Live Qwen chưa được xác nhận thành công cho intake.** Hai request trích xuất thật đã timeout lần lượt ở 90 và 180 giây; lần thứ hai dùng prompt JSON gọn hơn. Không tạo session/solver từ các request đó. Không tự retry thêm. Cần kiểm tra hàng đợi, log provider và chế độ thinking trên host AnythingLLM/Qwen trước khi thử lại; timeout client không hủy được inference phía host.
- Tests chứng minh hợp đồng phần mềm và gate xác nhận; không thay thế đánh giá độ chính xác trích xuất của model thật. Chưa tuyên bố luồng NLP + Qwen live đã được kiểm chứng hoàn chỉnh.


## Bổ sung chẩn đoán và streaming

Đã chuyển intake sang `.stream()` để nhận SSE, thu đầy đủ JSON rồi mới validate/merge. Không hiển thị nội dung thinking; CLI in thông báo tiến độ. Stream ngắt, JSON dở dang hoặc vượt 100.000 ký tự không mở gate xác nhận. Không fallback sang một request khác tự động. Có giới hạn thời gian 600 giây được kiểm tra khi nhận chunk; timeout mạng/read cấu hình qua LC_LLM_TIMEOUT vẫn áp dụng lúc chờ dữ liệu.

Metadata server đã xác nhận: workspace `my-workspace` chỉ định `chatProvider=anythingllm_lemond`, `chatModel=Qwen3.5-4B-GGUF`; `assistant-chats` có provider/model null (dùng global). `.env` đã chuyển về `my-workspace` để định tuyến rõ tới model người dùng yêu cầu. Sự khác biệt này chưa tự chứng minh là nguyên nhân của timeout.

Kiểm tra routing mà không gửi chat:

```bash
python scripts/check_llm.py --workspace-info
```

Lệnh metadata cần quyền workspace bên cạnh scope openai; client chat bình thường chỉ cần scope openai. Không in API key hoặc system prompt.

**166 tests passed, 11 subtests passed**, thêm tests SSE HTTP thực qua client OpenAI tương thích, stream dở dang không được xác nhận, giới hạn response đóng stream, và chạy synthetic sau receipt đã xác nhận. Những test này vẫn dùng fixture cho backend model; bằng chứng live nằm trong `intake-live-*-check.json`.

Kết quả live mới nhất: `my-workspace` đã được xác minh trỏ tới Qwen3.5-4B-GGUF, nhưng request SSE vẫn timeout sau khoảng 90 giây, không nhận được dữ liệu trích xuất; xem `intake-live-qwen-check.json`. Request SSE trước đó trên assistant-chats cũng timeout sau 60 giây. `/models` và metadata workspace vẫn trả HTTP 200 nhanh. Không tạo DesignSession hoặc job Meep trong các probe. Phần còn thiếu là xác nhận inference live; cần kiểm tra provider/model queue/log ở host trước khi gửi thêm chat thử. Không coi test fixture hoặc metadata model là bằng chứng inference thành công.

[Hướng dẫn khoanh vùng timeout, đo headers và token đầu](LLM-DIAGNOSTICS.md).


## Tiếp tục goal với thinking giữ nguyên

Đã thử harness live mới, giữ nguyên thinking, streaming, timeout client 180 giây. Request không nhận được chunk nào và kết thúc với lỗi kết nối; lần đọc metadata tiếp theo cũng cho `httpx.ConnectTimeout`. Kiểm tra tầng mạng xác nhận Tailscale đang Running, peer DESKTOP-PI1AB3M online, disco ping thành công 8 ms nhưng HTTPS TCP 443 timeout sau 5 giây. Đây là tình trạng khác với các phép đo trước có HTTP 200/SSE; hiện chưa tới bước inference.

Bằng chứng: `api-connectivity-resume-check.json`, `live-intake-verification/result.json`. Thinking không bị đổi. Chưa có job Meep hoặc run synthetic mới từ harness vì chưa trích được spec.

Trên máy host cần kiểm tra `tailscale serve status`, dịch vụ AnythingLLM và cổng localhost mà Serve trỏ tới, firewall và quyền Tailnet cho TCP 443. Không tự đổi Serve target khi chưa biết cổng ứng dụng thật. Sau khi HTTPS truy cập lại được, dùng `python scripts/check_llm.py --workspace-info` rồi chạy lệnh `--request` ở phần hướng dẫn để tiếp tục kiểm chứng.

## API khôi phục và tương thích output Qwen

Sau khi endpoint hoạt động lại, người dùng đo được chat ngắn HTTP 200, content 2 ký tự, hoàn tất 1.875 giây. Probe intake live tiếp theo nhận JSON sau 57.88 giây với các facts đúng: MMI 2x2, chia đều, center 1550 nm, EL 0.5 dB. Lỗi lúc này là parser chỉ nhận questions dạng chuỗi trong khi Qwen trả `{field, question}`. Bản mới hỗ trợ câu hỏi có field và metadata reasoning tùy chọn. Câu hỏi về field thiếu được giải quyết khi field đó được người dùng cung cấp/chấp nhận đề xuất; câu hỏi mơ hồ không gắn field hoặc hỏi lại field đã có vẫn chặn xác nhận.

Bằng chứng response thật: `live-intake-verification-restored/final-answer.txt`. Kiểm tra lại response này qua parser mới: `live-captured-response-parser-check.json`. Không phải phép gọi model mới; file ghi rõ replay.

Một request khác trả hai bản JSON và khóa questions lặp. Parser hiện từ chối duplicate keys và trailing objects. Thêm đúng một lần yêu cầu model sửa định dạng khi lỗi JSON/schema; kết quả sửa vẫn kiểm tra quote/units/constraints như bình thường. Không chọn ngầm một JSON và không retry network/timeout. Nếu sửa vẫn sai thì gate tiếp tục đóng. Có thể phát sinh thêm một lần gọi Qwen và tăng thời gian chờ.


## Kết quả chốt kiểm chứng

**176 tests passed, 11 subtests passed.** Bao phủ CLI thật trong harness, callbacks UI (không chạy trước xác nhận, stale token/double click), đơn vị/ràng buộc, JSON lỗi/duplicate keys, repair đúng một lần và lỗi mạng không auto-retry.

Luồng tích hợp được kiểm chứng trong `live-intake-format-repair/result.json` với trạng thái **verified_end_to_end**. Phép kiểm tra bắt đầu từ response lỗi Qwen thật đã ghi trong `live-intake-confirmed/final-answer.txt`, rồi gọi **Qwen live** để sửa định dạng. Đây là replay response đầu và live repair, không phải hai request live mới liên tiếp. Live repair + validation + synthetic hoàn tất khoảng **54 giây**; không thay cấu hình thinking qua client.

Các giá trị chuẩn hóa đúng: MMI 2x2, 50:50, center 1.55 µm, max EL 0.5 dB. Thiếu 10 trường nên confirm bị chặn. Harness nhập rõ “dùng đề xuất”, render review rồi xác nhận giả lập cho **test synthetic**. Spec đã xác nhận được kiểm tra SHA-256 trước khi chạy; history giữ spec/sources/extractions/format_repairs. Một lượt chạy hoàn tất, sáu checks có dữ liệu, status exhausted là đúng cho budget 1 chưa đạt spec. Có report và hai biểu đồ. Chưa gửi Meep từ test intake này.

Bằng chứng:

- [Kết quả harness](live-intake-format-repair/result.json).
- [Review trước bổ sung](live-intake-format-repair/review-before.md), [review sau chấp nhận đề xuất](live-intake-format-repair/review-after.md).
- [Báo cáo một lượt synthetic](live-intake-format-repair/runs/20261224-101211_mmi-2x2_71a488eb/report.md), [history và receipt](live-intake-format-repair/runs/20261224-101211_mmi-2x2_71a488eb/history.json).

Xác nhận trong harness là mô phỏng thao tác người dùng để kiểm thử, không phải sự phê duyệt CTKT sản xuất của người dùng thật. Khi chạy CLI/UI, người dùng vẫn phải review và xác nhận. Qwen vẫn có thể trả JSON sai hoặc hiểu sai ý; repair không bảo đảm mọi lần thành công. Nếu sau một lần repair vẫn sai, intake tiếp tục chặn để người dùng sửa/hủy. Các bằng chứng timeout trước đây được giữ như lịch sử điều tra, không phải trạng thái endpoint mới nhất.

Cập nhật bắt buộc CTKT: CLI chỉ tạo DesignSession từ spec/receipt đã xác nhận; các ví dụ flags spec cũ ở báo cáo lịch sử không còn là lệnh hiện hành.

## Sửa nhận diện lệnh hủy

Lệnh điều khiển được chuẩn hóa Unicode và bỏ dấu để nhận cả `hủy`, `huỷ`, `huy`, chữ hoa và các dạng dấu tổ hợp. CLI xử lý cancel/confirm/proposals trước khi gọi model ở mọi nhánh; đã bỏ prompt phụ có thể chuyển lệnh hủy thành CTKT. EOF/Ctrl+C khi chờ nhập cũng hủy intake. Chainlit dùng cùng bộ nhận diện; gõ xác nhận hướng dẫn bấm nút mà không vô hiệu token hiện tại. JSON lỗi vẫn bị chặn sau đúng một lần repair; không gửi từ “huỷ” cho Qwen sửa JSON nữa.

## Sửa lỗi log “thiếu toàn bộ” do questions.quote

Log người dùng với câu “Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB” thất bại trước retrieval vì Qwen thêm metadata quote vào các câu hỏi bổ sung. Parser mới nhận quote tùy chọn cho FieldQuestion; metadata này không được dùng để gán giá trị spec. Bốn dữ kiện rõ từ câu nhập (device, ratio, center và EL upper limit) được giữ ngay qua literal parser có đơn vị, kể cả khi response LLM sai JSON. Các lỗi khác chưa giải quyết vẫn chặn xác nhận; không biến response sai thành spec hoàn chỉnh. Không tự suy ra số còn thiếu. Pattern center/EL chỉ xử lý câu rõ ràng, không chọn giữa hai giá trị thay thế.

## Bảng đủ nhưng lỗi JSON cũ còn chặn xác nhận

CLI/UI cho phép người dùng xác nhận chính bảng CTKT đang hiển thị khi tất cả field đã có và chỉ còn lỗi định dạng JSON/schema từ LLM. Confirmation trực tiếp ở tầng API vẫn chặn mặc định; frontend phải truyền reviewed=True sau review. Khi xác nhận được, cảnh báo được chuyển vào requirements.acknowledged_warnings với bản values được duyệt. Không tự xóa cảnh báo khi chấp nhận giả định; lỗi network, mâu thuẫn semantic, câu hỏi chưa rõ, field thiếu hoặc geometry không hợp lệ vẫn chặn. Đề xuất đã áp dụng hết không tiếp tục hiển thị khối “chưa áp dụng” cũ.
