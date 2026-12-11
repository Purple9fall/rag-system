# Duyệt ref_docs

Gợi ý từ chính hệ thống RAG: **chỉ tick sau khi mở tài liệu và xác nhận các gold_facts có trong đó.** Nếu không tài liệu nào chứa đáp án, ghi chú `out_of_corpus` thay vì chọn bừa.

## Q014 · fabrication_defect · medium

**Câu hỏi:** Những loại khuyết tật trên wafer nào ảnh hưởng nhiều nhất đến tổn hao truyền dẫn của ống dẫn sóng PIC?

**Đáp án nháp:** Các khuyết tật chính gồm độ nhám bề mặt và thành bên (tán xạ), hạt bụi/lỗ rỗng và khuyết tật mẫu do chế tạo, cùng khuyết tật vật liệu gây hấp thụ (ví dụ liên kết N–H trong màng SiN).

**gold_facts cần tìm thấy:** độ nhám bề mặt/thành bên gây tán xạ; hạt bụi, lỗ rỗng hoặc khuyết tật mẫu; khuyết tật hoặc tạp chất vật liệu gây hấp thụ

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q015 · fabrication_defect · hard

**Câu hỏi:** Độ nhám thành bên (sidewall roughness) gây tổn hao tán xạ như thế nào và được mô hình hóa ra sao?

**Đáp án nháp:** Nhám thành bên làm nhiễu loạn biên dạng ống dẫn sóng và gây tán xạ ra khỏi mode dẫn. Thường mô hình hóa theo Payne–Lacey với độ lệch chuẩn nhám σ và chiều dài tương quan; tổn hao tăng theo σ² và theo độ tương phản chiết suất.

**gold_facts cần tìm thấy:** tán xạ do nhiễu loạn biên dạng; mô hình Payne–Lacey với σ và chiều dài tương quan; tổn hao tăng theo σ² và độ tương phản chiết suất

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q016 · fabrication_defect · hard

**Câu hỏi:** Biến thiên độ rộng và độ dày lớp làm lệch chiết suất hiệu dụng và pha của linh kiện như thế nào?

**Đáp án nháp:** Biến thiên width/thickness làm đổi chiết suất hiệu dụng neff, gây sai pha Δφ = 2π·Δneff·L/λ; với linh kiện giao thoa (MZI, MMI) điều này dịch bước sóng làm việc hoặc lệch tỉ lệ chia.

**gold_facts cần tìm thấy:** thay đổi chiết suất hiệu dụng neff; sai pha Δφ = 2π·Δneff·L/λ; dịch bước sóng làm việc hoặc lệch tỉ lệ chia

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q017 · fabrication_defect · medium

**Câu hỏi:** Etch bias là gì và ảnh hưởng thế nào đến kích thước ống dẫn sóng sau chế tạo?

**Đáp án nháp:** Etch bias là chênh lệch giữa kích thước vẽ trong layout và kích thước thực sau in/khắc, làm ống dẫn sóng hoặc khe gap rộng hơn hay hẹp hơn thiết kế; được bù bằng hiệu chỉnh layout/PDK.

**gold_facts cần tìm thấy:** chênh lệch giữa kích thước thiết kế và thực tế; làm đổi độ rộng ống dẫn sóng hoặc gap; bù bằng hiệu chỉnh layout hoặc PDK

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q018 · fabrication_defect · medium

**Câu hỏi:** Hạt bụi và nhiễm bẩn trong quá trình chế tạo gây những dạng lỗi nào cho linh kiện PIC và ảnh hưởng ra sao đến năng suất (yield)?

**Đáp án nháp:** Hạt bụi và nhiễm bẩn gây lỗi cục bộ như đứt hoặc khuyết ống dẫn sóng, tán xạ cục bộ, che mặt nạ khắc; những lỗi chí mạng này làm giảm yield, và yield giảm khi mật độ khuyết tật và diện tích die tăng.

**gold_facts cần tìm thấy:** lỗi cục bộ: đứt/khuyết ống dẫn sóng, tán xạ; lỗi chí mạng làm giảm yield; yield phụ thuộc mật độ khuyết tật và diện tích die

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q019 · fabrication_defect · medium

**Câu hỏi:** Các phương pháp kiểm tra khuyết tật ở cấp wafer cho PIC gồm những gì?

**Đáp án nháp:** Kiểm tra bằng quang học (trường sáng/tối), SEM/CD-SEM, AFM cho độ nhám, đo độ dày bằng ellipsometry hoặc phản xạ, và các cấu trúc thử trên wafer (đường xoắn, vòng cộng hưởng) để đo tổn hao cấp wafer.

**gold_facts cần tìm thấy:** kiểm tra quang học, SEM hoặc AFM; đo độ dày bằng ellipsometry hoặc phản xạ; cấu trúc thử trên wafer để đo tổn hao

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q020 · fabrication_defect · hard

**Câu hỏi:** MMI chịu được sai lệch chế tạo về độ rộng và độ dài đến mức nào trước khi tỉ lệ chia công suất lệch đáng kể?

**Đáp án nháp:** MMI nhạy với độ rộng vì beat length tỉ lệ với bình phương độ rộng hiệu dụng; sai lệch width/length làm lệch tỉ lệ chia và tăng tổn hao dư. Mức dung sai cụ thể phụ thuộc nền vật liệu và thiết kế.

**gold_facts cần tìm thấy:** beat length tỉ lệ với We² nên nhạy với độ rộng; sai lệch width/length làm lệch tỉ lệ chia và tăng tổn hao dư; [điền số liệu dung sai cụ thể từ tài liệu]

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q021 · fabrication_defect · medium

**Câu hỏi:** Design rule check (DRC) trong PDK nhằm ngăn những lỗi chế tạo nào?

**Đáp án nháp:** DRC kiểm tra độ rộng và khoảng cách tối thiểu, bán kính uốn tối thiểu, mật độ pattern và quan hệ giữa các lớp, nhằm ngăn lỗi in/khắc và đảm bảo layout chế tạo được.

**gold_facts cần tìm thấy:** độ rộng/khoảng cách tối thiểu; bán kính uốn tối thiểu và mật độ pattern; ngăn lỗi in/khắc, đảm bảo chế tạo được

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q022 · fabrication_defect · hard

**Câu hỏi:** Các phương pháp thiết kế bền vững (robust design) để giảm độ nhạy với biến thiên chế tạo gồm những gì?

**Đáp án nháp:** Giảm độ nhạy bằng phân tích Monte Carlo/góc quy trình với biến thiên width và thickness, tối ưu có xét dung sai, chọn cấu trúc ít nhạy (ống dẫn sóng rộng, taper thoải) và bù etch bias.

**gold_facts cần tìm thấy:** phân tích Monte Carlo hoặc góc quy trình; tối ưu có xét dung sai; chọn cấu trúc ít nhạy với biến thiên

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q023 · mmi_theory · medium

**Câu hỏi:** Nguyên lý tự tạo ảnh (self-imaging) trong MMI là gì?

**Đáp án nháp:** Self-imaging là tính chất của ống dẫn sóng đa mode: trường vào được tái tạo thành một hoặc nhiều ảnh tại các khoảng cách tuần hoàn dọc theo hướng truyền, do giao thoa giữa các mode dẫn có quan hệ pha bậc hai.

**gold_facts cần tìm thấy:** trường vào tái tạo thành một hoặc nhiều ảnh; tại các khoảng cách tuần hoàn; do giao thoa giữa các mode dẫn

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q024 · mmi_theory · hard

**Câu hỏi:** Chiều dài beat length của MMI phụ thuộc thế nào vào chiết suất và độ rộng vùng đa mode?

**Đáp án nháp:** Lπ = π/(β0−β1) ≈ 4·nr·We²/(3·λ0), tỉ lệ với bình phương độ rộng hiệu dụng We của vùng đa mode và tỉ lệ nghịch với bước sóng.

**gold_facts cần tìm thấy:** Lπ = π/(β0−β1); Lπ ≈ 4·nr·We²/(3·λ0); tỉ lệ với We² và nghịch với λ0

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q025 · mmi_theory · hard

**Câu hỏi:** Giao thoa tổng quát (general interference) và giao thoa cặp (paired interference) trong MMI 2x2 khác nhau thế nào về chiều dài yêu cầu?

**Đáp án nháp:** Giao thoa tổng quát không phụ thuộc vị trí cổng vào nên cần chiều dài dài nhất (cỡ (p/N)·3Lπ). Giao thoa cặp dùng cổng vào ở vị trí đặc biệt để triệt một số mode nên ngắn hơn (cỡ (p/N)·Lπ). Giao thoa đối xứng (cổng vào ở giữa) cho chiều dài ngắn nhất.

**gold_facts cần tìm thấy:** tổng quát: không phụ thuộc vị trí cổng vào, dài nhất (≈3Lπ·p/N); cặp: cổng vào ở vị trí đặc biệt, ngắn hơn (≈Lπ·p/N); đối xứng: cổng vào ở giữa, ngắn nhất

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q026 · mmi_theory · hard

**Câu hỏi:** Chiều dài MMI để tạo ảnh đơn và tạo N ảnh được xác định như thế nào?

**Đáp án nháp:** Với giao thoa tổng quát, ảnh đơn xuất hiện tại L = p·3Lπ (p chẵn: ảnh thẳng, p lẻ: ảnh đảo gương), còn N ảnh tại L = (p/N)·3Lπ.

**gold_facts cần tìm thấy:** ảnh đơn tại L = p·3Lπ; p chẵn ảnh thẳng, p lẻ ảnh đảo gương; N ảnh tại L = (p/N)·3Lπ

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q027 · mmi_geometry · medium

**Câu hỏi:** Taper ở cổng vào/ra ảnh hưởng thế nào đến tổn hao dư và băng thông của MMI?

**Đáp án nháp:** Taper mở rộng dần cổng truy cập để giảm sai khớp mode tại mặt phân cách MMI, nhờ đó giảm tổn hao dư và cải thiện độ đồng đều và băng thông; đánh đổi là tăng chiều dài linh kiện.

**gold_facts cần tìm thấy:** taper giảm sai khớp mode; giảm tổn hao dư, cải thiện đồng đều và băng thông; đánh đổi bằng chiều dài tăng

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q028 · mmi_geometry · hard

**Câu hỏi:** Khoảng cách cổng (port spacing) và vị trí cổng ảnh hưởng thế nào đến tỉ lệ chia và imbalance của MMI?

**Đáp án nháp:** Cổng ra phải đặt đúng vị trí ảnh do tự tạo ảnh quyết định; lệch vị trí hoặc khoảng cách làm tăng imbalance và tổn hao, còn khoảng cách quá nhỏ gây ghép giữa các ống dẫn sóng truy cập.

**gold_facts cần tìm thấy:** cổng đặt tại vị trí ảnh; lệch vị trí làm tăng imbalance và tổn hao; khoảng cách quá nhỏ gây ghép giữa các cổng

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q029 · sin_platform · medium

**Câu hỏi:** Chiết suất của SiN và SiO2 cùng độ tương phản chiết suất ảnh hưởng thế nào đến giam hãm mode?

**Đáp án nháp:** SiN có chiết suất khoảng 2,0 còn SiO2 khoảng 1,45; độ tương phản vừa phải, thấp hơn silicon, nên giam hãm yếu hơn: mode lớn hơn, bán kính uốn lớn hơn và ít nhạy với độ nhám hơn.

**gold_facts cần tìm thấy:** SiN ≈ 2,0 và SiO2 ≈ 1,45; tương phản vừa phải, thấp hơn silicon; giam hãm yếu hơn: mode lớn, bán kính uốn lớn

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q030 · sin_platform · hard

**Câu hỏi:** Các nguồn tổn hao chính của ống dẫn sóng SiN là gì và cách giảm chúng?

**Đáp án nháp:** Nguồn tổn hao chính gồm hấp thụ do liên kết N–H/Si–H (nhất là màng PECVD), tán xạ thành bên và rò xuống đế khi BOX mỏng. Giảm bằng màng LPCVD, ủ nhiệt, khắc mịn hơn và BOX đủ dày.

**gold_facts cần tìm thấy:** hấp thụ do liên kết N–H hoặc Si–H; tán xạ thành bên; rò xuống đế khi BOX mỏng; giảm bằng LPCVD/ủ nhiệt, khắc mịn, BOX dày

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q031 · sin_platform · medium

**Câu hỏi:** Lớp BOX (buried oxide) và độ dày của nó ảnh hưởng thế nào đến tổn hao rò xuống đế?

**Đáp án nháp:** BOX cách ly mode dẫn khỏi đế silicon chiết suất cao; BOX quá mỏng làm đuôi evanescent rò xuống đế gây tổn hao, nên cần độ dày đủ lớn (cỡ µm) tùy mức giam hãm mode.

**gold_facts cần tìm thấy:** BOX cách ly mode khỏi đế silicon; BOX mỏng làm đuôi evanescent rò xuống đế; độ dày cần thiết phụ thuộc mức giam hãm mode

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q032 · sin_platform · medium

**Câu hỏi:** Vì sao SiN phù hợp cho PIC ở bước sóng nhìn thấy và hồng ngoại gần so với silicon?

**Đáp án nháp:** SiN trong suốt từ vùng khả kiến đến hồng ngoại gần trong khi silicon hấp thụ ở bước sóng dưới khoảng 1,1 µm; SiN cũng ít hấp thụ hai photon và hạt tải tự do, hệ số nhiệt-quang thấp hơn.

**gold_facts cần tìm thấy:** SiN trong suốt từ khả kiến đến hồng ngoại; silicon hấp thụ dưới khoảng 1,1 µm; ít hấp thụ hai photon, nhiệt-quang thấp hơn

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q033 · solver · hard

**Câu hỏi:** Sơ đồ Yee rời rạc hóa phương trình Maxwell theo thời gian trong FDTD như thế nào?

**Đáp án nháp:** Yee dùng lưới so le: các thành phần E và H lệch nhau nửa ô không gian và nửa bước thời gian (leapfrog), dùng sai phân trung tâm để cập nhật E từ curl H rồi H từ curl E.

**gold_facts cần tìm thấy:** lưới so le E và H; cập nhật leapfrog lệch nửa bước thời gian; sai phân trung tâm

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q034 · solver · medium

**Câu hỏi:** Điều kiện ổn định Courant trong FDTD là gì?

**Đáp án nháp:** Δt ≤ 1/(c·√(1/Δx² + 1/Δy² + 1/Δz²)); đảm bảo thông tin không lan quá một ô lưới trong một bước thời gian, giữ ổn định số.

**gold_facts cần tìm thấy:** Δt ≤ 1/(c·√(1/Δx²+1/Δy²+1/Δz²)); sóng không đi quá một ô lưới mỗi bước thời gian

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q035 · solver · hard

**Câu hỏi:** So sánh FDTD và EME về độ chính xác và thời gian tính cho cấu trúc dài như MMI.

**Đáp án nháp:** FDTD là toàn sóng miền thời gian, một lần chạy cho dải bước sóng rộng nhưng nặng với cấu trúc dài. EME khai triển theo mode nên rất hiệu quả cho cấu trúc dài, biến đổi chậm như MMI và taper, nhưng phụ thuộc số mode và kém phù hợp khi hình học đổi đột ngột.

**gold_facts cần tìm thấy:** FDTD toàn sóng, băng rộng, nặng với cấu trúc dài; EME hiệu quả cho cấu trúc dài biến đổi chậm; EME phụ thuộc số mode, kém với hình học đột ngột

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q036 · solver · medium

**Câu hỏi:** varFDTD khác FDTD 3D ở điểm nào và khi nào nên dùng?

**Đáp án nháp:** varFDTD quy bài toán 3D về 2D bằng chiết suất hiệu dụng (2,5D) nên nhanh hơn nhiều FDTD 3D, nhưng kém chính xác với cấu trúc tương phản cao hoặc biến đổi theo phương đứng; dùng cho thiết kế và quét nhanh rồi kiểm chứng bằng FDTD 3D.

**gold_facts cần tìm thấy:** quy 3D về 2D bằng chiết suất hiệu dụng; nhanh hơn FDTD 3D; kém chính xác với tương phản cao hoặc biến đổi đứng

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q037 · solver · hard

**Câu hỏi:** Hội tụ lưới (mesh convergence) và điều kiện biên PML ảnh hưởng thế nào đến kết quả S-parameter?

**Đáp án nháp:** Phải làm mịn lưới đến khi S-parameter ổn định; lưới thô gây tán sắc số và sai số về pha và tổn hao. PML đặt quá gần hoặc quá ít lớp gây phản xạ giả, làm gợn và sai kết quả truyền qua.

**gold_facts cần tìm thấy:** làm mịn lưới đến khi S-parameter hội tụ; lưới thô gây tán sắc số; PML kém gây phản xạ giả

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q038 · metric · medium

**Câu hỏi:** Insertion loss và excess loss của bộ chia công suất MMI được định nghĩa như thế nào?

**Đáp án nháp:** Insertion loss = −10·log10(P_ra/P_vào) cho một cổng; excess loss của bộ chia = −10·log10(tổng công suất các cổng ra/P_vào), tức loại phần chia công suất lý tưởng.

**gold_facts cần tìm thấy:** IL = −10·log10(P_ra/P_vào); EL = −10·log10(ΣP_ra/P_vào)

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q039 · metric · medium

**Câu hỏi:** Imbalance giữa hai cổng ra của MMI được tính thế nào?

**Đáp án nháp:** Imbalance là chênh lệch công suất giữa hai cổng ra tính theo dB, 10·log10(P1/P2); bằng 0 dB với bộ chia 50/50 lý tưởng.

**gold_facts cần tìm thấy:** chênh lệch công suất hai cổng ra theo dB; 0 dB khi chia 50/50 lý tưởng

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q040 · metric · easy

**Câu hỏi:** S21 và S31 biểu diễn đại lượng gì trong mô phỏng MMI?

**Đáp án nháp:** Sij là hệ số truyền biên độ từ cổng j sang cổng i; S21 và S31 là truyền từ cổng vào 1 sang hai cổng ra, và |S|² là hệ số truyền công suất.

**gold_facts cần tìm thấy:** Sij là truyền biên độ từ cổng j sang cổng i; S21 và S31 là truyền từ cổng vào sang hai cổng ra; |S|² là truyền công suất

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q041 · metric · medium

**Câu hỏi:** Băng thông quang của MMI được xác định như thế nào?

**Đáp án nháp:** Băng thông quang là dải bước sóng mà chỉ tiêu (excess loss hoặc imbalance) còn nằm trong ngưỡng quy định, xác định bằng quét bước sóng.

**gold_facts cần tìm thấy:** dải bước sóng mà chỉ tiêu nằm trong ngưỡng; xác định bằng quét bước sóng

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q042 · coupler · hard

**Câu hỏi:** Chiều dài ghép (coupling length) của directional coupler phụ thuộc thế nào vào gap và độ rộng ống dẫn sóng?

**Đáp án nháp:** Lc = π/(2κ) = λ/(2(n_chẵn − n_lẻ)). κ giảm theo hàm mũ khi gap tăng nên Lc dài hơn; ống dẫn sóng rộng hơn giam hãm tốt hơn, ghép yếu hơn nên Lc cũng dài hơn.

**gold_facts cần tìm thấy:** Lc = π/(2κ) = λ/(2(n_chẵn−n_lẻ)); gap tăng thì κ giảm theo hàm mũ, Lc dài hơn; độ rộng lớn hơn thì ghép yếu hơn, Lc dài hơn

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q043 · coupler · hard

**Câu hỏi:** Lý thuyết mode ghép (coupled-mode theory) mô tả trao đổi công suất giữa hai ống dẫn sóng ra sao?

**Đáp án nháp:** CMT dùng hai phương trình vi phân ghép biên độ hai mode qua hệ số κ. Khi đồng pha, P2(z) = sin²(κz), chuyển hoàn toàn tại z = π/(2κ); lệch pha δ giới hạn công suất chuyển tối đa còn κ²/(κ²+δ²).

**gold_facts cần tìm thấy:** phương trình ghép biên độ với hệ số κ; P2(z) = sin²(κz), chuyển hoàn toàn tại π/(2κ); lệch pha giới hạn công suất chuyển tối đa

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q044 · eda_automation · medium

**Câu hỏi:** Quy trình điều khiển Lumerical bằng Python (lumapi/PyLumerical) để dựng cấu trúc, chạy mô phỏng và đọc kết quả gồm những bước nào?

**Đáp án nháp:** Khởi tạo phiên qua lumapi (lumapi.FDTD() hoặc MODE()), dựng cấu trúc, nguồn, monitor bằng lệnh add*/set, gọi run(), rồi lấy kết quả bằng getresult/getdata và đóng phiên.

**gold_facts cần tìm thấy:** khởi tạo phiên qua lumapi; dựng cấu trúc, nguồn, monitor bằng add/set; run() rồi getresult/getdata

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q045 · eda_automation · medium

**Câu hỏi:** GDSFactory dùng để tham số hóa hình học MMI và PIC như thế nào?

**Đáp án nháp:** Hình học được tham số hóa bằng hàm với decorator @gf.cell nhận các tham số như width, length, gap; linh kiện gồm polygon, port và tham chiếu, xuất ra GDS, có PDK/cross-section và linh kiện dựng sẵn như mmi1x2.

**gold_facts cần tìm thấy:** hàm tham số hóa với @gf.cell; polygon, port và tham chiếu; xuất GDS; có PDK và linh kiện dựng sẵn

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q046 · eda_automation · medium

**Câu hỏi:** Làm sao thực hiện quét tham số tự động (parameter sweep) trong Lumerical bằng script?

**Đáp án nháp:** Dùng vòng lặp trong script: set tham số, run, lấy kết quả và lưu; hoặc dùng đối tượng sweep có sẵn (addsweep, addsweepparameter, addsweepresult, runsweep).

**gold_facts cần tìm thấy:** vòng lặp: set tham số, run, lấy kết quả; hoặc dùng sweep có sẵn (addsweep, runsweep)

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q047 · optimization · hard

**Câu hỏi:** Tối ưu Bayesian được áp dụng thế nào cho thiết kế linh kiện quang tử và hàm mục tiêu thường gồm gì?

**Đáp án nháp:** Dùng mô hình xác suất (thường Gaussian Process) xấp xỉ hàm mục tiêu từ ít mô phỏng, rồi hàm thu nhận (EI hoặc UCB) chọn điểm mô phỏng kế tiếp; phù hợp khi mô phỏng tốn kém. Hàm mục tiêu thường gồm excess loss, imbalance, băng thông và phạt ràng buộc.

**gold_facts cần tìm thấy:** mô hình xác suất (Gaussian Process); hàm thu nhận EI hoặc UCB chọn điểm kế tiếp; mục tiêu gồm tổn hao, imbalance, băng thông

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q048 · optimization · medium

**Câu hỏi:** Những thuật toán trong scipy.optimize nào phù hợp để tối ưu tham số hình học PIC?

**Đáp án nháp:** minimize với Nelder–Mead hoặc Powell (không cần đạo hàm); L-BFGS-B/SLSQP hỗ trợ biên và ràng buộc nhưng cần gradient (sai phân hữu hạn); differential_evolution hoặc dual_annealing cho tối ưu toàn cục. Mô phỏng tốn kém và nhiễu nên ưu tiên phương pháp không cần đạo hàm hoặc toàn cục.

**gold_facts cần tìm thấy:** Nelder–Mead hoặc Powell không cần đạo hàm; L-BFGS-B/SLSQP có biên/ràng buộc nhưng cần gradient; differential_evolution/dual_annealing cho toàn cục

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q049 · surrogate · hard

**Câu hỏi:** Surrogate model (Gaussian Process, mạng nơ-ron) cho linh kiện PIC được đánh giá bằng MAE, RMSE và R2 như thế nào?

**Đáp án nháp:** Surrogate dự đoán chỉ tiêu (truyền qua, tổn hao) từ tham số hình học, huấn luyện trên dữ liệu mô phỏng. MAE = trung bình |y−ŷ|, RMSE = căn trung bình (y−ŷ)², R² = 1 − SS_res/SS_tot; đánh giá trên tập kiểm tra hoặc cross-validation, GP còn cho độ bất định.

**gold_facts cần tìm thấy:** dự đoán chỉ tiêu từ tham số hình học; MAE, RMSE đo sai số; R² đo phương sai giải thích; đánh giá trên tập kiểm tra hoặc cross-validation

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)

## Q050 · optimization · hard

**Câu hỏi:** DOE và tối ưu đa mục tiêu (Pareto) được dùng thế nào trong thiết kế MMI?

**Đáp án nháp:** DOE lấy mẫu có hệ thống các biến width, length, taper (factorial, Latin hypercube) để xây đáp ứng và độ nhạy. Các mục tiêu xung đột (tổn hao, imbalance, băng thông, kích thước) cho ra Pareto front gồm các thiết kế không bị trội.

**gold_facts cần tìm thấy:** DOE lấy mẫu có hệ thống biến width/length/taper; mục tiêu xung đột: tổn hao, imbalance, băng thông, kích thước; Pareto front gồm các thiết kế không bị trội

- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)
