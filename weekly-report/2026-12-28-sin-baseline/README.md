# Baseline mô phỏng SiN350: geometry, mode, nguồn/cổng và W/L

Ngày 28/12/2026. Người dùng cho phép tự chọn các thông số còn thiếu với điều kiện báo cáo rõ. **W và L là biến cần tìm**, không yêu cầu người dùng chốt giá trị tối ưu trước. Baseline này phục vụ khảo sát/tối ưu danh định, không phải cấu trúc process đã được mentor/foundry xác nhận.

Cập nhật sau bước baseline: đã thêm controller Supervisor DeepSeek qua tool-wrapped specialists và nối backend SiN3D. Xem [báo cáo Supervisor và lệnh chạy mới](../2026-12-28-supervisor/README.md). Các entrypoint legacy không tự đổi backend.

## Phần đã triển khai

- Workflow backend mới `meep_sin_mmi_3d`, có geometry **3D giữ đủ Si / BOX 6 µm / SiN 350 nm**, hai cổng vào, hai cổng ra, nguồn mode, PML và các mặt phẳng đo.
- Bốn stage: `geometry`, `modes`, `smoke`, `fdtd`. Stage geometry chỉ tạo object và hình layout, không cấp phát lưới 3D lớn. Stage modes giải access mode cục bộ bằng MPB qua MEEP.
- FDTD: hai kích độc lập; mỗi kích chạy reference thẳng và thiết bị, tổng cộng **4 lượt FDTD cho một bộ W/L**. Không dùng mirror symmetry để thay hai kích.
- Adapter RAG `SiNMMI3DSimulator`, remote tool `run_meep_sin_mmi_3d` và entrypoint `scripts/sin_design.py` cho plan / evaluate / BO W-L. Dùng solver target local/PC hiện có.
- Không đổi `.env`, không gọi LLM, không tự submit campaign tối ưu lớn. Luồng CTKT/Design Agent/Chainlit cũ chưa tự chuyển backend; không dùng lệnh cũ để suy ra đã chạy SiN 3D.

Profile chuẩn nằm tại [sin350_baseline.json](../../../lumerical-automation/configs/sin350_baseline.json). Profile được sao chép kèm SHA-256 vào mỗi lần setup/campaign; CLI override được lưu riêng trong actual parameters.

## Thông số từ mentor và các lựa chọn bổ sung

| Hạng mục | Giá trị/model | Nguồn/trạng thái |
| --- | --- | --- |
| Substrate | Si | Mentor |
| BOX | SiO₂, **6 µm**, z từ −6 đến 0 µm | Mentor |
| Lõi | SiN, **350 nm**, z từ 0 đến 0,35 µm | Mentor |
| Bước sóng tham chiếu | **1550 nm** | Mentor |
| W của MMI | Biến tự do **5–10 µm** | Miền tìm kiếm do tôi chọn, không phải foundry rule |
| L của MMI | Biến tự do **20–200 µm** | Miền tìm kiếm do tôi chọn, không phải dự đoán nghiệm |
| W/L khởi đầu | **6 / 40 µm** | Điểm seed để chạy phần mềm, chưa tối ưu/chưa kiểm chứng tự ảnh |
| Cladding | SiO₂ đồng nhất phía trên và hai bên | Giả định; chưa có lớp oxide hữu hạn chuyển tiếp lên air |
| Hình dạng/etch | Strip chữ nhật, etch hết 350 nm, không slab | Giả định |
| Vách/giao diện | Vách 90°, các lớp phẳng/đồng nhất | Giả định; chưa có nhám, bias, bo góc, interlayer |
| Access waveguide | Rộng **1 µm**, cùng chiều dày 350 nm | Giả định; launch/đo mode cơ bản, không khẳng định chỉ có một mode |
| Tâm cổng | Hai cổng ở **±W/4**, áp dụng ở cả hai đầu | Giả định layout kiểu general interference; theo W, chưa tối ưu offset |
| Junction/taper | Nối đột ngột, không taper | Baseline đơn giản; taper có thể thêm ở phiên bản sau |
| Phân cực | **TE-like, band 1** của access | Giả định mục tiêu TE0; kiểm tra thành phần trường/tập trung lõi trước FDTD |
| Mode window | y = min(3 µm, 0,45W); z = **3 µm**, tâm tại giữa lõi | Cửa sổ MPB cục bộ; không chứa đế Si ở xa; giả định mode cổng cô lập |
| Si | Thư viện `meep.materials.Si`, Salzberg & Villa | Model tham khảo, chưa hiệu chuẩn process |
| SiO₂ | `fused_quartz`, Malitson | Model tham khảo, chưa hiệu chuẩn BOX/cladding process |
| SiN | `Si3N4_NIR`, Luke và cộng sự | Chọn để đại diện SiN; chưa xác nhận thành phần/process |
| Tán sắc/hấp thụ | Epsilon thực lấy tại 1550 nm và **giữ cố định** trong dải | Xấp xỉ bổ sung, không tuyên bố mô phỏng tán sắc đầy đủ |
| Tính chất khác | Vật liệu tuyến tính, đẳng hướng, phi từ; không thêm hiệu ứng nhiệt | Baseline lý tưởng |
| Sweep | **1500–1600 nm, 21 mẫu đều theo tần số**, nên không đều tuyệt đối theo bước sóng | Lựa chọn khảo sát; điểm gần tâm có thể không đúng 1550 nm |
| Process variations | Chưa áp dụng | Chưa có phân bố/biên sai số; không kết luận robust/yield |

Các model thư viện tại 1550 nm cho n vật liệu: Si ≈ **3,477724**, SiO₂ ≈ **1,444024**, SiN ≈ **1,996280**. Đây không phải n_eff. Không đưa số 2,85 của mô hình 2D cũ vào baseline mới.

**Vì sao đóng băng epsilon?** Theo [giao diện EigenModeSource của MEEP](https://meep.readthedocs.io/en/stable/Python_User_Interface/#eigenmodesource), phần phân cực tán sắc không được dùng trong phép giải eigenmode nguồn. Dùng trực tiếp các model có epsilon-infinity = 1 sẽ không cung cấp đúng tương phản chiết suất cho mode. Baseline lấy epsilon tại 1550 nm và dùng cùng epsilon thực cho MPB, nguồn, phép chiếu mode và FDTD. Độ chính xác phổ rộng do xấp xỉ này vẫn cần kiểm chứng; không gọi đây là material-dispersive FDTD.

## Cấu hình số và vị trí đo

| Thông số | Mặc định | Ý nghĩa/provenance |
| --- | --- | --- |
| Mesh FDTD | **20 pixel/µm**, bước 50 nm | Khoảng 7 pixel chiều dày SiN; chưa kiểm tra hội tụ |
| Mesh mode | **32 pixel/µm** | Chưa kiểm tra hội tụ cửa sổ/lưới mode |
| PML | **1 µm**, cả sáu mặt | Profile PML mặc định MEEP; chưa kiểm tra độ dày |
| Đệm ngang | **2 µm** mỗi bên MMI, trước PML | Lựa chọn số |
| Đệm trên | **2 µm** tính từ mặt trên SiN, trước PML | Không phải chiều dày oxide chế tạo |
| Đế Si hữu hạn | **2 µm** dưới BOX, cộng thêm 1 µm PML dưới | Không phải chiều dày wafer; BOX giữ nguyên đủ 6 µm |
| Access length | **4 µm** mỗi bên ngoài MMI, trước PML | Các waveguide nối tiếp vào PML |
| Source x | `−L/2 − 4 + 1` µm | Cách biên PML bên trái vào miền vật lý 1 µm |
| Input monitor x | `source_x + 1` µm | Nằm trong access thẳng, trước MMI |
| Output monitor x | `L/2 + 1,5` µm | Cùng một mặt phẳng x cho hai cổng ra |
| Kích thước source/monitor | Cùng mode window y/z | Hai cửa sổ y không chồng nhau; chưa chứng minh thu hết đuôi mode |
| Source | Gaussian tại 1/1,55, `fwidth=0,08`, `cutoff=5` | Đơn vị tần số MEEP với chiều dài chuẩn µm; cửa sổ nguồn hữu hạn |
| Nguồn mode | Band 1, `NO_PARITY`, match frequency | Full vector; không dùng nhãn Ez/ODD_Z của 2D cũ |
| Thời gian DFT | **250 đơn vị µm/c sau khi nguồn tắt** | Khoảng 834 fs sau nguồn; cửa sổ hữu hạn, chưa temporal convergence |
| Courant | **0,5** | Vật liệu baseline không có pole tán sắc trong time stepping |
| Interface sampling | `eps_averaging=True` | Mặc định MEEP; các tham số nội bộ khác giữ mặc định MEEP 1.36.0 |
| Số ô tối đa mỗi job | **100 triệu** | Giới hạn tài nguyên do tôi chọn; không phải giới hạn vật lý |
| Timeout CLI RAG mới | **21600 s/job** | Giới hạn chờ/worker 6 giờ, không phải dự đoán thời gian chạy |

Tọa độ vật lý lấy BOX-top z=0; trước khi gửi MEEP dịch z để cell hữu hạn có tâm tại gốc. Với seed W=6/L=40, cell khoảng **50 × 12 × 12,35 µm**, khoảng **59,28 triệu ô ở resolution 20**. Chỉ sáu mảng E/H đã có cận dưới khoảng **2,65 GiB**; tổng RAM thực lớn hơn do D/B, structure, monitor và buffer. Không chạy toàn bộ BO 3D này trên Mac trong lần setup. PC cũng cần đủ RAM/thời gian cho từng candidate.

Miền W/L vật lý và giới hạn tài nguyên là hai việc khác nhau: một số điểm trong miền tìm kiếm có thể vượt 100 triệu ô. CLI ghi `resource_rejected` và không gửi solver; có thể điều chỉnh mesh/giới hạn bằng một profile khác phù hợp máy. Không tự cắt BOX để giảm tải.

## Mode và các metric

Preflight tính access band 1 trong cửa sổ oxide/SiN cục bộ, kiểm tra gate kỹ thuật: Ey chiếm >70% tích phân |E|²; lõi chiếm >25% |E|²; n_clad < n_eff < n_core. Các ngưỡng do tôi đặt để tránh launch nhầm mode, không phải specification mentor. Gate này không kiểm tra hết các mode khác hoặc chứng minh single-mode/substrate leakage.

Seed W=6/L=40 cho:

- n_eff access ≈ **1,605378**.
- Ey ≈ **91,91%** tổng |E|².
- Phần |E|² nằm trong lõi ≈ **49,75%**; đây không phải confinement theo năng lượng epsilon|E|².
- Mode window **2,7 × 3 µm**, mode resolution 32. Kết quả còn phụ thuộc cửa sổ số và cần hội tụ.

Hình: [geometry MMI và mặt cắt](../../../lumerical-automation/artifacts/sin350_baseline_v2/sin_mmi_geometry.png), [access mode](../../../lumerical-automation/artifacts/sin350_baseline_v2/access_mode.png). Geometry là hình của các block đã dựng; access mode là nghiệm MPB, không phải trường FDTD qua toàn bộ MMI.

Các mặt phẳng DFT lưu Ey/Ez/Hy/Hz. Phép chiếu vector dùng một cơ sở mode cổng chung theo +x cho cả bốn cổng và từng tần số, để pha cross/bar không phụ thuộc việc tự chọn dấu mode khác nhau ở mỗi cổng. Cơ sở được lấy mẫu lại trên lưới từng monitor để W/L không bắt buộc trùng nút lưới.

T truyền được chuẩn hóa bằng mode tới theo +x tại input plane của thiết bị. Reference thẳng dùng để kiểm tra transmission và trừ thành phần phản xạ số theo b/a; chuẩn hóa riêng b/a cũng loại phụ thuộc pha launch giữa reference/device. Chỉ xuất block S31/S41/S32/S42 và phản xạ cùng cổng R11/R22, chưa phải full S-matrix 4×4.

| Metric | Cách dùng |
| --- | --- |
| EL | −10log10(Tbar+Tcross), theo công suất **mode cơ bản** |
| Imbalance | Trị tuyệt đối 10log10(Tbar/Tcross) |
| IL | −10log10(T từng nhánh), bao gồm splitting penalty |
| BW | Dải liên tục chứa 1550 nm mà các chỉ tiêu đang áp dụng cùng đạt |
| Phase | Góc cross/bar trong cùng cơ sở mode; error so +90° chỉ là diagnostic hiện có |
| Return loss | −10log10(R cùng cổng kích), mode phản xạ cơ bản |

EL modal có thể bao gồm chuyển đổi sang mode khác, không được gọi là đo tổng hấp thụ vật liệu hoặc tổng flux. Các giá trị flux/radiation/higher-mode đầy đủ chưa được tổng hợp thành energy budget.

BO mặc định dùng EL ≤0,5 dB, imbalance ≤0,2 dB và bandwidth ≥80 nm. **Diễn giải IL<0,5 trong roadmap thành total/excess loss là giả định kỹ thuật tạm thời đã báo rõ, chưa phải mentor xác nhận lại.** IL từng nhánh/pha/RL vẫn được báo diagnostic; không tự thêm ngưỡng 4,6 dB/5°/20 dB vào objective. Hàm J tái sử dụng normalized minimax trên một cửa sổ ≥80 nm chứa tâm. J≤1 là nominal feasibility theo mô hình hiện tại, không phải signoff.

Adapter kiểm tra metadata/parameters/sample count, spectrum coverage và các gate số: tổng Tbar+Tcross+R ≤1,02, transmission reference trong [0,9;1,1]. Đây là ngưỡng diagnostic tôi chọn, không thay cho hội tụ. Geometry/mode/smoke output không được làm observation huấn luyện BO.

## Đã chạy kiểm chứng đến đâu

- Backend: **28 tests đạt**, có mode MEEP/MPB thật và kiểm tra stack, biến W/L, phép chiếu tiến/lùi, pha chung, nội suy lưới.
- RAG: bộ hồi quy cuối **303 tests + 11 subtests đạt**; bộ targeted cho integration/campaign mới **16 tests đạt** (đã nằm trong bộ hồi quy).
- Native MEEP 1.36.0: geometry + mode cho seed; smoke ngắn gồm reference/device của cả hai input, không có metric dùng để tối ưu.
- Native FDTD pipeline thật: W=5/L=2 và W=5,123/L=2,345 µm, resolution 12, 3 mẫu, pulse fwidth 0,5, DFT time 10. Đây cố ý là thiết bị ngắn/lưới thô **ngoài miền L campaign**, chỉ để thử toàn bộ đường xuất dữ liệu; không phải thiết kế ứng viên đạt target.
- Artifact của bài W/L lệch nút lưới đã qua adapter và tính đủ metric. Xem [validation.json](validation.json). J lớn ở bài thử này không phải kết quả của một campaign tối ưu.
- Đã chạy plan-only cho BO W/L; **chưa chạy campaign BO vật lý 10 vòng**, chưa gọi LLM/sub-agent hoặc benchmark chất lượng thiết kế.

Các cảnh báo MEEP về làm tròn kích thước cell theo pixel vẫn được giữ; vị trí lấy mẫu thực lấy từ metadata, không tự đoán chỉ số mảng. Chưa có mesh/PML/time/mode-window/spectral convergence, chưa đối chiếu model tán sắc/process hoặc tolerance/yield. `ready_for_signoff` luôn false.

## Hướng dẫn chạy lại

Không cần activate venv; gọi trực tiếp Python đã cài dependencies. Chọn output mới mỗi lần để giữ kết quả cũ.

**1. Xem geometry và kiểm tra mode trên Mac (nhẹ):**

```bash
cd /Users/dqbach/Downloads/ai-projects/lumerical-automation
../.venv/bin/python scripts/setup_sin_mmi.py --stage modes --output artifacts/my_sin350_modes
```

Đổi W/L bằng `--width-um` và `--length-um`. W/L này là candidate, không phải lock công nghệ. `--stage geometry` chỉ dựng layout; không cấp phát full 3D grid.

**2. Kiểm tra wiring 3D ngắn (không đánh giá CTKT):**

```bash
../.venv/bin/python scripts/setup_sin_mmi.py --stage smoke --width-um 5 --length-um 2 --resolution 12 --num-wavelengths 3 --output artifacts/my_sin350_smoke
```

**3. Xem plan W/L, chưa gọi solver:**

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
../.venv/bin/python scripts/sin_design.py --mode plan --output data/processed/design_runs/my_sin350_plan
```

**4. Khi chạy vật lý qua API local/PC:**

Dùng `scripts/solver.py local` hoặc `scripts/solver.py pc` như trước. Backend PC cần đồng bộ code/profile mới và công bố workflow `meep_sin_mmi_3d`. Với Mac local, mở API ở terminal A:

```bash
cd /Users/dqbach/Downloads/ai-projects/rag-system
../.venv/bin/python scripts/solver.py serve
```

Terminal B, một candidate đầy đủ (nặng, không phải smoke):

```bash
../.venv/bin/python scripts/sin_design.py --mode evaluate --output data/processed/design_runs/my_sin350_evaluate
```

BO tối đa 10 vòng đề xuất, gồm các điểm khởi tạo trong cùng ngân sách:

```bash
../.venv/bin/python scripts/sin_design.py --mode bayes --initial-points 4 --max-iter 10 --output data/processed/design_runs/my_sin350_bo10
```

Mỗi vòng được gửi là một job = 4 FDTD runs; tối đa 10 job nếu không early-stop/reject/fail. Điểm vượt giới hạn lưới không gửi solver và vẫn được ghi nhận là vòng đề xuất bị từ chối. Có thể dừng sớm khi nominal feasible, nhưng status là `nominal_feasible_unverified`. Lỗi mất kết nối/không rõ trạng thái job làm campaign dừng, không tự gửi lại job. Timeout mặc định lệnh mới là 6 giờ/job, chỉnh bằng `--solver-timeout`; không sửa timeout LLM trong `.env`.

Lệnh setup backend có thể chạy native trực tiếp qua `--stage fdtd` nếu không dùng API. Lệnh `sin_design.py` mới không dùng parser CTKT cũ, không hỏi n_core=2,85, không tự chuyển workflow cũ. Việc đưa contract này vào controller Design Agent/Requirement Agent cũ là bước tích hợp riêng, chưa được tuyên bố hoàn thành trong lần setup engine này.

## Bước nghiệm thu tiếp theo

Chạy baseline/campaign trên máy đủ tài nguyên; tăng mesh, PML, buffer, DFT time, mode window và mật độ phổ để kiểm tra hội tụ. Sau đó đối chiếu ảnh hưởng tán sắc/material process, tiếp tục tối ưu W/L và kiểm tra sai số chế tạo. Mỗi thay đổi công nghệ/vật liệu cần profile mới có provenance; không để optimizer đổi stack nhằm giảm J.
