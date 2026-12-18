# Chuẩn bị firmware PWM và trình diễn OTA Product A/B

## File bàn giao

Thư mục trên Pi là `/home/pi/PBL6/PBL6_web/robonose-pwm-ota-artifacts`. Kiểm tra file nhận được với `SHA256SUMS`.

- `robonose-esp32-3.2.0-full-sketch.zip` chứa cả thư mục `RoboNose_Dataset_S3` với `.ino`, `.cpp`, `.h`, `.c` và Bosch BME68x vendor.
- `robonose-esp32-3.1.0-source-reference.zip` lưu source cũ từ commit trước OTA. Chưa có bộ binary/partition/offset khôi phục đã đối chiếu với flash của thiết bị thật.
- `robonose-pwm-managed-a.tar.gz` là cây seed A version `0.7.30`, release ID `baseline`. Trỏ launcher đến seed bằng cơ chế triển khai có sẵn. Provision đường dữ liệu, cấu hình vận hành, trust store và venv riêng.
- `robonose-pwm-b-0.7.34-STAGING.zip` là B đã ký staging, release ID `pi-pwm-b-0.7.34`. Dùng ở staging có public key `staging-public-keys/pwm-staging-20261218.pem`. Production cần B ký bởi khóa đã được production tin cậy.

## Trước khi chọn cách nạp MCU

1. Xác nhận nhãn module/board, driver bơm, nguồn, dây, công cụ đã nạp thành công, FQBN, Arduino-ESP32 core, chế độ USB/CDC, cổng và partition/flash/PSRAM thật. Báo cáo cũ ghi Arduino CLI 1.5.1/core 3.3.12, profile compile-only `esp32:esp32:esp32s3` với `hwcdc`, 4M, PSRAM disabled, partition default. Cấu hình này chưa được chốt cho board đang vận hành. Hồ sơ ELF có `CPUFreq=240` và `FlashMode=qio` thuộc bản sự cố v2 cũ.
2. Chuẩn bị bộ file phục hồi đúng board hoặc quy trình backup/restore đã xác minh, gồm thông tin flash, bootloader, partition và các thành phần theo chính recipe đã dùng. Giữ log nạp, hash và cấu hình cùng nhau. Nếu chưa có đường phục hồi, giữ nguyên ESP32. Bản ghi phiên 15:28:13 ngày 18/12/2026 báo `3.1.0 / usb_irq_handoff.v3` và OFF khi đóng, thiếu hash để đối chiếu source với flash.
3. Xác nhận cửa sổ bảo trì, trạm đã kết thúc, ESP32 xác nhận OFF, writer đã flush, tty đã nhả và không còn chương trình chiếm cổng. Phối hợp người phụ trách phần cứng khi cấp nguồn hoặc thử bơm. Dải code mặc định **80–80%, bước 1%**. Dải 70–90% trong native test chỉ dùng cho mock. Sau khi dải và khả năng khởi động/chạy ổn được xác minh, pin cùng min/max/step trong firmware và khóa `pump_pwm_bounds` của config Product dùng chung A/B. A đọc được config và vẫn vận hành cố định 80%.

## Cách 1. Arduino CLI trên Pi

Dùng khi đã có CLI/core ARM64 đã đối chiếu. Không tìm thấy chúng tại các vị trí đã kiểm trên Pi trong lượt triển khai này, nên chưa tạo BIN/ELF đích. Đặt biến theo đúng biên bản board đã duyệt. Chạy compile trước, lưu log/profile, kiểm checksum bộ file build, rồi dùng upload với cùng FQBN/options và thư mục build. Lệnh upload không biên dịch sketch. [Arduino CLI compile](https://arduino.github.io/arduino-cli/1.5/commands/arduino-cli_compile/) · [Arduino CLI upload](https://arduino.github.io/arduino-cli/1.5/commands/arduino-cli_upload/)

```bash
# FQBN gồm các menu option đã xác minh của board.
arduino-cli version
arduino-cli core list
mkdir -p "${BUILD_MOI:?Thieu thu muc build}"
set -o pipefail
arduino-cli compile --fqbn "${FQBN_DA_XAC_MINH:?Thieu FQBN}" \
  --build-path "$BUILD_MOI" "${SKETCH_DA_GIAI_NEN:?Thieu thu muc sketch}" \
  2>&1 | tee "$BUILD_MOI/compile.log"
```

Sau khi kiểm log, artifact, quyền nạp và đường tty đã duyệt, chạy lệnh riêng sau.

```bash
arduino-cli upload --fqbn "${FQBN_DA_XAC_MINH:?Thieu FQBN}" \
  --input-dir "${BUILD_MOI:?Thieu thu muc build}" \
  --port "${TTY_DA_XAC_MINH:?Thieu tty da xac minh}" --verify --verbose \
  "${SKETCH_DA_GIAI_NEN:?Thieu thu muc sketch}"
```

Giữ các file mà recipe của board sinh ra, bao gồm ELF để truy vết và bộ BIN/partition/bootloader cần cho đường phục hồi. Ghi output log có thông tin vùng flash từ công cụ thực tế và dùng chính recipe này khi phục hồi.

## Cách 2. Arduino IDE trên laptop Windows

1. Chép ZIP full sketch về máy, kiểm SHA-256, giải nén và mở `RoboNose_Dataset_S3/RoboNose_Dataset_S3.ino`. Giữ toàn bộ file cùng thư mục.
2. Chọn phiên bản core, board, USB mode, CDC, flash, partition và PSRAM theo cấu hình đã kiểm. Nếu triển khai dải đã duyệt, `config.h` trong sketch phải có cùng min/max/step như hồ sơ build. Chọn **Verify** trước. Lưu version/core, Tools settings, log và bộ binary liên quan nếu xuất build.
3. Chọn đúng cổng của board trong thời gian bảo trì. Đóng Serial Monitor và công cụ khác đang giữ cổng. Dùng **Upload**. Xác nhận log thành công rồi đóng cổng nạp trước khi trả thiết bị cho Product.

## Sau nạp và quy trình phục hồi MCU

Kiểm boot OFF với tải ở trạng thái đã được người vận hành xác nhận. Kiểm HELLO `3.2.0 / pump_pwm_monitor.v5`, capability, bounds/step, đúng profile và kết quả kiểm USB. Việc đọc HELLO để kiểm boot OFF chỉ thực hiện trong cửa sổ bảo trì bằng một công cụ sở hữu cổng, trước BEGIN và theo phương án người phụ trách thiết bị duyệt. Sau đó mới mở phiên bằng Product A, kiểm mốc 80%, kết thúc và xác nhận OFF. Kiểm B trong MONITOR với dải đã duyệt, đối chiếu ACK, telemetry và tín hiệu PWM/phản ứng bơm bằng dụng cụ phù hợp. Nếu thử thu hoặc vệ sinh, kiểm có sample 80% mới trước BASELINE.

Nếu firmware mới không boot an toàn hoặc handshake không hợp lệ, duy trì trạng thái OFF và dùng bộ phục hồi đã kiểm bằng cùng recipe, tools và cấu hình board. Xác nhận HELLO phiên bản cũ và luồng 80% trước khi tiếp tục. Rollback web bình thường B → A giữ nguyên firmware 3.2.0.

## Demo OTA ứng dụng trên web

1. Provision managed A trước buổi demo, dùng seed/launcher, updater, unit, Caddy và cơ chế key đã có. Với production, sao lưu và kiểm backup DB/raw/config/Caddy, xác nhận trạm OFF, AI/tác vụ/writer rảnh và không có owner serial cạnh tranh trước khi chuyển. Giữ khóa staging trong staging.
2. Chép B và `SHA256SUMS` từ Pi về laptop, qua SFTP hoặc `scp` tới IP/hostname Pi đang dùng. Dùng đúng ZIP của môi trường đã ký. Ví dụ trên PowerShell.

```powershell
$PiAddress = Read-Host 'IP hoặc hostname của Pi'
$Artifacts = '/home/pi/PBL6/PBL6_web/robonose-pwm-ota-artifacts'
scp "pi@${PiAddress}:${Artifacts}/robonose-pwm-b-0.7.34-STAGING.zip" .
scp "pi@${PiAddress}:${Artifacts}/SHA256SUMS" .
Get-FileHash .\robonose-pwm-b-0.7.34-STAGING.zip -Algorithm SHA256
```

3. Mở A, vào **Thiết bị & tín hiệu → Phiên thiết bị**, kiểm 80% và giao diện chưa có slider. Kết thúc an toàn. Xác nhận OFF, writer đã flush và serial đã được trả.
4. Mở **Quản lý phiên bản → Kiểm tra gói → Cập nhật**. Đối chiếu release ID thực, job thành công và health. B khởi động ở OFFLINE. Mở phiên bằng tay, thấy màu nút mới và khối PWM. Chọn một mức đã nghiệm thu, bấm **Áp dụng**, đối chiếu giá trị ESP32 xác nhận. **Về 80%** để phục hồi mức mặc định. Trong simulation slider bị khóa.
5. Nếu có lượt demo thu hoặc vệ sinh, kiểm yêu cầu đồng thời bị khóa, ESP32 về 80% và có telemetry mới trước START. Sau khi kết thúc phiên và xác nhận OFF, mở **Quản lý phiên bản → Quay lại bản ổn định**. Kiểm lại release A, không slider và 80% khi mở phiên tiếp theo. Trong đoạn demo này, các thao tác cập nhật diễn ra trên web và firmware MCU giữ nguyên.

## Ký B cho web chính trên laptop Windows

Lấy `robonose-pwm-b-0.7.34-WINDOWS-SIGNING-KIT.zip` và `WINDOWS-SIGNING-KIT.sha256` ở thư mục artifact trên Pi. Kiểm SHA-256 trên laptop rồi giải nén. Bộ này chỉ cần Python 3.11 và OpenSSL 3. Bên trong có các file payload đã test và công cụ ký gốc. Dùng khóa production đang được chủ hệ thống quản lý nếu đã có. Nếu tạo khóa mới, chạy từ PowerShell.

```powershell
$KeyDir = Join-Path $env:LOCALAPPDATA 'RoboNoseKeys'
New-Item -ItemType Directory -Force $KeyDir | Out-Null
$Private = Join-Path $KeyDir 'release-private.pem'
$Public = Join-Path $KeyDir 'robonose-prod-2026.pem'
if ((Test-Path $Private) -or (Test-Path $Public)) { throw 'Đã có file khóa. Xác nhận và tái sử dụng cặp khóa hiện có.' }
openssl genpkey -algorithm Ed25519 -aes-256-cbc -out $Private
if ($LASTEXITCODE -ne 0) { throw 'Không tạo được khóa' }
openssl pkey -in $Private -pubout -out $Public
if ($LASTEXITCODE -ne 0) { throw 'Không xuất được public key' }
Get-FileHash $Public -Algorithm SHA256
```

Mở PowerShell trong thư mục `signing-kit` đã giải nén. Chuẩn bị mật khẩu để nhập khi OpenSSL hỏi, công cụ ký hiện có giới hạn 15 giây cho mỗi lần gọi OpenSSL. Không đặt mật khẩu trong lệnh hoặc file log.

```powershell
$KeyDir = Join-Path $env:LOCALAPPDATA 'RoboNoseKeys'
$Public = Join-Path $KeyDir 'robonose-prod-2026.pem'
py -3.11 .\sign_b.py --private-key (Join-Path $KeyDir 'release-private.pem') --public-key $Public --output-dir .\signed
if ($LASTEXITCODE -ne 0) { throw 'Ký hoặc kiểm chữ ký chưa thành công' }
Get-FileHash .\signed\*.zip -Algorithm SHA256
```

Chuyển file **public** `robonose-prod-2026.pem` và ZIP `robonose-pwm-b-0.7.34-PRODUCTION-REHEARSAL.zip` lên Pi, rồi đối chiếu SHA-256 PEM với số hiển thị trên laptop qua kênh quản trị. Giữ khóa riêng trên laptop. ZIP `robonose-pwm-b-0.7.34-PRODUCTION-DEMO.zip` để sẵn trên laptop. Hai gói có cùng version, code, assets và các hash payload, với release ID lần lượt `pi-pwm-b-0.7.34-check` và `pi-pwm-b-0.7.34`. Updater hiện chặn ID đã tồn tại, vì vậy dùng REHEARSAL để nghiệm thu, rollback về A rồi giữ gói DEMO chưa từng upload vào hệ thống cho buổi trình diễn.
