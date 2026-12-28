# Sửa lệch roadmap — 25/12/2026

Đã sửa phần mềm có thể làm độc lập với quyết định của mentor. Chưa tạo hoặc chứng nhận thiết kế SiN đạt target. Stack Si/BOX6µm/SiN350nm/1550nm được khai báo; các unknown physics vẫn chặn profile mentor.

## Thay đổi

| Nhóm | Kết quả |
|---|---|
| Technology | TechnologyStack + file configs/design/mentor_sin350.json: stack bắt buộc, upper cladding/polarization/material/calibration/định nghĩa loss/confirmed. Chưa xác nhận thì từ chối chạy profile này. Mapping mode 3D sang reduced Ez phải có nguồn. |
| Generic 2D | Giữ để hồi quy và thử phần mềm, có cảnh báo rõ. n=2.85 không được coi là SiN đã hiệu chuẩn. Không tự chọn optical constants mới. |
| Target | Profile mentor kiểm tra imbalance <=0.2dB, bandwidth >=80nm, stack đúng và EL<=0.5dB khi loss được xác nhận là excess_total. per_branch<0.5 cần làm rõ, không tự sửa nghĩa. |
| BO | Biến động theo bounds, W/L có thể tối ưu; các biến fixed không vào GP. Agent BO yêu cầu W/L bounds, giữ lịch sử compatible theo vật liệu/fidelity/interface và loại geometry trùng. Không reset GP dataset mỗi lần gọi tool. |
| Metrics | Ghi định nghĩa IL nhánh/EL/imbalance và bảng cổng; flux/modal vẫn tách biệt. S block thuận không bị gọi là full S-matrix. |
| Backend | dft_time truyền từ client qua schema đến engine và artifact. Giữ raw reference/incident/output/reflected flux. Bỏ clipping T; invalid reference/negative T/overshoot bị báo lỗi. Chưa đo toàn bộ radiation/backward ports nên không giả vờ có full energy closure. |
| Verification | Agents reserve 5 runs: base/fine/PML/time/spectral. Kiểm tra cùng geometry, artifact provenance, CTKT, deltas và apparent gain. Legacy API plan ba run giữ scope legacy rõ. Không cấp full-stack/fabrication verification. |
| DOE | Grid sweep W/L/biến geometry, budget cap, JSONL và CSV với failed/invalid cases, runtime, config. |
| Surrogate | Quadratic ridge baseline, giữ test split riêng, chống duplicate leakage/mixed model conditions, MAE/RMSE/R² và thời gian fit/inference/solver. Không giả là neural model hay đã đủ chính xác vật lý. |
| Tolerance | 2–3 biến geometry với offsets do người dùng cung cấp; corners, worst J, corner pass fraction, so sánh candidates. Không gọi pass fraction là statistical yield. Δthickness/etch bị từ chối khi chưa có stack-aware calibration. |
| Benchmark | CLI chạy sweep/BO/random, đọc datasets cùng fidelity/scope/budget để so feasible/bestJ/runtime; không tự hứa speedup. |
| Accounting | usage_metadata/token_usage từng model, kể cả intake được bọc cùng client; provider không báo thì ghi unreported_calls. Chi phí chỉ tính khi có giá input/output do người dùng khai báo, chưa tính cache/reasoning riêng nếu provider không tách. |
| UI/CLI | Chainlit chọn bo hoặc agents, technology JSON và quyền autorun campaign có budget. Agents mode cần bật explicit autorun sau xác nhận CTKT; PLAN dùng controller bo. CLI có --technology-file và per-candidate --human-approval. |
| Reproducibility | Hash CTKT, technology file, configs, raw solver artifacts, history, token usage và ảnh solver trong report. Bổ sung fix Windows→WSL path cross-platform và cập nhật mocks phép đo reflection. |

## Kiểm chứng đã chạy

- rag-system: 294 tests + 11 subtests pass; kết quả được lưu trong evidence/rag-tests.txt.
- lumerical-automation: 18 tests pass.
- MEEP native generic smoke: 16.28s, dft_time=100, dữ liệu raw flux tồn tại, validation_scope=generic_2d. Đây là smoke cơ chế, không kiểm tra hội tụ/target SiN.
- Synthetic DOE 16 geometry; train surrogate hold-out; BO 4 lượt qua CLI. Artifacts có trong evidence/software-*. Không dùng MAE/EL synthetic để nghiệm thu thiết kế vật lý.
- Chưa gọi model trả phí hoặc chạy một campaign SiN350 mới; chưa có dữ liệu mentor để xác minh calibration/process model.

## Lệnh chạy lại

Từ rag-system, không cần activate venv:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python scripts/design_experiments.py sweep --config configs/design/software_doe_example.json --output data/processed/experiments/software_doe_run1
```

Thư mục output phải mới. File config surrogate:

```json
{"dataset":"data/processed/experiments/software_doe_run1/dataset.jsonl","seed":0,"features":["mmi_width_um","mmi_length_um"],"target":"excess_loss_db_worst"}
```

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python scripts/design_experiments.py surrogate --config path/to/surrogate.json --output data/processed/experiments/surrogate_run1
```

BO/random dùng cùng config spec/backend/power_scope/budget, thay axes bằng bounds:

```json
{"bounds":{"mmi_width_um":[3,4.5],"mmi_length_um":[18,24]},"initial_points":4,"seed":0}
```

Đoạn trên là phần cần thêm vào config đầy đủ, không phải config standalone. Benchmark/compare dùng:

```json
{"datasets":{"sweep":"path/to/sweep/dataset.jsonl","bo":"path/to/bo/dataset.jsonl"}}
```

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python scripts/design_experiments.py benchmark --config path/to/benchmark.json --output data/processed/experiments/benchmark_run1
```

Tolerance dùng mode tolerance và variations, ví dụ minh họa đơn vị (không phải thông số process đã xác nhận):

```json
{"variations":{"mmi_width_um":[-0.01,0,0.01],"wg_width_nm":[-10,0,10]}}
```

Chạy riêng từng candidate bằng spec.device, sau đó mode compare để xếp hạng worst-case. Candidate geometry khóa trong CTKT cần cơ chế process validation riêng trước khi chạy variations trên production.

Profile mentor khi đủ dữ liệu và đã được xác nhận:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python scripts/lc_design.py --controller agents --backend meep --power-scope modal --technology-file configs/design/mentor_sin350.json --max-iter 15 --num-wavelengths 51 --request 'MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm'
```

Hiện lệnh này phải bị chặn bởi các trường technology chưa xác nhận. Không điền source/calibration giả để vượt gate. File technology chỉ hợp lệ cho reduced-2D trong miền calibration; chưa dựng stack 3D.

## Cần mentor xác nhận

1. IL <0.5dB là excess/total loss hay cách định nghĩa khác?
2. TE0/TM0, upper cladding và dữ liệu vật liệu SiN process nào?
3. Interface waveguide cố định hay được phép đổi; taper/gap giới hạn nào?
4. Bandwidth theo dải cụ thể hay một cửa sổ chứa 1550nm; metrics nào áp trên toàn dải?
5. Biên/phân bố ΔW, Δt, Δgap/etch và tiêu chí robust/yield.
6. Solver cuối được chấp nhận và baseline đối chứng.

## Giới hạn còn lại

- Chưa có solver full-stack SiN350 và mode calibration thật. Technology metadata + gate không thay thế việc dựng/giải stack.
- Chưa chạy DOE/ML/tolerance/benchmark bằng dữ liệu SiN đúng stack. Phần mềm đã có, kết quả deliverable vật lý chưa có.
- Verification mới vẫn là protocol reduced-2D, chưa phải full-wave final design hoặc fabrication sign-off.
- Thiết kế cost/token chỉ dùng số provider báo; không ước lượng token thiếu như số đo thật.
- Không thêm Supervisor LLM trong lượt sửa này vì không giải quyết baseline vật lý.
