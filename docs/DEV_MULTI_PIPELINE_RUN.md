# Chạy nhiều pipeline và hai bản BME tái dựng trên web thu dataset

Ngày 13/12/2026. Phạm vi web dev `robonose_s3`, không phải Product User/Admin. Theo lựa chọn mới của người dùng: tái dựng hai BME theo tài liệu, ghi rõ chưa khớp runtime gốc; bốn learned pipeline giữ khóa. Chỉ thiết kế/kiểm desktop; không thay quy trình thu hoặc sửa responsive mobile cũ.

## Các lựa chọn

Registry có13 lựa chọn: **9 khả dụng khi đầy đủ model cũ** và4 learned bị khóa.

| Nhóm | Pipeline |
| --- | --- |
| Model đơn | ResCNN64 cũ, V3, V4 MA3, Features36 |
| Ensemble cũ | E1 phiếu, E2 RRF k60, E3 gallery Min-Max; mỗi thành phần1/3 |
| Tái dựng thử nghiệm | Gallery Z+BME 15/57/28, Fixed Z+BME 8/66/26 |
| Chưa khả dụng | DMS, MoE, Candidate Reranking, Multi-Preprocessing Reranking |

Hai BME dùng **V4 không lọc** nội bộ; không thay V4 MA3 hoặc weights1/3 cũ. Gói bàn giao thiếu runtime/feature builder; hai bản mới là code tái dựng được người dùng cho phép, không được coi là đã khớp kết quả gốc. Bốn learned head không được chạy bằng feature phỏng đoán; UI disabled và API từ chối.

## Khởi chạy

Không cần nạp ESP32 hoặc cài thêm package. `.venv` hiện có thư viện cần thiết và pip check đã qua. Các thay đổi đã nằm trong config đang dùng, chưa tự restart phiên hardware.

Sau khi bạn kết thúc phiên thu an toàn và thoát chương trình cũ:

```powershell
.\.venv\Scripts\python.exe scripts\run_robonose.py
```

Mở http://127.0.0.1:8000, Ctrl+F5. `configs/run.json` hiện là **COM11**; nếu thiết bị ở cổng khác thì chỉnh `hardware.port` đúng trước khi chạy. Launcher hardware có thể mở thiết bị/bật bơm theo quy trình đã chốt, không chạy thêm process chiếm cùng COM.

## So sánh nhiều pipeline, Top3

1. Vào **Danh sách mẫu**, tick các ứng viên COMPLETE/đã chốt, bấm **Lưu lựa chọn**.
2. Sang **Đối sánh**, chọn query X ở ô **Mẫu tham chiếu**.
3. Trên desktop, tick **So sánh nhiều pipeline (Top3)**.
4. Mở **Chọn các pipeline cần so sánh**, tick các pipeline muốn chạy hoặc bấm **Chọn tất cả khả dụng**. Các lựa chọn thiếu runtime không tick được. Chọn tất cả khả dụng gồm9 pipeline khi model legacy đã cấu hình.
5. Bấm **Chạy so sánh nhiều pipeline**. Khi có kết quả, phần chọn pipeline tự thu gọn để dành chỗ cho bảng.
6. Xem từng hàng: **Pipeline/trạng thái | Top1 | Điểm | Top2 | Điểm | Top3 | Điểm**. Có ít hơn3 mẫu hợp lệ thì các ô còn lại là dấu —.
7. Bấm **Chi tiết** ở từng hàng để xem toàn bộ ranking, QC, baseline, cấu hình và diagnostics trong JSON. UUID rút gọn trong bảng; hover để thấy đầy đủ, JSON giữ nguyên UUID.

Mẫu lỗi ở một dependency bị loại khỏi **gallery chung trước khi tính normalization/rank/fusion**, để mọi hàng so trên cùng tập ứng viên. Bảng ghi số requested/used và lý do loại. Nếu query/model lỗi thì batch thất bại, không âm thầm dùng mô hình khác. Không còn ứng viên thì báo unavailable.

Top3 là ba dòng được hiển thị theo thứ tự ổn định, không phải ba người khác nhau. Một người có nhiều mẫu vẫn có thể chiếm nhiều vị trí. Đồng hạng được gắn nhãn/rank chung; E1 chưa đồng thuận vẫn hiển thị phiếu nhưng không có winner được xác nhận.

## Đọc điểm

- Cosine: cao hơn gần hơn, không phải xác suất.
- Features36: Euclid thấp hơn gần hơn. Backend vẫn lưu score=−distance, bảng hiển thị distance dương.
- E1: số phiếu trên3; E2: điểm RRF; E3: điểm Min-Max fusion tương đối theo gallery.
- Hai BME: Z-fusion có thể âm; điểm cuối có thể được nâng bằng rule BME. Xem base_score/base_rank/final_score/rank và bme_diagnostics.

Không so số0.9 cosine với số2 Euclid hoặc số0.016 RRF để chọn model tốt hơn. Chưa có nhãn được xác nhận thì không tự chấm model nào đúng. Đây là truy hồi mẫu, chưa có threshold xác minh/Unknown.

## Chạy riêng hai bản BME

Bỏ tick chế độ nhiều pipeline rồi chọn Gallery Z+BME hoặc Fixed Z+BME trong dropdown. Kết quả ghi rõ **THỬ NGHIỆM — chưa xác nhận khớp runtime gốc**. Chỉ gas BME bị loại trong phép kiểm đối chứng; RH vẫn giữ. Khi query/candidate dùng fallback, thiếu2 candidate near hợp lệ, tie hoặc bất đồng thì không nâng hạng, giữ fusion nền.

Gallery Z chuẩn hóa theo tập đã chọn nên điểm có thể đổi khi thêm/bớt mẫu. Fixed Z chuẩn hóa bằng số từ checkpoint, nhưng rule nâng hạng BME vẫn phụ thuộc gallery; không coi toàn bộ kết quả Fixed+BME bất biến khi đổi gallery.

## Trace và lỗi

- Một process/job, queue có giới hạn, timeout batch/BME180s, tối đa100 ứng viên theo config hiện tại.
- Cache chỉ trong job, tách V4 MA3/V4 không lọc; mã hóa mỗi trial/dependency một lần. Hai BME dùng chung near-CNN, E1/E2/E3 dùng lại score, không chạy lại CNN cho mỗi ensemble.
- `cache_stats` và `dependency_compute_s` trong trace cho biết công việc đã dùng chung. Không hiển thị thời gian fusion/cache-hit như latency độc lập của cả model.
- JSON ở `runtime/ensemble_results/`; giới hạn trace100 file/20MiB và4MiB/file như trước. Có `trace_saved=false` nếu không lưu được. Không ghi file trung gian cạnh raw.
- `configs/dev_handoff_manifest.json` ghim byte gói bàn giao. Không tự cập nhật hash để né lỗi. Đổi artifact/runtime/preset giữa job bị từ chối.
- Muốn tắt hai BME tái dựng: đặt `enable_reconstructed_bme=false` trong `configs/dev_comparison_models.json`, restart an toàn. Bảy lựa chọn cũ vẫn giữ; không cần xóa data/model.

## Giới hạn nghiệm thu

Đã kiểm phần mềm bằng weights thật/tín hiệu tổng hợp và trình duyệt desktop. Chưa đo accuracy mùi thật, chưa tái lập benchmark12/18 của bản gốc và chưa nạp lại firmware/đo phần cứng. Chỉ mở bốn learned pipeline sau khi có runtime feature builder gốc và golden parity hoặc một tác vụ nghiên cứu/huấn luyện riêng được chốt rõ.
