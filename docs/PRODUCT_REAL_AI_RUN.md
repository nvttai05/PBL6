# Chạy Product với AI thật và chuẩn bị test hardware

**Cập nhật 13/12/2026:** Luồng User hiện hành và pipeline mặc định đã chuyển sang Gallery Z+BME. Dùng [PRODUCT_SIMPLE_USER_RUN.md](PRODUCT_SIMPLE_USER_RUN.md) để chạy và thao tác; các bước 1:1/adapter legacy bên dưới chỉ còn là tài liệu lịch sử và rollback. Không yêu cầu VERIFICATION READY cho hệ mới.

Cập nhật 04/12/2026. Model thật đã nối vào Product; phần mềm được kiểm trên fixture tổng hợp và emulator. Chưa đo mùi thật bằng Product, chưa kiểm chứng accuracy/hiệu chuẩn ngưỡng.

## 1. Trạng thái máy hiện tại

- `.venv-product` đã có NumPy 2.4.6, PyTorch 2.15.0 CPU và dependencies; pip check đạt.
- Frontend production đã build.
- `configs/product.local.json` đã tạo mới từ mẫu AI: model thật, **simulation, hardware_enabled=false**. Không thay cấu hình dev/core.
- Model không cần chép lại: sử dụng trực tiếp thư mục versioned hiện có và model cà phê cũ, kiểm hash trước khi chạy.
- Không nhập gallery train hoặc dữ liệu test vào DB vận hành. Hồ sơ/mẫu đăng ký Product do bạn tạo trong web.

Chạy thử web hiện tại:

```powershell
.\scripts\product.ps1 -Action start
```

Mở http://127.0.0.1:8001. Simulation tạo tín hiệu tổng hợp; AI thật xử lý tín hiệu đó chỉ để thử luồng, không có ý nghĩa nhận diện mùi vật lý.

Máy mới cần chạy setup nền tảng trước, rồi cài thêm:

```powershell
.\scripts\product.ps1 -Action setup-ai
```

Không activate venv, dùng BAT hoặc đổi ExecutionPolicy. Nếu không chạy được ps1, gọi Python trực tiếp như PRODUCT_RUN.md.

## 2. Preflight AI không tác động thiết bị

```powershell
.\.venv-product\Scripts\python.exe -m product.ai_extensions.legacy_models.check
```

Cả REFERENCE, VERIFICATION, IDENTIFICATION, COFFEE phải READY và synthetic=false. Identity calibrated=false là đúng với artifact hiện tại; protocol_validated=false phản ánh chưa đánh giá accuracy trên mùi thật của quy trình mới.

## 3. Chuẩn bị cấu hình hardware khi bạn cắm thiết bị

Thoát chương trình thu dev cũ và đóng Serial Monitor; chỉ một chương trình được sở hữu COM. Xác nhận lại cổng trên Windows sau khi cắm/reset ESP32; không mặc định cổng từ lịch sử còn đúng.

Tạo cấu hình đầy đủ từ mẫu AI hiện có (chỉ thực hiện một lần khi file đích chưa tồn tại):

```powershell
Copy-Item -LiteralPath configs\product.ai.example.json -Destination configs\product.hardware.local.json
```

Mở file vừa tạo trong editor, đổi các trường sau và giữ nguyên các trường còn lại:

```json
{
  "mode": "hardware",
  "hardware_enabled": true,
  "serial_port": "COM_CAN_XAC_NHAN",
  "serial_kind": "native-cdc",
  "simulation_speed": 1,
  "baseline_s": 60,
  "wait_prepare_s": 30,
  "wait_stabilize_s": 60,
  "exposure_s": 120,
  "recovery_s": 60,
  "ai_adapter": "plugin:product.ai_extensions.legacy_models:LegacyModelsAI"
}
```

Đây là phần minh họa cần hợp nhất, không phải thay cả file JSON bằng đoạn trên. Thay COM_CAN_XAC_NHAN bằng cổng thực. Với kết nối USB native hiện có giữ native-cdc; không đổi transport để bỏ qua preflight.

Chạy cấu hình hardware đã xác nhận:

```powershell
.\scripts\product.ps1 -Action start -Config configs\product.hardware.local.json
```

Hoặc Python trực tiếp khi frontend đã build:

```powershell
$env:ROBONOSE_PRODUCT_CONFIG = (Resolve-Path configs\product.hardware.local.json).Path
.\.venv-product\Scripts\python.exe -m product.backend.cli migrate
.\.venv-product\Scripts\python.exe -m product.backend.cli serve
```

Server khởi động chưa mở Serial. Có thể dùng User → Tổng quan → **Bật hệ thống thu mùi**, hoặc Admin → Thiết bị & tín hiệu → Phiên thiết bị → **Mở phiên & warm-up**, để mở COM/preflight/BEGIN. Sau startup hợp lệ bơm tự chạy 80%; quan sát tải thực và ACK. User không phải mở lại phiên cho mỗi mẫu. Nút Tắt hệ thống thu mùi kết thúc toàn phiên và gửi OFF; User không được tắt khi tài khoản khác đang đo. Các quyền cấu hình/vệ sinh/giả lập lỗi vẫn thuộc admin.

Nếu hiện `MCU fault latched: host_off`, kết thúc phiên lỗi và chương trình giữ COM, kiểm tra rồi reset thiết bị trước phiên mới. Không bấm Start lặp để vượt fault. Lỗi WinError5 khi ghi metadata là lỗi thu/lưu cần xử lý riêng; AI không sửa hoặc phục hồi file đó.

## 4. Thử đầy đủ luồng trong web

1. Admin xác nhận phiên HARDWARE, profile BME 300°C/100ms T2/H2/P4, 1Hz, map TGS ở A0 và heartbeat/writer/ACK. Đợi warm-up theo điều kiện vận hành.
2. User tạo hồ sơ danh tính, đồng ý sử dụng mẫu, chọn Đăng ký mẫu mùi và person trước Start.
3. Thu đủ 330 giây: BASELINE60 → WAIT90 vẫn lấy mẫu → EXPOSURE120 → RECOVERY60. Đợi **Đã lưu**; không cần Save/đợi đặt tên. Query để trống tên sẽ tự đặt.
4. Trong chi tiết mẫu đăng ký, chọn Chuẩn bị mẫu tham chiếu, chọn đúng person → Chuẩn bị tham chiếu. Kết quả thành công lưu embedding/version; kiểm AI readiness đã chuẩn bị. Có thể đăng ký thêm mẫu của cùng người.
5. Thu một query **mới, độc lập** cho xác minh hoặc nhận diện; không dùng chính raw reference làm query. Mở chi tiết mẫu đã lưu và chạy tác vụ. Xác minh chọn person; nhận diện dùng gallery được phép trong cùng tài khoản và cùng mode.
6. Kết quả danh tính hiện là danh sách ứng viên/độ tương đồng, chưa có kết luận xác nhận hay loại Unknown. Mẫu mới ngoài các nhãn train vẫn có thể encode/đối sánh với hồ sơ Product, nhưng accuracy cần đo riêng.
7. Với cà phê, thu mới hoặc dùng query đủ điều kiện rồi chạy Phát hiện cà phê. Không cần person hoặc reference. Thử cả blank/không cà phê và mẫu có cà phê, ghi nhãn thực để đối chiếu; không suy từ kết quả rằng người đó đã uống cà phê.
8. Dùng lại mẫu đã lưu để chạy AI nhiều lần không mở lượt thu mới. Kiểm raw hash giữ nguyên, kết quả/history và version được lưu.
9. Test Hủy lượt và Kết thúc phiên an toàn theo PRODUCT_HARDWARE_PREPARATION.md. Hủy lượt không đồng nghĩa tắt bơm; kết thúc phiên/thoát/lỗi phải theo OFF/ACK thực tế.

Mẫu SIMULATED/EMULATED không được dùng làm reference cho HARDWARE. Gallery không tự chia sẻ giữa tài khoản; admin cũng không mở rộng phạm vi inference ngoài owner của query.

## 5. Đọc lỗi AI

| Trạng thái/lý do | Xử lý |
| --- | --- |
| MODEL_NOT_CONFIGURED / AI_WORKER_OFFLINE | Chạy preflight, kiểm dependencies/hash/path; restart backend sau khi xử lý |
| INCOMPATIBLE_PHASE_DURATIONS | Đưa timing về 60/30/60/120/60 cho lượt tiếp theo; giữ mẫu cũ |
| INCOMPATIBLE_OR_INVALID_SAMPLE | Kiểm profile, flags, số điểm 60/120, 1Hz, dữ liệu null/lỗi; không sửa raw/metadata để ép chạy |
| NO_REFERENCE | Đăng ký mẫu hợp lệ cùng owner/mode, consent còn hiệu lực; query phải khác reference |
| UNAVAILABLE | Mẫu không đủ điều kiện; xem reason, không diễn giải thành danh tính sai hoặc không có cà phê |
| AI_WORKER_FAILED_OR_TIMEOUT | Worker đã bị dừng; kiểm tài nguyên/plugin rồi restart backend |
| SIMILARITY_ONLY / RANKED_ONLY | Model chạy thật nhưng chưa có ngưỡng; đây không phải lỗi |

Rollback: đổi ai_adapter thành unconfigured trong file cấu hình được chọn và restart. Không xóa dữ liệu, DB, feature_artifact hoặc model.
