# Product User: đăng ký và nhận diện đơn giản

**Cập nhật16/12/2026:** đã có chọn mọi mẫu hoàn chỉnh, bảng danh sách hiển thị sẵn và xóa hồ sơ. Thao tác mới thay các mô tả chọn query/giữ dropdown ở bản dưới: xem [PRODUCT_LISTS_PROFILES_RUN.md](PRODUCT_LISTS_PROFILES_RUN.md).

Cập nhật 13/12/2026, Asia/Saigon. Áp dụng cho Product trên cổng 8001, không phải web thu dataset cổng 8000. Hướng dẫn này thay các bước chọn mục đích, xác minh 1:1 và gán thủ công sau khi thu trong tài liệu Product cũ.

## Chạy bản mới

Đã build frontend vào `product/frontend/dist`. `.venv-product` có đủ dependency AI, `pip check` đạt. Không cần cài lại hoặc nạp firmware cho thay đổi này.

Đã chuyển `configs/product.local.json`, `configs/product.hardware.local.json` và `configs/product.ai.example.json` sang:

```json
{
  "ai_adapter": "plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI",
  "ai_timeout_s": 120
}
```

File local là cấu hình simulation; file hardware vẫn giữ COM8 và cấu hình đo hiện hành. Không đổi đường dẫn DB/data, timing, cổng hoặc transport. File example Product nền vẫn dùng unconfigured để không yêu cầu AI cho lần cài nền tảng đầu tiên.

**Server đã chạy không tự đổi adapter khi sửa JSON.** Kết thúc lượt đang thu, tắt phiên bằng giao diện, kiểm tra OFF rồi dừng backend cũ. Sau đó chạy lại bằng đúng cấu hình:

```powershell
.\scripts\product.ps1 -Action start -Config configs\product.hardware.local.json
```

Mở http://127.0.0.1:8001 và tải lại trang. Chỉ một chương trình sở hữu COM8: đóng phiên web thu dataset trước khi bật phiên Product. Việc triển khai này không tự dừng server đang chạy hoặc mở COM.

Nếu muốn chạy Python trực tiếp với frontend đã build:

```powershell
$env:ROBONOSE_PRODUCT_CONFIG = (Resolve-Path configs\product.hardware.local.json).Path
.\.venv-product\Scripts\python.exe -m product.backend.cli serve
```

Không cần migration schema mới; cơ chế tự động dùng các bảng và cột JSON hiện có. Không reset DB.

## Kiểm tra AI riêng trước khi bật thiết bị

Lệnh dưới chỉ nạp model và kiểm hash, không tạo StationService hoặc mở Serial:

```powershell
.\.venv-product\Scripts\python.exe -m product.ai_extensions.gallery_z_bme.check
```

REFERENCE, IDENTIFICATION và COFFEE cần READY, synthetic=false. Identity bắt đầu bằng `gallery_z_bme.product.reconstructed.v1`. Không yêu cầu VERIFICATION vì chức năng 1:1 đã bỏ.

Gallery Z+BME là bản tái dựng được duyệt, V4 **không lọc**, trọng số **0.15 / 0.57 / 0.28**. Chưa xác nhận khớp runtime gốc hoặc accuracy trên mùi thật; điểm đối sánh không phải xác suất. Thiếu model không tự chuyển sang legacy. Cà phê giữ model và tiền xử lý cũ.

## Thao tác trên web

1. Tổng quan: bật hệ thống thu mùi, chờ trạm sẵn sàng. Có đồ thị chung năm cảm biến.
2. **Đăng ký mẫu mùi**: chọn hồ sơ hoặc Tạo hồ sơ mới. Hồ sơ vừa tạo tự được chọn. Nếu đã đăng ký, xuất hiện một dòng cảnh báo thay mẫu. Bấm **Bắt đầu thu**.
3. Theo dõi countdown, hướng dẫn và tám biểu đồ. Không chọn mục đích hoặc tác vụ AI. Có **Hủy lượt**, không có Pause/Resume.
4. Thu hoàn tất: hệ thống tự lưu, liên kết với hồ sơ, thay tham chiếu cũ cùng mode và tự chuẩn bị AI. Không cần vào chi tiết mẫu để gán lại. Hủy hoặc dữ liệu không hợp lệ giữ mẫu đăng ký cũ. Raw/lịch sử luôn giữ.
5. **Nhận diện danh tính**: chọn Thu mẫu mới, đặt tên tùy chọn rồi thu; hoặc Dùng mẫu đã lưu, chọn query và bấm Nhận diện danh tính. Mẫu mới tự lưu rồi chạy AI, không cần bấm thêm.
6. Kết quả chính là tên người gần nhất. Bấm **Chi tiết kết quả** để xem Top 3 người khác nhau, điểm từng người và thông tin kỹ thuật. Đồng hạng đầu trả chưa có danh tính gần nhất duy nhất; không tự chọn ngẫu nhiên. Chỉ có một người thì kết quả không có ý nghĩa phân biệt với người khác.
7. **Phát hiện cà phê**: thu mới hoặc chọn query đã lưu, cùng cách thao tác. Thu mới cũng có tám biểu đồ và tự phân tích khi lưu xong.

Tên mẫu chỉ để hiển thị; danh tính liên kết bằng person_id, không suy từ tên folder. Query trống tên tự dùng `sampleN_YYYY-MM-DD`. Hồ sơ cũ hợp lệ tự chuẩn bị lại cho pipeline mới từ raw, không cần đo lại chỉ vì đổi model. Mẫu chưa tương thích được báo trạng thái thật, không sửa raw để ép qua kiểm tra.

Rời trang không dừng thu hoặc tác vụ tự động. Theo dõi lại bằng thanh lượt đo hoặc lịch sử lượt. Tải lại trang kết quả mẫu đã lưu vẫn giữ job trong URL. Nếu AI lỗi có nút Thử lại AI trên lượt hoàn tất; mẫu đăng ký có Chuẩn bị lại AI trong hồ sơ/thư viện.

## Rollback có chủ đích

Sau khi kết thúc phiên an toàn, đổi `ai_adapter` trong đúng cấu hình về `plugin:product.ai_extensions.legacy_models:LegacyModelsAI`, rồi khởi động lại. Không tự fallback. Artifact và lịch sử legacy được giữ; UI vẫn theo luồng mới và không cung cấp lại 1:1. Không xóa model nền vì nhánh Gallery và cà phê vẫn cần các artifact hiện có.

## Kiểm thử tách biệt

```powershell
.\.venv-product\Scripts\python.exe -m pytest tests/product -q
.\.venv-product\Scripts\python.exe scripts/product_simple_e2e.py
.\.venv-product\Scripts\python.exe scripts/product_simple_e2e.py --real
```

Hai runner tạo DB, datasets và server riêng trong `runtime/product/simple_user_e2e`; không dùng database vận hành hoặc COM. Runner `--real` dùng trọng số thật trên tín hiệu tổng hợp. Chỉ kiểm desktop; không thay thiết kế hay nghiệm thu mobile.
