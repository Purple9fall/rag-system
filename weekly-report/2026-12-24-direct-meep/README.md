# Thử nghiệm thiết kế MMI 2x2 trực tiếp bằng MEEP

Yêu cầu: chia đều tại 1550 nm, EL tối đa 0.5 dB và bandwidth tối thiểu 50 nm.

**Kết quả:** tìm được một geometry ứng viên có EL dưới 0.5 dB trên các mẫu của
dải hơn 50 nm, gồm cả mode cơ bản, trong mô hình 2D hiện tại. Tại 1550 nm,
tỷ lệ chia mode cơ bản chuẩn hóa là **50.293% : 49.707%**. Đây là kết quả
thiết kế trực tiếp đã chạy thật, không phải chứng minh tối ưu toàn cục hoặc
chứng nhận thiết kế chế tạo.

Assistant tự chọn từng geometry rồi chạy FDTD và đọc kết quả. Không dùng RAG,
không gọi Qwen/Gemini, không gọi CLI thiết kế, LangGraph hoặc Bayesian optimization.
Hàm `run_meep_mmi_2x2` được import trực tiếp từ engine solver hiện có. Việc dùng
lại engine giúp giữ cách đo giống dự án; nó không chọn geometry thay assistant.

## Geometry được chọn và kết quả lưới mịn

| Tham số | Giá trị |
|---|---:|
| Chiều dài MMI | 21 µm |
| Độ rộng MMI | 4 µm |
| Độ rộng cả bốn waveguide | 1.2 µm |
| Offset hai input và hai output | ±0.75 µm |
| Chiều dài cổng ngoài MMI | 3.5 µm |
| Taper | Không |
| Chiết suất core / cladding | 2.85 / 1.444 |
| Lưới kiểm tra | 40 px/µm |
| PML / thời gian sau nguồn | 1 µm / 400 đơn vị thời gian MEEP |

Kết quả `check09_r40`: 101 mẫu đều theo tần số từ 1525 đến 1575.833333 nm,
có đúng mẫu 1550 nm. Xét cả hai input, lấy trường hợp xấu hơn.

| Chỉ tiêu | Đúng 1550 nm | Xấu nhất trong các mẫu 1525–1575 nm |
|---|---:|---:|
| EL tổng flux | 0.0742 dB | 0.0931 dB |
| EL mode cơ bản | 0.1741 dB | 0.2318 dB |
| Imbalance tổng flux | 0.0137 dB | 0.0925 dB |
| Imbalance mode cơ bản | 0.0508 dB | 0.1223 dB |

Tại center, công suất mode cơ bản tương đối với input là 48.3168% và 47.7546%;
sau chuẩn hóa tổng hai output được tỷ lệ 50.293% : 49.707%. Hai input cho kết
quả tương đương theo độ chính xác dữ liệu xuất. Không gọi tỷ lệ này là 50:50 chính xác.

Toàn bộ 101 mẫu trên khoảng **50.83 nm** đều thỏa EL < 0.5 dB; imbalance mode
cơ bản cũng thấp hơn 1 dB ở toàn bộ các mẫu. Vì chưa tìm biên dải ngoài khoảng
này, 50.83 nm là dải đã kiểm tra, không phải bandwidth cực đại của thiết kế.

![Phổ và metrics lưới 40](../../data/processed/manual_meep/20261224_direct/check09_r40/metrics.png)

![Trường Ez và phổ do MEEP xuất](../../data/processed/manual_meep/20261224_direct/check09_r40/mmi_2x2_results.png)

## Dữ liệu và cách chạy lại

Dữ liệu: [manual_meep/20261224_direct](../../data/processed/manual_meep/20261224_direct/).
Trong đó có nhật ký quyết định, runner, input từng geometry, JSON phổ công suất,
ảnh trường từ MEEP, đồ thị metrics và bảng tổng hợp CSV/JSON.

Chạy từ `/Users/dqbach/Downloads/ai-projects`, không cần activate venv:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python \
  rag-system/data/processed/manual_meep/20261224_direct/run_direct.py \
  rerun_trial09 --length 21 --offset 0.75 --wg 1200
```

Tên lần chạy phải mới để tránh ghi đè dữ liệu. Mỗi lệnh chạy đúng một geometry,
gồm hai phép kích input độc lập và hai phép tham chiếu chuẩn hóa. `summarize.py`
chỉ đọc dữ liệu để tính metrics/vẽ đồ thị, không gọi solver hoặc chọn tham số.

Chạy lại phép kiểm tra lưới mịn có mẫu đúng 1550 nm:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python \
  rag-system/data/processed/manual_meep/20261224_direct/run_direct.py \
  rerun_final_r40 --length 21 --offset 0.75 --wg 1200 --resolution 40 \
  --wl-min 1.525 --wl-max 1.5758333333333334 --points 101
```

Phép này đã mất khoảng 9 phút 55 giây trên máy hiện tại khi có các lượt chạy
song song. Thời gian chạy lại có thể khác. Tạo lại bảng và đồ thị:

```sh
/Users/dqbach/Downloads/ai-projects/.venv/bin/python \
  rag-system/data/processed/manual_meep/20261224_direct/summarize.py
```

## Cách đánh giá

- EL flux = −10 log10(T_bar + T_cross). Đây là cách tính dùng trong pipeline hiện có.
- EL mode cơ bản = −10 log10(|S_bar|² + |S_cross|²). Báo riêng vì cổng rộng đa mode.
- Imbalance = |10 log10(P_bar / P_cross)|; xét cả hai input và báo trường hợp xấu hơn.
- Dải mục tiêu 1525–1575 nm. Các phép kiểm tra phổ dày có mẫu đúng 1550 nm.
- Đích chia đều là imbalance 0 dB. Ngưỡng 1 dB trong đồ thị chỉ là quy ước so sánh
  với thử nghiệm hệ thống trước; đề bài này chưa quy định dung sai chia đều.
- Băng thông từ các mẫu phổ không phải chứng minh toán học trên mọi bước sóng.

## Kiểm chứng và giới hạn độ chính xác

Đã hoàn tất **10 geometry thăm dò và 5 lượt kiểm chứng**, tổng cộng 15 lượt
solver thành công, mỗi lượt có 4 phép FDTD. Bảng đầy đủ nằm trong `results.csv`.
Không có mô phỏng còn chạy sau khi hoàn tất báo cáo.

Với geometry L=21 µm, so sánh trên cùng 51 tần số:

| Thay đổi so với mẫu đối chứng r20 | Sai lệch EL mode cơ bản lớn nhất | Sai lệch imbalance lớn nhất |
|---|---:|---:|
| Thời gian sau nguồn 400 → 800 | 0.000406 dB | 0.001346 dB |
| PML 1 → 1.5 µm | 0.0000143 dB | 0.0000293 dB |
| Lưới 20 → 40 px/µm | 0.224630 dB | 0.205433 dB |

Thời gian và PML ổn định ở lưới 20 trong các thử nghiệm này. Cả r20 và r40
đều giữ EL mode cơ bản dưới 0.5 dB trên dải yêu cầu, nhưng **sai lệch không gian
còn đáng kể: chưa được phép gọi lưới đã hội tụ**. Số 0.2318 dB là kết quả của
lưới 40, không phải giá trị liên tục đã biết chính xác. Chưa chạy r60 và chưa
kiểm tra tương tác PML/thời gian ở r40.

Geometry L=22 µm được kiểm tra riêng ở r40 nhưng có EL mode cơ bản xấu nhất
0.5844 dB, nên không được chọn dù tổng flux vẫn tốt. Geometry L=20.5 µm có
kết quả r20 tốt nhưng chưa có kiểm chứng lưới mịn, nên không dùng nó làm kết
quả chính. Thiết kế được chọn là L=21 µm đã được kiểm tra độc lập ở r40.

## Phạm vi kết luận

Mô hình 2D Ez, n_core=2.85 và n_cladding=1.444 không tán sắc. Chiết suất lõi
là giả định hiệu dụng của dự án, chưa được hiệu chuẩn theo stack 3D.

Trong thử nghiệm trực tiếp, assistant được phép đổi độ rộng waveguide và thêm
taper. BO hiện tại chỉ đổi chiều dài MMI và hai offset, giữ waveguide theo CTKT.
Vì vậy, kết quả tốt hơn về số đo ở đây không tự chứng minh assistant tốt hơn BO:
miền thiết kế và các yêu cầu bổ sung của hai bài chạy khác nhau. Một so sánh
chính thức phải dùng cùng miền tham số, cùng metric/spec, cấu hình solver và ngân sách.

## Điều rút ra cho hệ thống

Điểm cải thiện rõ nhất là mở rộng cổng để cải thiện ghép với các ảnh giao thoa,
sau đó tinh chỉnh chiều dài bằng phản hồi từ mô phỏng. Chỉ đổi chiều dài khi
giữ cổng 500 nm đã không giải quyết được loss trong các điểm tôi thử đầu tiên.
Điều này là bằng chứng để xem xét mở miền tham số hoặc cho agent đề xuất một
campaign mới; không phải bằng chứng phủ định BO hay RAG.

Không thay đổi production orchestrator hoặc engine dùng chung trong thử nghiệm này.
