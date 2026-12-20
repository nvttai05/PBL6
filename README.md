# Source RoboNose

RoboNose là hệ thống thu và phân tích tín hiệu cảm biến mùi. Raspberry Pi chạy Product User/Admin, xử lý dữ liệu và nhận kết quả model. ESP32-S3 đọc cảm biến và điều khiển các pha thu. Product hỗ trợ đăng ký mẫu, đối sánh danh tính bằng Gallery Z+BME, F2 hoặc J3, chọn mẫu tham chiếu bằng L2 và phát hiện cà phê bằng V6A.

## Cấu trúc mã nguồn

| Đường dẫn | Nội dung |
| --- | --- |
| `product/backend/` | API FastAPI, tài khoản, hồ sơ, quản lý lượt thu, kết quả, migration SQLite và LED |
| `product/frontend/` | Mã nguồn React/TypeScript cho User và Admin |
| `frontend/` | Bản giao diện đã build để chạy ngay cùng backend |
| `product_updater/`, `deploy/pi/` | Quản lý phiên bản OTA, cấu hình HTTPS, công cụ ký và mẫu unit systemd |
| `robonose_s3/`, `firmware/RoboNose_Dataset_S3/` | Giao tiếp thiết bị trên Pi, mã nguồn ESP32-S3 và thư viện Bosch BME68x |
| `product/ai_extensions/`, `BAN_GIAO_ROBONOSE_3_MODELS/`, `runtime/model-extension/` | Mã dự đoán, trọng số và cấu hình cần cho các model Product |
| `tests/`, `fixtures/` | Kiểm thử LED, OTA và firmware bằng thiết bị giả lập |

## Các phiên bản Product

- Gốc **A 0.7.40**, commit `7789ded`. Đây là mã nguồn mặc định của thư mục giải nén. LED cà phê báo trong 3 giây.
- Demo **B 0.7.42**, commit `cd85420`. Tông giao diện tím và LED cà phê báo trong 8 giây. Cà phê sáng liên tục, không cà phê tăng rồi giảm sáng hai vòng.
- Để xem hoặc dựng source B, áp dụng patch từ thư mục gốc bằng `git apply ota/0.7.42-violet.patch`. Dựng gói OTA có chữ ký theo `deploy/pi/updater/README.md` với frontend trong `frontend/`. Tạo và quản lý khóa riêng trên máy phát hành.

Các thành phần runtime model cần thiết được giữ nguyên. Hồ sơ người dùng, DB và mẫu thu production, kho embedding tham chiếu cũ, khóa ký, chứng thư cục bộ, môi trường cài sẵn, log và tệp làm việc nội bộ không nằm trong gói source.

## Chạy kiểm tra trên Raspberry Pi

Môi trường đã dùng là Raspberry Pi 4, Raspberry Pi OS Bookworm ARM64 và Python 3.11. Từ thư mục giải nén, tạo venv rồi cài dependency theo lock ARM64. Cài online dùng nguồn wheel tương thích với hash trong lock. Khi dùng kho wheel offline của hệ thống, truyền đường dẫn từng thư mục bằng `--find-links` và thêm `--no-index`.

```bash
python3 -m venv .venv-product
.venv-product/bin/python -m pip install --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu -r deploy/pi/requirements-ota-arm64.lock
export ROBONOSE_PRODUCT_CONFIG="$PWD/configs/product.pi.example.json"
.venv-product/bin/python -m product.backend.cli migrate
.venv-product/bin/python -m product.backend.cli create-admin --username admin
.venv-product/bin/python -m product.backend.cli serve
```

Mở `http://127.0.0.1:8001/login` trên Pi. Cấu hình mẫu chạy simulation, giới hạn ở loopback, tạo DB mới và không mở ESP32 hay GPIO. Để build lại frontend, dùng Node theo `product/frontend/package.json` rồi chạy `npm ci` và `npm run build` tại `product/frontend/`. Build mới nằm trong `product/frontend/dist/`.

Khi thử trên phần cứng, triển khai cấu hình riêng theo `deploy/pi/security/README.md` và `deploy/pi/updater/README.md`. Xác nhận cổng ESP32, kiểu kết nối, khóa OTA và địa chỉ HTTPS của máy đích trước khi chạy. Phần firmware đi kèm là source phiên bản **3.1.0**, revision **usb_irq_handoff.v3**. Kiểm tra cấu hình board thật trước khi build hoặc nạp. Mã nguồn đi kèm không xác nhận bản binary đang nằm trên từng thiết bị.

## Chạy kiểm thử

```bash
.venv-product/bin/python -m pytest -q tests/test_result_led.py tests/test_product_update.py tests/test_firmware_contract.py
```

Bài kiểm firmware C++ cần g++ hoặc clang++. File `SHA256SUMS.txt` ghi checksum nội dung source đã đóng gói.
