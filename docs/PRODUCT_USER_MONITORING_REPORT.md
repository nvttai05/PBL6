# User: bật/tắt phiên và theo dõi cảm biến

Cập nhật 04/12/2026 theo yêu cầu mới. Đã triển khai và kiểm bằng simulation/emulation; không mở COM, không restart server hardware đang chạy, không sửa firmware/model/raw.

## Hành vi mới

- Tổng quan User có **Bật hệ thống thu mùi / Tắt hệ thống thu mùi**. Đây là mở/đóng toàn phiên qua StationService hiện có, không thêm Pause/Resume hoặc đổi quy trình lượt đo.
- Hardware mở phiên hợp lệ tự bật bơm 80%; đóng phiên dùng OFF/drain/finalize hiện có. Hủy lượt vẫn là hành vi riêng.
- API `POST /api/v1/device/actions` chỉ nhận open/close, yêu cầu login và CSRF. User không được tắt khi tài khoản khác đang đo. Admin giữ quyền vận hành hiện có; cấu hình, vệ sinh và fault injection vẫn yêu cầu admin.
- `GET /api/v1/device/status` bổ sung session_controls để giao diện bật/tắt đúng quyền/trạng thái. Backend kiểm lại dưới station lock, không chỉ dựa vào nút disabled phía client.
- Tổng quan có một biểu đồ, năm đường: TGS2602, MQ3 #1, MQ135 #2, MQ3 #2 và BME gas. Bốn tín hiệu V dùng chung trục trái; BME gas kΩ dùng trục phải. Không chuẩn hóa dữ liệu để trộn đơn vị.
- Màu/legend cho từng đường, giá trị gần nhất theo đơn vị thật. SVG tự đổi kích thước theo vùng chứa để tận dụng chiều rộng. Cửa sổ dùng 60 điểm cuối từ API hiện có.
- Trang đăng ký hiển thị đồng thời tám biểu đồ trước Start: năm tín hiệu mùi, nhiệt độ, độ ẩm, áp suất. Khi chuyển sang màn hình đang thu ENROLLMENT vẫn giữ tám biểu đồ.
- Mỗi biểu đồ có giá trị hiện tại, min–max của cửa sổ và đánh giá từ quality engine hiện có. Không tự đặt tiêu chí ổn định mới. Trục Y tự co giãn được giải thích rõ để không suy ổn định chỉ từ độ cao đường vẽ.
- Khoảng null/nonfinite được ngắt nét, không fill 0 hoặc nối qua khoảng lỗi. Trace đã xử lý thêm nonfinite an toàn.
- Desktop thông thường hai cột cho biểu đồ chi tiết; màn hình rộng từ 1800px dùng bốn cột; mobile một cột. Tổng quan vẫn chỉ có một đồ thị gọn.

## Kiểm chứng

| Kiểm tra | Kết quả |
| --- | --- |
| Backend Product | 61 passed, 1 skipped (test AI emulation 330s riêng, không chạy lại vì thay đổi này không đụng model); 100.76s |
| Quyền User | Login/CSRF, từ chối clean/fault/configure, bảo toàn quyền admin, mở/đóng simulation và emulation, cấm tắt lượt người khác, chủ lượt đóng được và raw giữ |
| Frontend | 16 tests passed, gồm 5 đường/hai trục/gaps, tám biểu đồ/min–max, không tự gọi lệnh mở khi render, disabled theo trạng thái |
| TypeScript/production build | npm run build đạt, gồm tsc --noEmit |
| E2E toàn bộ | 22 passed luồng chính + 1 passed restart; AI thật được tách runner riêng nên skip trong runner MOCK này |
| E2E mới | User bật/tắt/reopen, năm đường có nét vẽ thật từ simulation, tám biểu đồ trước và trong thu, hủy an toàn; desktop/mobile không overflow/pageerror |
| E2E ảnh cuối | Chạy riêng test mới sau khi đợi đủ điểm tạo nét: 1 passed, 7.0s |

Bằng chứng:

- Backend: `runtime/product/user_monitoring_20261204/backend.xml`.
- E2E toàn bộ: `runtime/product/e2e/ec67b0a31a/`.
- E2E ảnh cuối: `runtime/product/e2e/74c3c56e4c/`.
- [Tổng quan desktop](assets/product_user_monitoring_20261204/user-session-desktop.png), [mobile](assets/product_user_monitoring_20261204/user-session-mobile.png).
- [Đăng ký desktop](assets/product_user_monitoring_20261204/registration-signals-desktop.png), [mobile](assets/product_user_monitoring_20261204/registration-signals-mobile.png).

Ảnh dùng tín hiệu SIMULATION và AI MOCK có nhãn, không phải số đo vật lý. Đã xem lại ảnh và giữ nguyên dữ liệu/hồ sơ vận hành. Runner chỉ tạo DB/dataset trong runtime, đóng server test sau khi xong.

Lệnh tái kiểm riêng E2E (luôn có server simulation cô lập, không trỏ tới hardware đang chạy):

```powershell
.\.venv-product\Scripts\python.exe scripts/product_e2e.py --grep 'User session power'
```

## Áp dụng lên phiên hardware hiện tại

Backend có API mới nên refresh giao diện đơn thuần chưa đủ. Kết thúc phiên đang chạy an toàn hoặc Ctrl+C terminal server để lifespan gửi OFF/đóng phiên; đợi chương trình thoát. Sau đó chạy lại:

```powershell
.\scripts\product.ps1 -Action start -Config configs\product.hardware.local.json
```

Mở lại http://127.0.0.1:8001 và Ctrl+F5. User → Tổng quan → Bật hệ thống thu mùi; theo dõi đồ thị trước khi sang Đăng ký mẫu mùi. Không cần nạp lại ESP32 vì thay đổi này chỉ nằm ở Product.

Các nút mới chưa được bấm trên hardware trong lần triển khai. Cấu hình COM8/hardware và AI đã có được giữ nguyên.
