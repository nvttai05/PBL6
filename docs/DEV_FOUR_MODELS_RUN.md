# Chạy bốn model đối sánh trên web thu data cũ

Cập nhật tiếp ngày 09/12/2026: đã bổ sung E1/E2/E3, mỗi thành phần V3/V4/Features36 trọng số 1/3. Tổng cộng bảy lựa chọn. Xem [hướng dẫn ensemble](DEV_ENSEMBLE_RUN.md); bốn model đơn bên dưới giữ nguyên pipeline.

Cập nhật 08/12/2026. Đây là web dev, không phải User/Admin Product. Không cần nạp lại ESP32 vì thay đổi model/UI này.

## Cài đặt và khởi động

Máy hiện tại đã có và đã kiểm tra NumPy 2.4.6, PyTorch 2.15.0 CPU trong `.venv`. Cài dependency tùy chọn khi cần trên máy khác:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev-models.txt
.\.venv\Scripts\python.exe -m pip check
```

`configs/run.json` đã bật comparison_models và trỏ `configs/dev_comparison_models.json`. Port/serial_kind và cấu hình thu trước đó được giữ nguyên; xác nhận cổng thực trong configs/run.json khi chuyển máy/cắm lại thiết bị.

Nếu web dev đang chạy, kết thúc phiên thu an toàn trước, thoát process cũ rồi chạy:

```powershell
.\.venv\Scripts\python.exe scripts\run_robonose.py
```

Mở http://127.0.0.1:8000, Ctrl+F5. Không chạy web dev và Product đồng thời sở hữu cùng COM. Lần triển khai chỉ kiểm simulation/fixture; chưa tự chạy lệnh hardware này.

Giữ nguyên quy trình thu hiện tại: start → baseline → WAIT → expose → WAIT → recover → finish/name/next theo thao tác web/core. Không có tự đổi timer hoặc ép thời gian WAIT mới.

## Chọn mẫu, tìm kiếm và bỏ chọn

1. Vào **Danh sách mẫu**. Ô Tìm mẫu nhận tên có/không dấu, UUID, ngày giờ hoặc nguồn (HARDWARE/SIMULATED). Nhiều từ được tìm đồng thời.
2. Tick các ứng viên hoàn chỉnh cần so, bấm **Lưu lựa chọn**. Lọc/tìm kiếm không tự làm mất tick các dòng đang ẩn.
3. **Bỏ chọn tất cả** xóa cả lựa chọn đã lưu và đang tick, kể cả dòng đang ẩn. Có hiệu lực ngay và còn trống khi reload; không cần bấm Lưu lựa chọn sau đó. Nút này không xóa raw, folder hoặc bản ghi mẫu.
4. Chọn lại các mẫu cần dùng, bấm Lưu lựa chọn rồi sang **Đối sánh**.

## Chạy đối sánh

Chọn mẫu X ở ô Mẫu tham chiếu, sau đó chọn **Model đối sánh**:

| Lựa chọn | Pipeline | Đọc kết quả |
| --- | --- | --- |
| ResCNN64 cũ | Nền median cuối BASELINE, encoder cũ | Cosine −1…1, lớn hơn gần hơn |
| V3 | Mean30, log A0/A2/A3/gas, MLP + CNN | Cosine −1…1, lớn hơn gần hơn |
| V4 | Median60, std nền, ensemble 60/20/20; MA3 ở nhánh filtered | Cosine −1…1, lớn hơn gần hơn |
| Features36 | Nền sát EXPOSURE/fallback, 36 đặc trưng | Khoảng cách Euclid không âm, nhỏ hơn gần hơn |

Bấm **Chạy đối sánh**. Giới hạn mặc định 100 ứng viên/lần, queue hữu hạn và timeout worker 60 giây. Mẫu X tự được loại khỏi lựa chọn ứng viên trên UI; backend từ chối UUID/hash trùng để tránh tự đối sánh.

Muốn so các pipeline: giữ cùng X/danh sách ứng viên, đổi model và chạy lại. Đổi dropdown không tự chạy và không đổi nhãn/kết quả lần trước. Không so trực tiếp con số cosine với Euclid; không đổi thành xác suất phần trăm.

Model danh tính/cà phê ở trang Dự đoán danh tính vẫn giữ nguyên. Chọn V4 tại Đối sánh không thay predictor identity hoặc web User/Admin.

## Hai điểm đã thống nhất

- **Features36:** WAIT có thể đã đặt mẫu 1–3 phút như cách người dùng thu. Pipeline giữ median cửa sổ sát exposure nếu đủ điểm hợp lệ/cùng route; nếu không thì fallback median cuối BASELINE. Đây có thể là nền đã có mùi, không tự gọi là khí sạch. Xem mục QC và nguồn kết quả để biết mốc thực tế của X và từng ứng viên.
- **V4:** checkpoint ghi tên light3 nhưng bundle không có công thức lọc gốc. Theo lựa chọn người dùng, web dùng **trung bình trượt 3 điểm, đệm lặp biên, chỉ nhánh filtered**, sau chuẩn hóa model_input và trước corrector nhánh đó. Hai nhánh còn lại và baseline_context không lọc. Phiên bản mới `light3_ma3_replicate_filtered.v1` không được coi là đã khớp pipeline train hoặc CLI V4 không lọc.

Cả bốn chỉ xếp hạng, chưa hiệu chuẩn ngưỡng xác nhận danh tính/Unknown. Chạy được model không chứng minh accuracy trên mùi thật.

## Kiểm lỗi và rollback

- Model không khả dụng: xem lý do trong danh sách; không tự chuyển sang model khác/Mock.
- Artifact thay đổi sau startup: job từ chối; kiểm nguồn, manifest và restart. Không cập nhật hash chỉ để bỏ qua lỗi mà chưa kiểm file mới.
- X chưa COMPLETE/finalized, sai profile/Hz/60–120 điểm: không chạy được; giữ raw để kiểm tra. Ứng viên QC lỗi được ghi ở mục chưa xếp hạng.
- Timeout: child bị dừng và thu hồi, không tự chạy lại. Giảm số ứng viên/kiểm máy trước khi thử tiếp.
- Quay lại model cũ: chọn ResCNN64 cũ. Tắt registry hoàn toàn bằng comparison_models.enabled=false trong configs/run.json rồi restart; giao diện giữ luồng comparison legacy, không đụng dữ liệu hoặc Product.

Mẫu kết quả, ảnh và các lệnh nghiệm thu nằm ở [DEV_FOUR_MODELS_REPORT.md](DEV_FOUR_MODELS_REPORT.md).
