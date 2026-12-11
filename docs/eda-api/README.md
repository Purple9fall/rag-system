# Hợp đồng JSON RAG–EDA — phiên bản 1.0

**Cập nhật tích hợp**: PC dùng `POST /api/v1/jobs` với `workflow` và `params`; có thêm các workflow MIT Meep/MPB. Schema bên dưới là đề xuất cũ cho Lumerical, không mô tả API Meep hiện tại. Xem [lệnh chạy solver hiện tại](../../README.md#solver-mit-meep--mpb-qua-tailscale).

Tài liệu để đồng bộ orchestrator trên Mac với dịch vụ Lumerical Automation trên PC. **Đây là hợp đồng đề xuất; repo RAG hiện chưa có endpoint `/jobs`, client EDA hoặc adapter solver thực thi hợp đồng này.** Chưa chạy mẫu trên PC.

Hai file cần gửi sang repo PC:

- `simulation-request.schema.json`: JSON Schema Draft 2020-12 để validate request, dùng bộ kiểm tra có bật kiểm tra `format` cho UUID.
- `waveguide-request.example.json`: request mẫu hợp lệ theo schema. Các con số là cấu hình minh họa, không phải thiết kế đã được kiểm chứng.

## 1. Phạm vi chốt cho v1.0

Một job = một tiết diện waveguide chữ nhật, một bước sóng, một lần tìm mode bằng MODE/FDE. Hỗ trợ template `rectangular_waveguide`, hệ tọa độ XY, truyền theo Z. Lõi và miền mô phỏng đặt tâm tại `(0, 0)`, trục X là chiều rộng, Y là chiều dày. Waveguide được coi là bất biến theo Z; bài toán này không có chiều dài thiết bị.

Vật liệu dùng chiết suất thực cố định, lõi bọc hoàn toàn bởi cladding đồng nhất. Không có substrate/BOX riêng, không có tán sắc hoặc hấp thụ vật liệu. `boundary: PML` áp dụng bốn cạnh của miền FDE.

Chưa quy định request cho FDTD, EME, MMI, S-parameters, transmission hay insertion loss. Không nhận các task/solver đó dưới schema v1.0; mở rộng bằng hợp đồng phiên bản sau khi hai phía đã thống nhất. Job thành công chỉ nói chạy và trích xuất được kết quả, chưa xác nhận thiết kế hoặc hội tụ số.

## 2. Các trường request

| Trường | Bắt buộc | Ý nghĩa |
| --- | --- | --- |
| `schema_version` | Có | Chuỗi chính xác `1.0` |
| `request_id` | Có | UUID do Mac tạo cho một yêu cầu logic; giữ nguyên khi gửi lại cùng yêu cầu |
| `task` | Có | `waveguide_mode` |
| `geometry` | Có | Template, width và thickness; hậu tố `_um` là micromet |
| `materials` | Có | `constant_index`, chiết suất lõi và cladding không có đơn vị |
| `simulation` | Có | Solver, bước sóng, miền FDE, mesh, số trial mode, boundary |
| `outputs` | Có | Danh sách kết quả được yêu cầu, không trùng và không rỗng |
| `execution.timeout_seconds` | Có | Giới hạn thời gian thực thi kể từ khi worker bắt đầu, không tính thời gian nằm trong queue |
| `provenance` | Không | Nguồn đề xuất, các chunk RAG và giả định để truy vết |

`_nm` là nanomet; adapter PC đổi micromet sang mét bằng `1e-6`, nanomet sang mét bằng `1e-9` trước khi gọi API Lumerical. Mọi số phải hữu hạn, không nhận NaN/Infinity, null hoặc chuỗi thay cho số. Không ngầm lấy đơn vị từ câu hỏi người dùng.

Schema giới hạn `trial_modes` từ 1 đến 64 và `timeout_seconds` từ 1 đến 3600 để chốt phạm vi hợp đồng thử nghiệm. Đây không phải giới hạn vật lý hay cam kết tài nguyên của PC; server có thể áp dụng ngân sách chặt hơn và từ chối rõ lý do, không âm thầm giảm tham số.

### Phần liên quan RAG

Mẫu có `provenance.origin: manual` để thử solver độc lập. Khi cấu hình thực sự được đề xuất từ RAG, đặt `origin: rag`, điền UUID chunk thật vào `rag_chunk_ids` và ghi những giả định còn thiếu bằng chứng trong `assumptions`. Schema yêu cầu ít nhất một chunk ID khi origin là `rag`. Mac chịu trách nhiệm kiểm tra ID có tồn tại và lưu nguồn trích dẫn; solver không tự truy vấn Qdrant hoặc tin rằng ID hợp lệ đồng nghĩa thông số đúng.

Khi optimizer sinh ứng viên mới, dùng `origin: optimizer`. Có thể giữ các chunk tham khảo thực tế từ cấu hình ban đầu. `provenance` không được diễn giải thành mã hoặc lệnh điều khiển solver.

## 3. Validation phía PC

Trước khi tạo job, PC phải:

1. Validate schema, UUID, kiểu dữ liệu, giá trị enum, danh sách output; từ chối trường lạ, NaN/Infinity.
2. Kiểm tra các điều kiện chéo: `core_index > cladding_index`, `span_x_um > width_um`, `span_y_um > thickness_um` cho template thử nghiệm này.
3. Kiểm tra ngân sách mesh, trial modes và timeout theo tài nguyên PC. Mesh mịn tùy ý có thể quá tốn tài nguyên dù vượt qua schema.
4. Xác nhận adapter có thể thực hiện đúng template, boundary và output yêu cầu. Thiếu hỗ trợ thì báo lỗi, không tự thay solver, hệ trục hoặc vật liệu.
5. Kiểm tra idempotency và lưu request đã nhận trước khi trả mã thành công cho client.

JSON Schema kiểm tra cấu trúc và giới hạn đơn trường; điều kiện chéo, số hữu hạn và khả năng chạy thực tế vẫn cần code phía PC. Đạt validation chưa chứng minh waveguide chỉ có một mode, đáp ứng mục tiêu hoặc kết quả đã hội tụ.

Không nhận Python/LSF do client gửi, tên lệnh tùy ý hoặc đường dẫn ghi file do client chọn. Adapter ánh xạ các giá trị hợp lệ sang template có sẵn. PC tự tạo thư mục job theo ID do server quản lý.

## 4. HTTP API dự kiến

REST/JSON qua Tailscale private network. SSH dùng cho quản trị, không nằm trong giao thức chạy solver. Cơ chế xác thực đề xuất là header `Authorization: Bearer <EDA_API_KEY>`, key lấy từ môi trường hai bên; không đưa key vào JSON hoặc log.

| Endpoint | Công dụng |
| --- | --- |
| `GET /health` | Kiểm tra dịch vụ; phân biệt API còn sống với solver/license có sẵn |
| `POST /jobs` | Validate và đưa yêu cầu vào queue; trả `202 Accepted` và job envelope |
| `GET /jobs/{job_id}` | Đọc trạng thái; trả `200 OK` nếu job tồn tại |
| `GET /jobs/{job_id}/artifacts/{artifact_id}` | Tải artifact thuộc đúng job, không nhận đường dẫn filesystem |

V1 đề xuất một worker, một job Lumerical chạy tại một thời điểm. Job chạy nền; request POST không chờ mô phỏng hoàn tất. Mac poll GET để đọc kết quả.

Idempotency: cùng `request_id` và cùng toàn bộ payload JSON (không phân biệt thứ tự key/whitespace) trả lại job cũ với HTTP 200, không chạy lần nữa. Cùng ID nhưng payload khác trả HTTP 409. Server cần so sánh payload đã validate bằng biểu diễn chuẩn, không hash trực tiếp chuỗi JSON gốc. Muốn chủ động chạy lại một thí nghiệm thì tạo request ID mới. Nếu mất kết nối sau POST, gửi lại cùng ID để tìm job đã tạo, không tạo ID mới ngay.

### Ví dụ gửi từ Mac sau khi PC đã triển khai API

```bash
# EDA_BASE_URL và EDA_API_KEY phải được cấu hình trong môi trường shell.
curl --fail-with-body \
  -H "Authorization: Bearer ${EDA_API_KEY}" \
  -H 'Content-Type: application/json' \
  --data-binary @docs/eda-api/waveguide-request.example.json \
  "${EDA_BASE_URL}/jobs"
```

Không chạy lệnh này cho đến khi PC đã có API tương thích. Endpoint `/query` hiện có của RAG không thực thi các yêu cầu này.

## 5. Trạng thái và phản hồi job

Trạng thái: `queued → running → succeeded` hoặc `queued/running → failed`. Khi timeout thực thi, job chuyển `failed` với `error.code: TIMEOUT`; worker phải đóng/dừng phiên solver trước khi chạy job tiếp. Timeout kết nối HTTP của Mac không tự hủy job trên PC. V1 chưa định nghĩa endpoint cancel.

Envelope chung luôn có `schema_version`, `request_id`, `job_id`, `status`, `created_at`, `started_at`, `finished_at`, `result`, `artifacts`, `error`. Timestamp là UTC ISO 8601 có `Z`; mốc chưa xảy ra là null.

Ví dụ HTTP 202 khi nhận job (**dữ liệu minh họa**):

```json
{
  "schema_version": "1.0",
  "request_id": "88f8efb1-e866-4a7c-b353-191502e445a7",
  "job_id": "5c0a57ed-e525-4f35-a94b-c5e3b8cb2b44",
  "status": "queued",
  "created_at": "2026-12-07T02:00:00Z",
  "started_at": null,
  "finished_at": null,
  "result": null,
  "artifacts": [],
  "error": null
}
```

Khi thành công, `status: succeeded`, `error: null`, các mốc bắt đầu/kết thúc có giá trị. `result` có cấu trúc như sau (**số liệu giả lập để đồng bộ format, không phải kết quả solver**):

```json
{
  "task": "waveguide_mode",
  "solver": "MODE_FDE",
  "wavelength_nm": 1550,
  "modes": [
    {
      "mode_index": 1,
      "effective_index": {"real": 1.8, "imag": 0.0},
      "te_polarization_fraction": 0.99
    }
  ],
  "warnings": []
}
```

`mode_index` bắt đầu từ 1 theo danh sách mode trích xuất, không tự gắn nhãn TE0/TM0 hoặc khẳng định đó là guided mode. `te_polarization_fraction` nằm trong [0, 1], không phải phần trăm và không phải transmission. Complex effective index được biểu diễn thành hai số thực; không suy diễn dấu suy hao nếu chưa thống nhất quy ước. `trial_modes` là số yêu cầu tìm thử, không cam kết có đủ số mode hợp lệ. Không có mode đọc được thì trả job failed với `NO_MODES_FOUND`.

`effective_index` chỉ hiện diện khi có yêu cầu `effective_indices`; `te_polarization_fraction` chỉ hiện diện khi có yêu cầu tương ứng. `modes` luôn chứa ID các mode trích xuất được. Không yêu cầu thì bỏ trường metric, không ghi số 0 thay cho thiếu dữ liệu. Không được trả `succeeded` khi output đã yêu cầu bị thiếu hoặc không hữu hạn.

Với `mode_profiles`, trả hình PNG cho từng mode trong `artifacts`, không nhét ma trận trường lớn vào JSON. Quy ước PNG v1 hiển thị `|E|²` tương đối được chuẩn hóa theo cực đại của từng mode, kèm trục X/Y theo µm và mode index. Đây là hình trực quan; dữ liệu trường thô có thể được thêm làm artifact riêng sau.

Ví dụ artifact (**chưa có file thật**):

```json
{
  "artifact_id": "profile-mode-1",
  "kind": "mode_profile",
  "mode_index": 1,
  "media_type": "image/png",
  "url": "/jobs/5c0a57ed-e525-4f35-a94b-c5e3b8cb2b44/artifacts/profile-mode-1"
}
```

Mac ghép URL tương đối với `EDA_BASE_URL`, dùng cùng cơ chế xác thực. Không trả đường dẫn như `C:\\...` vì Mac không truy cập được filesystem PC. Artifact và request/config thực thi được giữ trong thư mục riêng của job. Lưu thêm phiên bản adapter/template, phiên bản Lumerical và thiết lập đã dùng để tái lập kết quả; v1 chưa chuẩn hóa trường metadata này trên wire.

## 6. Lỗi

Lỗi trước khi tạo job: HTTP 401/403 cho xác thực, 422 cho payload/cấu hình không được hỗ trợ hoặc vượt giới hạn, 409 cho request ID xung đột, 503 nếu dịch vụ không nhận được job mới. Không có `job_id` nếu chưa tạo job. Có thể dùng body lỗi thống nhất:

```json
{
  "schema_version": "1.0",
  "request_id": "88f8efb1-e866-4a7c-b353-191502e445a7",
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "span_x_um must be greater than width_um",
    "retryable": false
  }
}
```

Nếu ID chưa parse được hoặc chưa xác thực thì `request_id: null`.

Lỗi sau khi job được nhận: GET vẫn trả HTTP 200 cho job tồn tại, nhưng envelope có `status: failed`, `result: null`, `finished_at` và `error` với ba trường `code`, `message`, `retryable`. Các mã dự kiến: `LICENSE_UNAVAILABLE`, `SOLVER_ERROR`, `TIMEOUT`, `NO_MODES_FOUND`, `RESULT_EXTRACTION_ERROR`, `WORKER_INTERRUPTED`. Artifact chẩn đoán có thể vẫn tồn tại. Không trả credential hoặc toàn bộ stack trace nội bộ cho client.

Mac không biến lỗi mô phỏng thành objective bằng 0. Retry một job đã thất bại là quyết định mới, dùng request ID mới và số lần thử có giới hạn. Sau restart, worker cần khôi phục trạng thái từ nơi lưu bền vững hoặc đánh dấu job đang chạy bị gián đoạn; không để job treo `running` mãi.

## 7. Tiêu chí đồng bộ xong

1. Hai bên cùng validate được file mẫu và cùng từ chối request sai solver/đơn vị/geometry.
2. PC nhận request và trả job ID, Mac đọc được trạng thái mà không giữ HTTP POST chờ solver.
3. Gửi lại cùng request không chạy hai lần; sửa payload nhưng giữ ID bị từ chối.
4. Chạy thật waveguide trên PC, lấy được output yêu cầu và tải artifact từ Mac.
5. Thử cấu hình sai, lỗi solver và timeout; lưu được request, trạng thái và nguyên nhân.

Schema request đã có trong repo; validation ngữ nghĩa, queue, solver adapter, persistence và các phản hồi trên là phần hai bên cần triển khai tiếp. JSON Schema không thay thế các thành phần đó.
