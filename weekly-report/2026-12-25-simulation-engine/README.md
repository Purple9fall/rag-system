# Xây dựng engine mô phỏng SiN MMI — bản tổng hợp

Ngày 25/12/2026. Đối chiếu code hiện tại. Đây là tài liệu hiện trạng và việc cần làm, không phải thông báo engine 3D đã triển khai.

## 1. Đích đến

Input: technology stack + geometry + nguồn/mode + measurement + numerical settings.
Output: cấu hình thực tế, vật liệu/nguồn dữ liệu, mode, complex S-parameters theo phạm vi đo, power spectra, IL/EL/imbalance/bandwidth, diagnostics, trường điện từ và kết quả kiểm chứng.

Bài toán mentor: 2×2 3-dB MMI, Si substrate, BOX SiO2 6 µm, lõi SiN 350 nm, λc=1550 nm. Hai biến thiết kế tối thiểu W_MMI và L_MMI; taper/gap có thể mở rộng. Có mục tiêu nominal và fabrication robustness.

Phân biệt ba lớp phần mềm:

- Engine: dựng vật liệu/geometry, nguồn, miền mô phỏng, monitors, chạy solver và xuất dữ liệu thô.
- Experiment runner: sweep/DOE, tối ưu, tolerance, convergence; gọi engine nhiều lần.
- Orchestrator/agent: chọn thí nghiệm và đọc phản hồi; không thay thế engine vật lý.

## 2. Hiện có gì?

| Thành phần | Đã có | Giới hạn |
|---|---|---|
| Hạ tầng solver | REST API, schema, job queue/subprocess, logs/artifacts, local Mac/PC routing | Chưa chứng minh license PC hiện sẵn; cần health check lúc chạy |
| MEEP MMI 2x2 | Geometry mặt bằng, nguồn mode, hai input kích độc lập, waveguide reference riêng | 2D x–y, Ez/ODD_Z, nền đồng nhất; chưa dựng chiều đứng |
| Công suất/pha | T31/T41/T32/T42, forward fundamental-mode block S31/S32/S41/S42, phase | Chưa full complex 4-port S-matrix; reflection hiện same-port flux |
| Dữ liệu | JSON, PNG, raw reference/incident/output/reflected flux, dft_time và provenance | Chưa có data schema full-stack 3D và cross-section slices |
| Lumerical | MODE cross-section workflow có height/material; silicon-waveguide workflow có tùy chọn 3D | Các workflow riêng này chưa phải MMI đúng stack SiN350/BOX6/Si |
| TechnologyStack | Khai báo stack mentor, unknowns, source/calibration, gate không cho giả danh đã hiệu chuẩn | Metadata/gate chưa dựng lớp hoặc tự tính n_eff; hiện dành cho reduced 2D |
| Verification runner | Agents có base/fine/PML/time/spectral jobs và kiểm tra dữ liệu | Protocol reduced-2D; chưa final full-stack verification |
| Experiments | W/L BO, DOE, surrogate baseline, geometric tolerance, benchmark tools | Chưa dataset/optimum/robustness vật lý của stack mentor |

Điểm quan trọng: engine MEEP vẫn dùng cell z=0 và mp.Medium(index=...). Ba lớp Si/SiO2/SiN chưa có geometry đứng. Điền thickness trong technology JSON chưa làm trường điện từ thay đổi theo thickness.

## 3. Cần xây gì cho engine đúng stack?

### A. Geometry và hệ tọa độ

Chọn quy ước thống nhất: x là hướng truyền, y là hướng ngang, z là chiều đứng. Ghi quy ước này vào mọi artifact.

- Si substrate dưới BOX; BOX dày 6 µm; SiN dày 0.35 µm có footprint MMI và cổng; vùng phía trên theo upper cladding.
- Parameterize W_MMI, L_MMI, access widths, port offsets/gap và taper nếu bật. Định nghĩa gap là khoảng mép hay tâm để tránh nhập nhằng.
- Chiều dày và khoảng đệm của miền Si substrate là cấu hình cắt miền tính, không được nhầm là độ dày wafer mentor đã quy định.
- Kiểm tra overlap, port clearance, connectivity, mặt cắt và geometry preview trước khi chạy.
- Có thể viết builder này ngay; không cần chờ định nghĩa IL hay process tolerances.

### B. Vật liệu

- Tách material n(λ)+k(λ) của SiN, SiO2, Si khỏi mode n_eff.
- Ghi nguồn, phiên bản, miền bước sóng/đơn vị, process áp dụng; không tự chọn bộ hệ số chỉ vì tên là SiN.
- Nếu chạy thử không tán sắc hoặc không hấp thụ: phải gắn nhãn giả định và không gọi là material model đã xác nhận.
- 3D dùng material model trực tiếp. Chỉ luồng EIM/reduced-2D cần thêm bước tìm chiết suất tương đương và kiểm chứng giảm chiều.
- Không bắt engine 3D phải có một n_eff đầu vào mới cho chạy: n_eff của guided mode thường là kết quả bài toán mode.

### C. Mode và nguồn

- Giải mode mặt cắt access waveguide trên stack đã dựng, nhận diện TE-like/TM-like và mode order theo tiêu chí công bố.
- Kiểm tra mode tồn tại, confinement, số mode và convergence. Không coi eig_band=1 tự động là TE0 mong muốn ở mọi geometry.
- Nguồn broadband phát mode được chọn; reference plane và normalization cố định theo contract.
- Kích từng input độc lập để lấy phản hồi thiết bị. Trường hợp hai input coherent là thí nghiệm riêng khi cần.
- Không chép nguyên Ez/ODD_Z của bài 2D để gắn nhãn TE của stack 3D.

### D. Miền mô phỏng và cấu hình số

- Dựng 3D cell, khoảng đệm và PML theo các hướng; không kết thúc lớp vật liệu sai ở biên.
- Chọn mesh đủ mô tả lớp 350 nm, interfaces và chi tiết nhỏ, rồi kiểm tra hội tụ; không bê nguyên 20 px/µm rồi coi là đủ cho 3D.
- Chọn thời gian chạy/điều kiện tắt trường, theo dõi convergence của DFT và công suất.
- Thiết kế sweep bước sóng chứa 1550 nm và dải mục tiêu; ghi tần số/bước sóng thực tế thay vì chỉ tên dải.
- Benchmark thời gian/RAM trên máy hiện có trước campaign. Dựng đầy đủ BOX6 là điểm xuất phát đúng đề; nếu cắt miền hoặc giảm mô hình để tiết kiệm phải chứng minh sai số, không tự bỏ substrate/BOX.

### E. Monitors và dữ liệu

- Mode monitors tại cổng thẳng, cùng quy ước hướng và reference planes; đủ khoảng để kiểm tra ổn định khi dịch monitor.
- Xuất complex coefficients, forward/backward mode powers và raw flux/reference. Ghi port mapping rõ: hệ hiện tại input1/2, output3/4.
- Full 4-port S chỉ được công bố khi có đủ phép kích/đo. Có thể dùng forward block cho bước đầu nhưng phải ghi scope.
- Bổ sung các phép đo radiation/backward cần thiết trước khi nói đóng được energy budget; không dùng riêng R11 same-port để đại diện mọi phản xạ.
- Lưu geometry preview, lát cắt x–y/x–z/y–z có vị trí, trường và dữ liệu nền để phát hiện dựng sai stack.

### F. Metrics và acceptance

Định nghĩa theo công suất đã chuẩn hóa:

- IL nhánh = −10 log10(T_nhánh).
- EL/tổng excess loss = −10 log10(T_bar+T_cross).
- Imbalance = |10 log10(T_bar/T_cross)|.
- Bandwidth = khoảng bước sóng liên tục theo quy tắc đã chốt mà các điều kiện đều đạt; các mẫu rời rạc chỉ cho bằng chứng hữu hạn.

Báo cả hai input và trường hợp xấu hơn. Phân biệt flux với fundamental-mode power. Không dùng gain/loss bất thường sau clipping như kết quả hợp lệ.

Target PDF mẫu: IL<0.5dB, imbalance<0.2dB, BW≥80nm. Cần làm rõ chữ IL: chia đôi lý tưởng có IL nhánh≈3.01dB nên không thể âm thầm áp IL nhánh<0.5dB cho 50:50 thụ động.

### G. Xác minh và fabrication

- Baseline đối chứng waveguide thẳng, symmetry theo cấu trúc và các phép kiểm tra nguồn/normalization.
- Convergence theo mesh, thời gian, PML, domain padding, mode basis và monitor placement; spectral sampling đủ phát hiện đặc trưng quan trọng.
- Physical consistency: passivity/energy accounting trong phạm vi đo; reciprocity khi đã có đủ ports và vật liệu phù hợp; không giả rằng forward block đủ kiểm tra toàn bộ.
- Tối thiểu W/L sweep trước tối ưu dài; lưu thất bại, runtime và metadata.
- Tolerance ΔW/Δt/Δgap hoặc etch bias: phải thay geometry/material đúng nghĩa. Δt cần engine dựng chiều đứng hoặc mô hình giảm chiều đã hiệu chuẩn theo thickness; không sửa tùy ý n_core.
- So nominal và robust candidates trên cùng tập process cases. Chỉ nói yield khi phân bố xác suất đã có căn cứ.

## 4. Tách điều đã biết, điều cần hỏi và lựa chọn kỹ thuật

| Nội dung | Trạng thái / ai quyết định |
|---|---|
| Topology, Si substrate, BOX6, SiN350, λc1550 | Mentor đã cho; đưa trực tiếp vào builder |
| Upper cladding: air/SiO2/khác và độ dày | Hỏi mentor; có thể chạy cả hai case minh họa nhưng không coi một case là chính thức |
| TE0/TM0/cả hai | Hỏi mentor; engine nên có option |
| Dataset quang học của SiN/process/PDK | Xin mentor hoặc đề xuất nguồn để duyệt; không bịa coefficients |
| Access waveguide width, taper/gap bounds, footprint/design rules | Hỏi constraint thực tế; W/L tự do trong miền có căn cứ |
| Nghĩa IL, công thức imbalance, scope metric | Chốt với mentor, giữ nguyên yêu cầu gốc và ghi interpretation |
| BW80: centered 1510–1590 hay cửa sổ chứa1550; metrics áp trong dải | Hỏi mentor |
| Biên/phân bố fabrication và tiêu chí robust | Hỏi mentor; chưa có thì chỉ xây framework |
| Solver cuối chấp nhận, baseline đối chứng, tài nguyên/license | Mentor/nhóm xác nhận; MEEP được dùng để triển khai/test trong lúc chờ |
| Mesh/PML/domain/time/monitor offsets/spectral samples | Người triển khai chọn ban đầu và chứng minh hội tụ; không cần hỏi mentor từng số |
| Chọn optimizer, dữ liệu JSON/CSV, logging, tests | Người triển khai làm, đánh giá bằng benchmark |
| Tiêu chí sai số numerical để nghiệm thu cuối | Đề xuất rồi thống nhất; 0.05dB hiện tại là lựa chọn dự án, chưa phải yêu cầu mentor |

## 5. Thứ tự thực hiện đề xuất

1. Viết schema + 3D geometry builder của stack đã biết, các option chưa chốt có nhãn rõ; xuất preview và cross-section. Gate physical acceptance tách khỏi quyền chạy exploratory case.
2. Chốt nguồn vật liệu, upper cladding và polarization; chạy mode cross-section, reference waveguide và một baseline MMI 3D.
3. Kiểm tra normalized S/power/metrics và convergence; đo chi phí máy thật.
4. Tạo W/L sweep nhỏ. Chọn vùng hợp lệ; có thể hiệu chuẩn mô hình nhanh nếu chi phí full 3D lớn.
5. Nối agent/BO vào cùng engine API; so với sweep cùng CTKT/fidelity/budget.
6. Chạy tolerance/robust analysis theo thông số mentor và xác minh độc lập candidate cuối.

## 6. Khi nào gọi là hoàn thành engine?

Không chỉ là có hình trường. Cần: dựng đúng stack được khai báo; nguồn đúng mode; data và normalization kiểm tra được; metrics định nghĩa rõ; convergence và model scope có bằng chứng; một người khác chạy lại được từ config và tái tạo kết quả trong dung sai đã công bố.

Hiện trạng: có nền automation và engine MMI2D; chưa có engine MMI3D full-stack này. Các tests pass và generic smoke trước đây xác nhận phần mềm tương ứng, không thay thế bằng chứng đúng stack.

## 7. Các file chính để đọc

- Backend MMI: lumerical-automation/src/eda_automation/solvers/meep/engine.py (đường dẫn tính từ workspace root).
- Workflow/schema: lumerical-automation/src/eda_automation/workflows/meep_waveguide.py.
- Stack gate: rag-system/src/rag/orchestration/eda/technology.py.
- Verification: rag-system/src/rag/orchestration/design_verification.py.
- MODE và silicon_waveguide là workflow khác; không nhầm với MMI3D đã hoàn thiện.
