# Danh sách mẫu và hồ sơ Product — bản16/12/2026

Áp dụng Web User/Admin tại cổng8001. Hệ web thu dataset, pipeline Gallery Z+BME và quy trình phần cứng giữ nguyên.

## Khởi động bản đã cài

Frontend production đã build trong `product/frontend/dist`. Môi trường `.venv-product` đã có đủ dependency, không cần cài thêm package hoặc nạp firmware. Không cần migration schema mới hoặc reset database.

Backend đang chạy không tự nạp API mới. Nếu đang thu, hãy hoàn tất/hủy lượt phù hợp, tắt phiên an toàn trên web và kiểm tra OFF, sau đó dừng backend cũ. Chạy lại bằng đúng config đã dùng trước đó. Ví dụ hardware COM8 hiện có:

```powershell
$env:ROBONOSE_PRODUCT_CONFIG = (Resolve-Path configs\product.hardware.local.json).Path
.\.venv-product\Scripts\python.exe -m product.backend.cli serve
```

Hoặc dùng launcher hiện có:

```powershell
.\scripts\product.ps1 -Action start -Config configs\product.hardware.local.json
```

Mở http://127.0.0.1:8001, tải lại trang. Không chạy đồng thời hai backend sở hữu cùng database/thiết bị; đóng phiên web dataset trước khi bật Product dùng chung COM8. Quá trình triển khai không tự mở COM hoặc restart phiên đang chạy.

Nếu giao diện báo backend chưa hỗ trợ danh sách mới, cần khởi động lại backend, không phải xóa database hoặc thu lại mẫu.

## Xem và chọn mẫu

- Vào **Thư viện mẫu** hoặc Admin → **Mẫu mùi** là thấy ngay bảng mẫu. Không còn dropdown Chọn mẫu để mở danh sách.
- Gõ **Tìm tên mẫu** để lọc trực tiếp; chọn **Loại mẫu** để kết hợp điều kiện. Xóa từ khóa/chọn Tất cả để bỏ lọc.
- Mỗi trang20 dòng, có tổng kết quả và Trang trước/Trang tiếp. Tìm kiếm áp dụng cho toàn bộ dữ liệu được phép, không chỉ trang đang xem hoặc100 mẫu đầu.
- Bấm **Xem** trên dòng mẫu để mở chi tiết. **Chọn mẫu khác** quay về đúng từ khóa, bộ lọc và trang trước đó.
- Các con số tổng ở đầu thư viện là tổng trước khi lọc; số kết quả dưới bảng là số khớp điều kiện hiện tại.

Ở **Nhận diện danh tính / Phát hiện cà phê → Dùng mẫu đã lưu**, danh sách cũng hiện sẵn. Tìm tên, bấm **Chọn** ở dòng cần dùng rồi bấm nút nhận diện/cà phê.

Danh sách này gồm mọi mẫu **COMPLETE đã finalized, đúng quyền và cùng chế độ hiện tại**, kể cả REGISTERED và REVOKED. Vì vậy mẫu đăng ký như `sample1` hoặc mẫu đã thay/thu hồi tham chiếu như `Tai_xacminh_02` không còn bị ẩn chỉ do trạng thái tham chiếu. Mẫu ABORTED, chưa chốt, khác mode hoặc ngoài quyền vẫn không được chọn. Chọn được không bỏ qua kiểm tra file/hash/đầu vào của AI khi chạy.

Nếu query đang là reference, hệ thống loại chính mẫu đó và raw trùng khỏi gallery. Không còn reference khác thì báo chưa có hồ sơ mùi phù hợp; không tự so với chính mình. Chọn mẫu làm query không tự đăng ký lại mẫu đó.

Danh sách cập nhật nền khoảng5 giây; tìm kiếm đợi khoảng275ms sau khi gõ, bộ lọc áp dụng ngay. Từ khóa, lọc và trang lưu trên URL. Mẫu đã chọn được giữ riêng khi tìm kiếm/chuyển trang; không tự chọn sang mẫu khác hoặc tự chạy AI.

## Hồ sơ chỉ còn ba thao tác

1. **Thêm hồ sơ:** nhập tên, xác nhận đồng ý lưu mẫu, bấm Tạo hồ sơ. Mã kỹ thuật tự sinh.
2. **Đổi mẫu đăng ký:** mở hồ sơ hoặc bấm Đổi mẫu đăng ký. Mẫu hiện hành và danh sách mẫu có sẵn hiện ngay. Tìm/chọn dòng rồi bấm Đặt làm mẫu đăng ký; AI được chuẩn bị tự động.
3. **Xóa hồ sơ:** bấm Xóa hồ sơ ở đúng người, đọc tên trong xác nhận và bấm Xác nhận xóa. Bấm Không xóa hoặc Escape để hủy trước khi gửi.

Không có thêm nút Thu hồi đồng ý, khóa/mở khóa hoặc khôi phục. Hồ sơ đã thu hồi từ bản cũ vẫn có thể xóa; không tự kích hoạt lại.

Xóa làm hồ sơ biến mất khỏi danh sách, nơi chọn hồ sơ và tập tham chiếu nhận diện mới. **Mẫu đo, raw, liên kết kỹ thuật và lịch sử cũ vẫn giữ.** Các mẫu hoàn chỉnh còn lại vẫn chọn được làm query. Đây không phải xóa file đo hoặc xóa thông tin hồi tố khỏi kết quả cũ.

Hồ sơ đang có lượt đăng ký chưa kết thúc không được xóa; hoàn tất hoặc hủy lượt trước. Hệ thống không tự hủy lượt/tắt thiết bị khi xóa hồ sơ. Lỗi xóa hiện ngay trong hộp xác nhận, không báo thành công giả.

Xóa/thay hồ sơ làm gallery thay đổi nên điểm và thứ hạng Gallery Z+BME có thể đổi. Khi so kết quả giữa hai web, cần cùng query và đúng cùng tập tham chiếu.

## Các danh sách tương tự

Lịch sử lượt đo, danh sách hồ sơ, tài khoản Admin và nhật ký đều hiển thị dữ liệu ngay với tìm kiếm/phân trang phía trên hoặc dưới bảng. Lịch sử có lọc trạng thái, tài khoản có lọc hoạt động/đã khóa. Không tạo thêm nghiệp vụ hồ sơ hoặc báo cáo thống kê mới. Tổng quan vẫn giữ các khối tóm tắt, không đưa mọi danh sách vào một trang.

## Kiểm thử tách biệt

```powershell
.\.venv-product\Scripts\python.exe -m pytest tests/product -q
.\.venv-product\Scripts\python.exe scripts/product_simple_e2e.py --lists
.\.venv-product\Scripts\python.exe scripts/product_simple_e2e.py --real
```

Runner `--lists` dùng125 bản ghi mẫu và25 hồ sơ giả để kiểm danh sách, cộng các lượt thu simulation thật qua core để kiểm đổi mẫu/xóa/giữ raw. Tất cả ở DB/data riêng trong runtime. Runner `--real` chỉ kiểm AI bằng trọng số thật trên tín hiệu tổng hợp. Không dùng hồ sơ thật để thử xóa, không mở COM, không nghiệm thu mobile hay accuracy phần cứng.
