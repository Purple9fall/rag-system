> Cập nhật 25/12: xem [physics repairs](../2026-12-25-physics-repairs/README.md) cho BO W/L, verification 5 runs, technology gate và Chainlit agents. Phần mô tả dưới đây là snapshot phiên bản 24/12.

# Orchestrator với bốn sub-agent

CLI mặc định dùng `--controller agents`. Requirements, Research, Design và Review
là bốn vai trò LLM có prompt và danh sách công cụ riêng; mặc định dùng chung model
Qwen đã cấu hình. Python API `AgentTeam` cũng nhận mapping model riêng từng vai trò.
Các vai trò trao đổi quyết định, kết quả công cụ và bằng chứng qua context chung;
chạy tuần tự để tránh tranh chấp solver và giảm tải máy host model.

## Ba thay đổi

1. Hợp đồng thiết kế tách performance requirements, materials, starting geometry,
   locked geometry và miền tìm kiếm. Width/waveguide không còn bắt buộc phải nhập
   trong agent intake. Giá trị người dùng cung cấp được khóa; default/giả định chỉ
   làm điểm khởi đầu. Material và CTKT không được agent sửa trong campaign.
2. Design được đề xuất hypothesis không có citation, nhưng bắt buộc có statement,
   experiment, expected_metric, expected_direction và success_threshold. Citation
   nếu có phải trỏ vào evidence đã nhận. Các phép thử ngưỡng được Python đánh giá;
   giả thuyết thiếu measurement tiếp tục chưa được kiểm chứng.
3. Exploration chỉ tạo candidate. Review yêu cầu verify; Python thực thi ba lượt
   cùng geometry: base, finer grid, thicker PML. Chỉ khi dữ liệu Meep đúng geometry,
   mọi lượt đạt CTKT và sai lệch EL/imbalance <=0.05 dB mới có status verified.
   Đây chỉ là xác minh protocol lưới/PML trên mẫu 2D; chưa chứng nhận temporal,
   3D hoặc chế tạo. Synthetic luôn unverified.

## Công cụ và phối hợp

Requirements/Research dùng research hoặc trả bàn giao. Design chọn research,
propose geometry trực tiếp, optimize với BO (1–3 điểm), verify hoặc finish.
Review dùng research/verify và trả phản biện cho Design. BO hiện tinh chỉnh
length và hai offset quanh geometry đã chọn; Design có thể thay width/waveguide
ở các đề xuất trực tiếp. Solver không tự chạy khi agent chỉ nghiên cứu hoặc kết thúc.

Mỗi lượt solver tìm kiếm và xác minh đều dùng chung `--max-iter`; xác minh cần
còn ít nhất ba lượt. Một geometry MMI 2x2 bao gồm bốn phép FDTD. Còn có giới hạn
lượt quyết định để tránh hội thoại vô hạn. Mất phản hồi job dẫn đến
solver_state_unknown và dừng gửi job mới. Mỗi quyết định JSON sai được sửa tối đa
một lần; không lưu thinking. History ghi CTKT, hợp đồng, evidence, quyết định,
thử nghiệm, artifact paths và verdict kiểm chứng.

## Chạy

Từ thư mục rag-system:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python scripts/lc_design.py \
  --controller agents --backend meep --power-scope modal \
  --request 'Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, bandwidth tối thiểu 50 nm' \
  --max-iter 15 --num-wavelengths 21
```

Intake vẫn yêu cầu xác nhận các chỉ tiêu/dung sai và vật liệu chưa được nhập;
chỉ width/waveguide khởi đầu không còn chặn. Có thể tắt RAG bằng --no-retrieval.
`--power-scope modal` dùng công suất mode cơ bản từ S coefficients; flux dùng
cách đo tổng công suất trước đây. Không tự trộn hai loại metric.

Đối chiếu baseline hiện có bằng `--controller bo --llm`; BO controller giữ nguyên
luồng cũ. Chainlit hiện vẫn dùng controller cũ; tính năng agent được cung cấp qua
CLI và AgentDesignSession Python API trong bản này.

## Kiểm thử và giới hạn

Có tests về role/tool permissions, JSON repair, citation, khóa geometry người dùng,
geometry khởi đầu tự do, giả thuyết không nguồn, budget, handoff, cancellation,
unknown remote state và không chứng nhận synthetic. Kiểm chứng kiểm tra raw artifact
và parameters để ngăn sử dụng kết quả geometry khác.

Chưa đánh giá chất lượng thiết kế của Qwen trong một campaign thực tế với controller
mới. Kiểm thử fake model chứng minh luồng và ràng buộc, không chứng minh Qwen thiết kế
tốt. Dữ liệu manual_meep trước đây không phải kết quả của controller mới.

## Model và key riêng từng agent

`.env` và `.env.example` có sáu biến cho mỗi tiền tố
`AGENT_REQUIREMENTS_`, `AGENT_RESEARCH_`, `AGENT_DESIGN_`, `AGENT_REVIEW_`:
`PROVIDER`, `MODEL`, `API_BASE`, `API_KEY`, `WORKSPACE`, `TIMEOUT` (giây).
Các biến trống mặc định kế thừa `LC_*`. Requirements routing cũng áp dụng cho
bước intake trước campaign; cả bốn model được kiểm tra cấu hình trước khi chạy.

Ví dụ giữ Qwen cho Requirements/Research và dùng chung một DeepSeek key cho hai vai trò:

```dotenv
DEEPSEEK_API_KEY=your-key
AGENT_REQUIREMENTS_PROVIDER=local
AGENT_RESEARCH_PROVIDER=local
AGENT_DESIGN_PROVIDER=deepseek
AGENT_DESIGN_MODEL=deepseek-flash
AGENT_REVIEW_PROVIDER=deepseek
AGENT_REVIEW_MODEL=deepseek-flash
```

DeepSeek tự dùng `https://api.deepseek.com`; có thể ghi API_BASE riêng. Muốn
key riêng thì điền `AGENT_DESIGN_API_KEY` hoặc `AGENT_REVIEW_API_KEY`; chúng
ưu tiên hơn key chung. Các provider hỗ trợ: local, deepseek, openai,
openai_compatible, google_genai. `local` dùng routing LC hiện tại. Khi đổi
provider/endpoint, không kế thừa key hoặc workspace AnythingLLM từ LC;
model và key phải được cung cấp cho provider mới. OpenAI có thể dùng chung
OPENAI_API_KEY; Google dùng GOOGLE_API_KEY. AnythingLLM dùng WORKSPACE làm
model gửi trên API, MODEL ghi tên model nền. Provider khác bỏ qua WORKSPACE.

Các dòng mới trong `.env` đang để trống nên chưa chuyển sang dịch vụ trả phí.
Chainlit vẫn dùng cấu hình LC/controller cũ; routing theo vai trò dành cho CLI agents.
