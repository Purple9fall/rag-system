# Lời trình bày báo cáo tuần 2 — RAG cho Photonic IC

Bám theo 17 slide trong [week2.tex](week2.tex). Thời lượng gợi ý: khoảng 12–15 phút, tùy tốc độ nói và thời gian trao đổi.

Phần **Lời nói** có thể dùng để tập trình bày. Phần **Nếu được hỏi** là nội dung dự phòng, không cần đọc hết khi thuyết trình. Phần tích hợp EDA là hướng triển khai; không trình bày như một hệ thống đã chạy hoàn chỉnh.

## Slide 1 — Tiến độ tuần 2: RAG cho Photonic IC

**Lời nói:**

> Dạ, hôm nay em trình bày tiến độ xây dựng hệ thống RAG phục vụ tra cứu kiến thức về Photonic IC.
>
> Nội dung đi từ thu thập và chọn tài liệu, nạp vào kho tri thức, đến tìm kiếm và tạo câu trả lời có dẫn nguồn. Cuối bài, em trình bày hướng kết nối với EDA Automation và kế hoạch đánh giá chất lượng hệ thống.

**Chuyển ý:** “Đầu tiên, em xin giới thiệu các phần chính của bài báo cáo.”

## Slide 2 — Nội dung trình bày

**Lời nói:**

> Bài báo cáo gồm sáu phần. Đầu tiên là kiến trúc và luồng hoạt động tổng thể. Tiếp theo là cách chọn nguồn, đặt điều kiện và chấm điểm tài liệu.
>
> Sau đó là ingestion và lưu trữ, rồi retrieval và generation. Cuối cùng là kết quả hiện có, các giới hạn và hướng tích hợp RAG với EDA Automation.

**Chuyển ý:** “Trước khi đi vào từng bước, em trình bày cách các thành phần kết nối với nhau.”

## Slide 3 — Kiến trúc tổng thể

**Cách chỉ sơ đồ:** Đi theo hàng trên từ trái sang phải, xuống kho dữ liệu, rồi theo hàng dưới về phía người dùng.

**Lời nói:**

> Hệ thống bắt đầu từ các nguồn bài báo, tài liệu kỹ thuật và sách được cấu hình. Collection tìm kiếm, lọc và lưu tài liệu thành PDF hoặc HTML, kèm danh sách metadata gọi là manifest.
>
> Ingestion đọc những file đủ điều kiện, trích xuất văn bản, chia đoạn và tạo vector. Nội dung được đưa vào PostgreSQL và Qdrant.
>
> Khi người dùng đặt câu hỏi, retrieval tìm các đoạn liên quan trong kho này. Generation đưa những đoạn đó cho LLM để tạo câu trả lời có dẫn nguồn.

**Nếu được hỏi: “RAG là gì?”**

> RAG kết hợp việc tìm bằng chứng trong kho tài liệu với khả năng tạo câu trả lời của LLM. Trong project này, các chunk tìm được sẽ được đưa vào prompt làm ngữ cảnh.

**Chuyển ý:** “Kiến trúc này có hai luồng hoạt động riêng.”

## Slide 4 — Luồng hoạt động

**Lời nói:**

> Luồng thứ nhất là chuẩn bị kho tri thức: thu thập tài liệu, lưu raw, rồi chạy ingestion để nạp vào hai cơ sở dữ liệu.
>
> Luồng thứ hai là trả lời câu hỏi: lọc tài liệu, tìm kiếm hybrid, xếp hạng lại và gọi LLM.
>
> Hai luồng chạy riêng. Khi hỏi đáp, hệ thống dùng dữ liệu đã nạp, không crawl lại website cho từng câu hỏi. Văn bản chunk và vector của nó được liên kết bằng cùng một chunk ID.

**Chuyển ý:** “Em đi vào bước đầu tiên là collection.”

## Slide 5 — Collection: kiến trúc thu thập

**Lời nói:**

> Collection có bốn nhóm công việc. Đầu tiên là khám phá tài liệu qua API hoặc các URL đã cấu hình.
>
> Với bài báo, Crossref cung cấp metadata và DOI. Nếu cần, collector truy cập trang publisher để bổ sung abstract hoặc thử lấy toàn văn được phép truy cập.
>
> Sau đó hệ thống kiểm tra điều kiện, chấm điểm liên quan và ghi trạng thái validation. Tài liệu được lưu trong raw, còn metadata được ghi vào manifest để theo dõi và phục vụ ingestion.

**Nếu được hỏi: “Không tải được toàn văn thì sao?”**

> Nếu có abstract phù hợp, hệ thống có thể lưu thành HTML và đánh dấu abstract-only. Nếu không có cả abstract lẫn nội dung thì bản ghi không qua điều kiện đầu vào.

**Chuyển ý:** “Để tránh thu thập quá rộng, project có các điều kiện chọn nguồn và nội dung.”

## Slide 6 — Nguồn và điều kiện chọn

**Lời nói:**

> Với bài báo, collector chỉ lấy kết quả Crossref có DOI, thuộc loại journal article và có ISSN khớp danh sách journal được cấu hình.
>
> Với tài liệu kỹ thuật, hệ thống dùng các website chính thức, giới hạn theo domain và topic.
>
> Tài liệu phải có tiêu đề, có abstract hoặc nội dung và khớp ít nhất một từ khóa lõi của topic. File tải về là PDF hoặc HTML, tối đa 50 MB; không vượt paywall hay các cơ chế kiểm soát truy cập.
>
> Preprint không nằm trong loại tài liệu được chọn. Bài có metadata đánh dấu đã bị rút cũng bị loại.

**Lưu ý khi nói:** Dòng “bài bị loại” trên slide đang viết thiếu ý; giải thích bằng câu “bài được đánh dấu bị rút bị loại” ở trên.

**Nếu được hỏi: “Có bảo đảm tất cả bài đều tốt không?”**

> Allowlist giúp giới hạn nguồn, còn chất lượng và mức liên quan của từng bài vẫn cần kiểm tra. Có DOI hoặc thuộc một journal trong danh sách chưa đủ để bảo đảm bài phù hợp với mọi câu hỏi.

**Chuyển ý:** “Đây là danh sách journal hiện được cấu hình.”

## Slide 7 — Danh sách 14 journal dùng để tìm bài

**Lời nói:**

> Project hiện có allowlist gồm 14 journal, ví dụ Journal of Lightwave Technology, Optics Express, Optics Letters và IEEE Photonics Journal.
>
> Danh sách này tập trung vào quang học, photonics và linh kiện tích hợp. Khi tìm kiếm, collector dùng ISSN để đối chiếu, giúp xác định journal rõ hơn so với chỉ so tên.
>
> Đây là danh sách nguồn thử nghiệm. Project hiện chưa có bước tự động xác minh phân hạng Q1 theo từng năm và chuyên ngành.

**Cách trình bày:** Chỉ nêu vài ví dụ tiêu biểu và giải thích vai trò của allowlist; không cần đọc toàn bộ 14 tên.

**Chuyển ý:** “Ngoài journal, hệ thống còn sử dụng các nguồn tài liệu kỹ thuật sau.”

## Slide 8 — Website và API sử dụng để crawl

**Lời nói:**

> Crossref phục vụ tìm DOI và metadata bài báo. Nội dung bài báo được thử lấy từ các trang publisher được cấu hình.
>
> Ansys Optics cung cấp kiến thức mô phỏng và scripting. Website PyLumerical cung cấp tài liệu về Python API. GDSFactory phục vụ hình học, layout và PDK, còn SciPy phục vụ tối ưu hóa.
>
> BYU là nguồn sách quang học được chọn riêng. Việc một nguồn được bật không có nghĩa mọi trang đều tải thành công; kết quả còn phụ thuộc quyền truy cập và phản hồi của website.

**Nếu được hỏi: “PyLumerical ở đây dùng để crawl hay mô phỏng?”**

> Ở bước collection, crawler lấy nội dung website tài liệu PyLumerical. Ở hướng EDA Automation, thư viện PyLumerical hoặc lumapi được dùng để điều khiển Lumerical. Đây là hai vai trò khác nhau.

**Chuyển ý:** “Sau khi giới hạn nguồn và kiểm tra điều kiện, hệ thống tính điểm chọn tài liệu.”

## Slide 9 — Điểm chọn tài liệu: 100 điểm

**Lời nói:**

> Điểm chọn tài liệu gồm năm thành phần, tổng tối đa 100 điểm.
>
> Độ liên quan topic chiếm 40 điểm: tiêu đề 20, abstract 15 và body 5. Mỗi phần chỉ được cộng khi có từ khóa lõi hoặc từ ngữ cảnh phù hợp. Nếu tiêu đề hoặc abstract có từ loại trừ thì trừ 15 điểm một lần.
>
> Loại nguồn được cộng tối đa 20 điểm. Tín hiệu kỹ thuật chiếm 20 điểm, dựa trên từ khóa về phương pháp, hình học và kết quả.
>
> Số trích dẫn chiếm 10 điểm, đạt tối đa từ 100 trích dẫn. Độ mới chiếm 10 điểm; bài cũ vẫn được giữ cơ hội vì kiến thức nền tảng PIC có thể xuất bản từ lâu.
>
> Ngưỡng chọn bài báo và tài liệu kỹ thuật hiện là từ 55 điểm. Đây là quy tắc sàng lọc, chưa phải phép đo chất lượng khoa học của bài.

**Ví dụ nếu cần giải thích thêm:**

| Tín hiệu của bài minh họa | Điểm |
|---|---:|
| Tiêu đề và abstract khớp topic; chưa có body | 35 |
| Loại tài liệu là journal article | 20 |
| Abstract có “method”, “width” và “loss” | 20 |
| Có 30 trích dẫn | 3 |
| Xuất bản trong 5 năm gần đây | 10 |
| **Tổng** | **88** |

**Nếu được hỏi: “Hệ thống có đọc hiểu chất lượng kỹ thuật không?”**

> Hiện điểm kỹ thuật chỉ dựa trên khớp từ khóa trong abstract và body. Code chưa xác minh phương trình đúng, kết quả đáng tin hay phương pháp tốt.

**Nếu được hỏi: “Mỗi từ khóa xuất hiện nhiều lần có được nhiều điểm hơn không?”**

> Không. Mỗi trường hoặc mỗi nhóm tín hiệu chỉ cộng một lần. Nhiều từ loại trừ cũng chỉ làm trừ 15 điểm một lần trên thang chọn bài.

**Chuyển ý:** “Điểm chọn bài cần phân biệt với điểm abstract và trạng thái accepted.”

## Slide 10 — Phân biệt ba kết quả sàng lọc

**Lời nói:**

> Ở đây có các kết quả khác nhau cần phân biệt. Điểm chọn bài quyết định tài liệu có vượt ngưỡng lựa chọn không.
>
> Điểm abstract là một thang riêng để đo mức khớp topic: có từ lõi được 70 điểm, cộng tối đa 30 theo tỷ lệ từ ngữ cảnh, và trừ 35 nếu gặp từ loại trừ.
>
> Abstract từ 45 điểm, có DOI và thuộc journal trong allowlist sẽ nhận khuyến nghị tìm bản toàn văn hợp lệ. Hiện khuyến nghị này được ghi vào metadata.
>
> Với auto-validation hiện tại, các bản ghi đã qua bước chọn và không bị đánh dấu rút sẽ được accepted. Những điều kiện còn thiếu vẫn được ghi trong validation reasons. Vì vậy, accepted chưa có nghĩa là đã có toàn văn hay đã hoàn tất mọi kiểm chứng.

**Lưu ý khi nói:** Tiêu đề slide ghi “ba kết quả” nhưng bảng có bốn dòng. Có thể mở đầu bằng “các kết quả sàng lọc” như lời nói trên.

**Nếu được hỏi: “55 điểm là accepted luôn à?”**

> Từ 55 điểm là qua bước chọn đối với bài báo và tài liệu kỹ thuật. Auto-validation sau đó loại bản ghi bị đánh dấu rút; các bản ghi còn lại được accepted kèm cảnh báo nếu có. File chỉ được lưu khi quá trình xử lý nội dung cũng thành công.

**Nếu được hỏi: “Ngưỡng 45 có tự kích hoạt tải toàn văn không?”**

> Hiện nó tạo khuyến nghị trong metadata. Collector đã thử truy cập publisher ở bước bổ sung nội dung; chưa có một vòng tải tiếp theo được kích hoạt riêng bằng khuyến nghị đó.

**Chuyển ý:** “Các file đã thu thập sẽ được đưa qua ingestion.”

## Slide 11 — Ingestion: kiến trúc nạp dữ liệu

**Cách chỉ sơ đồ:** Manifest → Parser → Chunk + encode → Lưu + index.

**Lời nói:**

> Sau collection, dữ liệu vẫn đang ở dạng PDF hoặc HTML. Ingestion chuyển các file đó thành dữ liệu có thể tìm kiếm.
>
> Đầu tiên, hệ thống đọc manifest, lấy bản ghi mới nhất theo tài liệu và topic, kiểm tra điều kiện nạp cùng file tương ứng. Abstract accepted vẫn được sử dụng; một số loại như preprint hay bản mẫu bị chặn.
>
> Parser trích xuất nội dung văn bản từ file. Với PDF và HTML, hệ thống ưu tiên Docling và có các parser dự phòng khi cần.
>
> Sau đó văn bản được chia thành chunk. Mỗi chunk được tạo cả dense vector để tìm theo ý nghĩa và sparse vector để tìm theo từ khóa.
>
> Cuối cùng, văn bản và metadata được lưu vào PostgreSQL, còn vector được lưu vào Qdrant. SHA-256 giúp nhận diện và bỏ qua file đã nạp.

**Nếu được hỏi: “Tại sao cần chia chunk?”**

> Vì một tài liệu có nhiều nội dung. Chia chunk giúp hệ thống tìm đúng đoạn liên quan đến câu hỏi và đưa ngữ cảnh vừa đủ cho LLM. Nếu lấy cả tài liệu, ngữ cảnh có thể quá dài và chứa nhiều phần không cần thiết.

**Nếu được hỏi: “Chunk đang dài bao nhiêu?”**

> Mặc định là 512 token, overlap 64 token. Project tách theo heading Markdown trước, rồi dùng bộ chia theo câu để xử lý các phần dài. Chunk thực tế có thể ngắn hơn mức cấu hình.

**Nếu được hỏi: “Dense và sparse khác nhau thế nào?”**

> Dense dùng BGE-M3 để tìm gần về ý nghĩa, kể cả khi cách diễn đạt khác nhau. Sparse BM25 dựa vào từ khóa, hữu ích với các thuật ngữ như MMI, FDTD và insertion loss.

**Chuyển ý:** “Hai kho dữ liệu có vai trò bổ sung cho nhau.”

## Slide 12 — Kiến trúc lưu trữ

**Lời nói:**

> PostgreSQL lưu metadata tài liệu trong bảng documents và văn bản từng chunk trong bảng chunks.
>
> Qdrant lưu dense vector, sparse vector và các thông tin liên kết như doc ID, chunk index.
>
> Chunk ID trong PostgreSQL trùng với point ID trong Qdrant. Vì vậy, sau khi tìm được vector phù hợp, hệ thống dùng ID để lấy lại văn bản chunk cho bước rerank và generation.

**Nếu được hỏi: “Tại sao cần hai database?”**

> Cách thiết kế hiện tại để PostgreSQL quản lý metadata, lọc và văn bản; Qdrant phụ trách tìm kiếm vector. Qdrant cũng có khả năng lưu payload, nhưng project đang phân chia trách nhiệm theo cách này.

**Nếu được hỏi: “Có bảo đảm đồng bộ tuyệt đối không?”**

> Code có xử lý xóa bản ghi PostgreSQL vừa tạo nếu ghi Qdrant thất bại. Tuy nhiên, hai hệ thống chưa dùng giao dịch chung; vẫn cần kiểm tra trường hợp một số batch vector đã được ghi trước khi xảy ra lỗi.

**Chuyển ý:** “Sau khi nạp dữ liệu, hệ thống có thể bắt đầu truy xuất theo câu hỏi.”

## Slide 13 — Retrieval: kiến trúc truy xuất

**Lời nói:**

> Retrieval có bốn bước trên sơ đồ.
>
> Đầu tiên, PostgreSQL lọc tập tài liệu theo metadata và trả về các doc ID phù hợp.
>
> Câu hỏi được mã hóa thành dense và sparse vector. Qdrant tìm theo hai cách rồi hợp nhất thứ hạng bằng RRF, mặc định lấy tối đa 50 ứng viên.
>
> Tiếp theo, hệ thống lấy văn bản chunk từ PostgreSQL. Cross-Encoder đọc từng cặp câu hỏi và chunk để xếp hạng lại, mặc định giữ 5 đoạn cuối cho LLM.
>
> Nếu bước lọc không có tài liệu phù hợp thì hệ thống dừng sớm.

**Nếu được hỏi: “RRF là gì?”**

> RRF hợp nhất thứ hạng từ tìm kiếm dense và sparse. Nó dùng vị trí trong hai danh sách, không cộng trực tiếp điểm cosine với điểm BM25.

**Nếu được hỏi: “Tại sao cần rerank?”**

> Hybrid giúp tìm một tập ứng viên rộng. Reranker đọc trực tiếp câu hỏi cùng nội dung từng chunk để chọn đoạn sát câu hỏi hơn. Reranker tốn thời gian nên chỉ chạy trên tập ứng viên đã được thu hẹp.

**Nếu được hỏi: “Điểm rerank cao là câu trả lời đúng không?”**

> Điểm rerank phản ánh mức liên quan theo model. Nó chưa chứng minh bằng chứng đầy đủ hay câu trả lời đúng; cần đánh giá bằng câu hỏi và bằng chứng được gán nhãn.

**Chuyển ý:** “Năm chunk cuối sẽ được dùng làm ngữ cảnh cho bước tạo câu trả lời.”

## Slide 14 — Generation: từ ngữ cảnh đến trả lời

**Lời nói:**

> Generation ghép các chunk đã chọn vào prompt, đánh số nguồn theo dạng [1], [2] và kèm câu hỏi của người dùng.
>
> Prompt yêu cầu LLM chỉ dùng thông tin trong ngữ cảnh, dẫn nguồn bằng số và nói rõ khi không đủ dữ liệu.
>
> Project dùng LlamaIndex để gọi LLM qua OpenAI hoặc endpoint tương thích, ví dụ Gemini.
>
> Hiện code đã yêu cầu dẫn nguồn bằng prompt nhưng chưa tự kiểm tra từng dẫn nguồn có thực sự hỗ trợ câu trả lời hay không. Đây là một phần cần đánh giá tiếp.

**Nếu được hỏi: “Tại sao có retrieval rồi còn cần LLM?”**

> Retrieval trả về các đoạn tài liệu liên quan. LLM tổng hợp và diễn đạt những đoạn đó thành câu trả lời trực tiếp cho câu hỏi.

**Nếu được hỏi: “LLM có thể tự suy đoán dù prompt đã cấm không?”**

> Có thể. Prompt là hướng dẫn, không phải bảo đảm tuyệt đối. Cần kiểm tra độ bám bằng chứng, độ đúng dẫn nguồn và phản ứng khi thiếu dữ liệu.

**Chuyển ý:** “Từ pipeline hiện có, em tổng hợp kết quả và những giới hạn chính.”

## Slide 15 — Kết quả hiện có và giới hạn

**Lời nói:**

> Snapshot manifest được ghi trên slide có 166 bản ghi, trong đó có 153 abstract và 11 tài liệu kỹ thuật. Đây là số bản ghi theo tài liệu và topic; chưa phải số tài liệu đã được xác nhận trong database.
>
> Project đã có code cho collection, ingestion, hybrid retrieval, rerank và generation.
>
> Giới hạn lớn hiện tại là nhiều bài chỉ có abstract, thường không đủ chi tiết về phương trình hay cấu hình để tái hiện thiết kế.
>
> Về code, bộ lọc tag hiện khớp bất kỳ tag nào trong danh sách, nên khi kết hợp collection và topic có thể lọc chưa chặt. Nhãn abstract-only đã được lưu khi ingestion nhưng chưa được truyền thành trường riêng theo Candidate vào prompt.
>
> Vì vậy, em cần đánh giá chất lượng đầu cuối thay vì chỉ dựa vào việc pipeline đã chạy được.

**Nếu được hỏi: “153 cộng 11 không bằng 166?”**

> Vì hai nhóm được nêu là một phần của tổng số bản ghi, không phải toàn bộ phân loại trong manifest. Khi cần đối chiếu đầy đủ, em sẽ xem lại các nhóm còn lại trong manifest.

**Nếu được hỏi: “Có abstract thì trả lời được gì?”**

> Phù hợp hơn với giới thiệu nghiên cứu, mục tiêu, cách tiếp cận hoặc kết quả được nêu trong abstract. Với công thức thiết kế, mã mô phỏng hay thông số chi tiết, cần nguồn có nội dung tương ứng.

**Chuyển ý:** “Ngoài hỏi đáp kiến thức, hướng tiếp theo là kết nối hệ thống với môi trường mô phỏng.”

## Slide 16 — System Architecture: RAG–EDA Integration

**Lời nói:**

> Đây là hướng tích hợp dự kiến. RAG chạy trên máy macOS để cung cấp kiến thức kỹ thuật hỗ trợ thiết kế.
>
> Phía Windows chạy môi trường EDA với Lumerical. Môi trường Python và các package đã được chuẩn bị theo tiến độ hiện tại; phần PyLumerical đang được cấu hình và kiểm chứng.
>
> Hai máy dự kiến kết nối qua mạng riêng Tailscale, trao đổi bằng REST API và dữ liệu JSON. Máy chính gửi tham số thiết kế và cấu hình mô phỏng; máy Windows chạy mô phỏng rồi trả kết quả.
>
> Phần giao tiếp RAG–EDA chưa hoàn tất. Sau khi có mô phỏng ổn định mới có cơ sở phát triển vòng đánh giá và điều chỉnh tham số thiết kế.

**Nếu được hỏi: “Tailscale có chạy mô phỏng không?”**

> Tailscale cung cấp kết nối mạng riêng giữa hai máy. REST API truyền yêu cầu; Lumerical chạy mô phỏng bằng tài nguyên của máy Windows.

**Nếu được hỏi: “Dùng SSH hay REST API?”**

> REST API là cơ chế giao tiếp mô phỏng dự kiến. SSH, nếu dùng, phục vụ quản trị và debug từ xa.

**Nếu được hỏi: “RAG có thay thế Lumerical không?”**

> RAG cung cấp bằng chứng kỹ thuật để hỗ trợ đề xuất thiết kế. Lumerical dùng mô phỏng điện từ để kiểm tra hiệu năng vật lý. Kết quả vật lý vẫn cần được xác nhận bằng mô phỏng phù hợp.

**Chuyển ý:** “Từ các giới hạn và hướng tích hợp này, em đặt trọng tâm tiếp theo như sau.”

## Slide 17 — Công việc tiếp theo

**Lời nói:**

> Em sẽ tiếp tục tìm hiểu EDA Automation, đặc biệt là PyLumerical và cách điều khiển Lumerical bằng Python.
>
> Với RAG, trọng tâm tiếp theo là Evaluation. Em sẽ xây dựng bộ câu hỏi theo từng topic, kèm đáp án tham khảo và đoạn tài liệu hỗ trợ.
>
> Sau đó em kiểm tra ba việc: hệ thống có tìm đúng bằng chứng không, câu trả lời có đúng không và dẫn nguồn có hỗ trợ nội dung đã nói không.
>
> Dựa trên kết quả, em xác định vấn đề nằm ở dữ liệu, truy xuất hay generation để điều chỉnh có căn cứ.
>
> Dạ, đó là phần tiến độ hiện tại và kế hoạch tiếp theo của em. Em mong nhận được góp ý của anh về thứ tự ưu tiên đánh giá và hướng triển khai EDA.

**Nếu được hỏi: “Sẽ bắt đầu Evaluation như thế nào?”**

> Em sẽ bắt đầu với một bộ câu hỏi nhỏ được kiểm tra bằng tay, ghi rõ câu nào có đủ bằng chứng và câu nào thiếu dữ liệu. Trước tiên đo khả năng tìm đúng tài liệu, sau đó kiểm tra câu trả lời và dẫn nguồn.

**Nếu được hỏi: “Chỉ số nào đã có trong project?”**

> Script evaluate_rag.py hiện có Hit Rate@k và MRR@k theo tên file liên quan. Hit Rate cho biết bao nhiêu câu có ít nhất một kết quả đúng trong top k. MRR phản ánh vị trí kết quả đúng đầu tiên. Cần bổ sung đánh giá đoạn bằng chứng và câu trả lời để đánh giá RAG đầy đủ hơn.

## Các câu cần tránh khi trình bày

| Tránh nói | Cách nói sát trạng thái hiện tại |
|---|---|
| “Các bài đều Q1, đều đã xác minh phản biện.” | “Bài được giới hạn theo journal allowlist; chưa tự kiểm chứng Q1 theo từng năm và trạng thái phản biện của mọi bài.” |
| “Accepted nghĩa là qua mọi điều kiện.” | “Accepted hiện vẫn có thể đi cùng cảnh báo thiếu toàn văn hoặc thiếu kiểm chứng.” |
| “Điểm 88 nghĩa là chất lượng bài đạt 88%.” | “88 là điểm sàng lọc theo các quy tắc hiện có.” |
| “Rerank score cao chứng minh đáp án đúng.” | “Rerank score là tín hiệu liên quan, cần đối chiếu bằng chứng.” |
| “Có dẫn nguồn là chắc chắn đúng.” | “Cần kiểm tra nguồn có hỗ trợ từng khẳng định không.” |
| “RAG và EDA đã tích hợp hoàn chỉnh.” | “Đây là kiến trúc dự kiến; phần PyLumerical đang được cấu hình.” |
| “166 tài liệu đã có trong Qdrant.” | “166 là số bản ghi manifest trên slide; số trong database cần kiểm tra riêng.” |

## Các file chính để tra lại khi được hỏi

| Phần | File |
|---|---|
| Nguồn và điều kiện | configs/collection/sources.yaml; constraints.yaml |
| Điểm chọn tài liệu | configs/collection/scoring.yaml; src/collection/quality_scorer.py |
| Kiểm tra đầu vào | src/collection/relevance_filter.py |
| Accepted và cảnh báo | src/collection/auto_validation.py |
| Điểm abstract | src/collection/abstract_screening.py |
| Ingestion từ manifest | src/ingestion/collection.py |
| Parse, chunk, encode | src/rag/ingestion/; src/rag/embeddings/encoders.py |
| Lưu trữ | src/rag/storage/relational.py; vector.py |
| Phễu retrieval | src/rag/retrieval/funnel.py |
| Rerank | src/rag/retrieval/reranker.py |
| Tạo câu trả lời | src/rag/generation/answer.py |
| Đánh giá retrieval | scripts/evaluate_rag.py; src/retrieval/collection.py |
