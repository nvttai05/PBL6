# Cập nhật RoboNose Product từ Web Admin

## Phát hành trên Windows

Dùng checkout cùng dòng updater này, Python 3.11, OpenSSL 3 và Node theo package.json. Chạy PowerShell từ repo. Mỗi bản có release ID mới và một changelog.

Tạo khóa một lần trên laptop, tại thư mục riêng đã được bảo vệ. OpenSSL hỏi mật khẩu bảo vệ private key trực tiếp.

    openssl genpkey -algorithm Ed25519 -aes-256-cbc -out C:\RoboNoseKeys\release-private.pem
    openssl pkey -in C:\RoboNoseKeys\release-private.pem -pubout -out C:\RoboNoseKeys\pbl6-2026.pem
    Get-FileHash C:\RoboNoseKeys\pbl6-2026.pem -Algorithm SHA256

Đối chiếu fingerprint ngoài web rồi đặt riêng public key pbl6-2026.pem trong /etc/robonose/trusted-release-keys trên Pi. Khi đổi khóa, xác nhận khóa mới rồi kiểm một bản với khóa mới trước khi bỏ khóa cũ. Private key ở lại laptop.

    Push-Location product/frontend
    npm ci
    npm run build
    Pop-Location
    py -3.11 -m product_updater.bundle build --source . --frontend product/frontend/dist --lock deploy/pi/requirements-arm64-cpu.lock --key-id pbl6-2026 --private-key C:\RoboNoseKeys\release-private.pem --release-id pbl6-0.7.2-r1 --version 0.7.2 --changelog CHANGELOG.txt --output robonose-0.7.2.zip
    py -3.11 -m product_updater.bundle verify --source . --keys C:\RoboNoseKeys --input robonose-0.7.2.zip

Khi cần wheel mới, thêm --wheels C:\RoboNoseWheels\arm64. Dùng wheel Linux ARM64 CPython 3.11 hoặc universal. Pi có thể dùng wheelhouse sẵn nếu hash trùng. Lock chỉ nhận package==version và SHA-256, gồm dependency bắc cầu. Công cụ chỉ đóng backend Product, frontend đã build, lock và wheel được chỉ định.

## Admin sau khi chuyển lần đầu

Đăng nhập qua HTTPS, vào **Quản lý phiên bản**, chọn ZIP và bấm **Kiểm tra gói**. Máy kiểm chữ ký, toàn bộ hash và tính tương thích. Khi trạm rảnh, Pi tạo venv riêng, cài offline và kiểm AI bằng config simulation tạm. Job READY mới có nút **Cập nhật**. Hoàn tất lượt thu, đóng phiên hardware và kiểm bơm/van đã dừng trước khi xác nhận. Updater tiếp tục nếu đóng tab hoặc mất mạng sau khi yêu cầu đã được nhận. Tab mở lại đọc trạng thái từ job bền vững. **Quay lại bản ổn định** dùng DB hiện tại.

Marker hardware-unconfirmed được ghi trước khi mở Serial. Updater chỉ kích hoạt khi trạm OFFLINE, phiên và lượt thu đóng, AI rảnh và bằng chứng OFF/flush đầy đủ. Nếu có sự cố thiết bị hoặc mất điện, không xóa marker để ép cập nhật. Kiểm tra thiết bị, log phiên và trạng thái vật lý trước khi vận hành lại. Cơ chế ACK ghi nhận trạng thái lệnh.

## Chuyển đổi lần đầu trên Pi

Cần chủ máy xác nhận thiết bị an toàn, chấp thuận chuyển đổi, thử một phiên quản trị dự phòng và cung cấp public key đã xác minh. Chuẩn bị đường dẫn /home/pi/robonose trên cùng filesystem cho current và releases. Giữ checkout HTTPS cũ để rollback.

1. Đóng phiên, dừng đúng backend cũ trong cửa sổ đã duyệt, sao lưu và kiểm archive bằng CLI backup Product. Sao lưu Caddyfile và config Product. Giữ DB, raw, log và backup ở đường dẫn hiện có. Tạo config đầu vào có đường dẫn tuyệt đối cho database_path, data_root, backup_root, log_path. Giữ cookie_secure và HTTPS origin đúng giá trị thực.
2. Dùng Python của Pi và bản build Admin đã kiểm để chuẩn bị cây release mới. Seed chỉ tạo cây mới. Đặt public key thật trong /etc/robonose/trusted-release-keys và kiểm checksum từ laptop. Thư mục do root quản lý, quyền đọc cho pi.

       PROD=/home/pi/PBL6/PBL6_web/pi-release/ROBONOSE_PRODUCT_PI4_BOOKWORM_ARM64_20261218
       STAGING=/home/pi/PBL6/PBL6_web/pi-update-staging
       PY="$PROD/.venv-product/bin/python"
       "$PY" deploy/pi/updater/seed.py --root /home/pi/robonose --source "$STAGING" \
         --frontend "$STAGING/runtime/product/frontend-http" --venv "$PROD/.venv-product" \
         --config "$REVIEWED_ABSOLUTE_CONFIG" --origin https://192.168.50.142 \
         --wheelhouse "$PROD/wheelhouse" \
         --wheelhouse "$PROD/runtime/product/deployment/wheelhouse-cpu"

3. Cài checkout updater và venv riêng đã kiểm vào /opt/robonose-updater, với quyền ghi dành cho quản trị hệ thống. Sao chép config seed updater.local.json sang /etc/robonose/updater.local.json, chỉnh trường keys trỏ tới thư mục mặc định do root quản lý và cấp quyền 0640 root:pi. Cài hai unit mẫu vào /etc/systemd/user và bỏ hậu tố .example. Chạy các unit qua systemd user của pi, kiểm syntax bằng systemd-analyze --user verify. Khi cần chạy qua logout/reboot, xác nhận riêng việc bật linger và tự khởi động. Pi hiện chưa bật linger. Updater gọi đúng một unit Product, không cần sudo.
4. Ghép Caddyfile.fragment vào site HTTPS hiện tại trước fallback Product. Chạy caddy validate với binary đã cài. Giữ bản Caddyfile cũ. Start hai unit qua systemctl --user sau khi 8001 trống và chỉ áp dụng Caddy sau khi backend qua health. Kiểm 8001/8011 chỉ nghe loopback, trạng thái yêu cầu cookie Admin, và cả ba trang thu mở đúng.
5. Trước lần update production đầu tiên, kiểm upload chữ ký laptop với đúng key ID. Staging dùng khóa test-only riêng và gói mẫu sẽ bị từ chối bởi Pi production khi chỉ cài public key thật.

## Rollback và phục hồi

- **Lỗi khi chuyển cấu trúc lần đầu.** Khi trạm đóng, dừng hai unit mới, trả Caddyfile đã lưu rồi validate và khởi động lại proxy. Start backend HTTPS cũ theo tài liệu bảo mật với config cũ và DB hiện tại.
- **Release lỗi.** Updater dừng bản mới, đổi symlink về release trước, start và kiểm lại. Giữ DB hiện tại, log job và backup. Sau gián đoạn lúc chuyển release, updater chọn rollback về bản trước.
- **Recovery required.** Giữ trạm đóng và xác minh OFF/flush. Dừng service managed, đọc jobs/<id>/job.json và stable.json để chọn release ổn định đã xác nhận. Tạo symlink tạm trỏ releases/<id> rồi dùng mv -T thay current trong cùng thư mục. Start service, kiểm health nội bộ từ Pi và HTTPS. Chỉ sau khi xác nhận release khỏe, dừng riêng robonose-updater.service và chạy công cụ xác nhận phục hồi từ checkout updater, rồi khởi động lại updater.

      cd /opt/robonose-updater && .venv/bin/python deploy/pi/updater/recover.py /etc/robonose/updater.local.json --release RELEASE_ID --confirm-off

  Công cụ xác minh health trước khi dỡ marker maintenance. Nếu chưa xác nhận được an toàn, để trạm đóng.
- Log dưới journal của hai unit và jobs/<id>/prepare.log. Log kỹ thuật chỉ xem trên Pi. Bản chạy, bản trước, job và backup được giữ. V1 không có tự động xóa.

Code ký hợp lệ chạy với quyền của Product. Bảo vệ private key và review source trước khi ký. ZIP không có payload updater, firmware, schema hay model. [OpenSSL Ed25519](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/) · [systemd service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)
