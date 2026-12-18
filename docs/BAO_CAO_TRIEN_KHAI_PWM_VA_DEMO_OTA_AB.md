# Báo cáo triển khai PWM bơm và OTA Product A/B

## Kết quả và phạm vi

Source nằm tại `/home/pi/PBL6/PBL6_web/pi-pwm-ota-staging`, nhánh `feature/pi-pwm-ota`. Mốc trước khi sửa là `baf2cdf`. Nhánh `ota/pwm-baseline-a` chốt shared host tương thích firmware mới tại `18c1125`. Bổ sung backend/UI B ở commit `46909b3`. Mọi công việc triển khai tại staging riêng và dùng DB mới. Web chính và ESP32 thật vẫn giữ bản đang vận hành. Kiểm chỉ đọc thấy backend vẫn lắng nghe 8001, Caddy active, DB không có phiên HARDWARE ACTIVE và phiên gần nhất ghi CLOSED với OFF đã xác nhận. Không restart production, mở tty hoặc nạp MCU.

| Lớp | Thay đổi |
| --- | --- |
| Firmware | `firmware/RoboNose_Dataset_S3/{config.h,trial_engine.cpp,trial_engine.h,runtime.cpp}` bổ sung `SET_PWM`, PWM revision và sample straddle; boot/preflight/BEGIN ticket, lease 15 giây, PING và OFF vẫn do ESP32 sở hữu. Cache so payload theo verb/arg chính xác, giữ request ID. ACK dương sau khi kiểm trạng thái và sau driver nhận lệnh thành công. Không đổi route van khi chỉnh PWM. START chặn duty khác 80%. |
| Shared host A/B | `robonose_s3/{usb_protocol,serial_device,hardware}.py` kiểm handshake đúng version/revision, profile, boot OFF, BME/USB IRQ và dải, phân tách phase epoch với PWM revision, giữ ưu tiên OFF, nhận ACK theo boot/session/ID. Raw tiếp tục ghi trường duty lấy từ MCU. ACK cùng ngữ cảnh và wire/event giữ thông tin đổi duty. `emulator.py` bổ sung profile giả lập để kiểm hai thế hệ firmware. |
| Product A | Seed giữ frontend production, vận hành 80% và thiếu POST chỉnh duty. Có thể parse cấu hình dải chung để B → A không lỗi, nhưng quyền phát `SET_PWM` chưa được bật trong A. |
| Product B | `product/backend/api/workflows.py`, adapter hardware và `services/{measurement,pump_pwm}.py` dùng Admin + CSRF + Origin, job và audit theo phiên. Worker dùng queue cũ, không chờ ACK trong HTTP hay mở owner serial thứ hai. Reservation Start/vệ sinh giữ bằng station slot, đưa PWM về 80 khi cần, kiểm ACK và mẫu mới qua barrier rồi mới START. Yêu cầu hủy khi đang reset PWM giữ reservation đến khi xác nhận/reset lỗi. ACK đến trước snapshot được chờ ở worker. |
| UI B | `product/frontend/src/{workflows.tsx,types.ts,styles.css}` thêm slider, Áp dụng, Về 80%, giá trị ESP32 xác nhận và lý do khóa tại tab Admin **Phiên thiết bị & bảo trì**. Nút chính tại khối này có màu nhấn mới. Không gửi lệnh khi kéo. UI User giữ các luồng hiện hành. |
| OTA | Dùng seed/updater/launcher/systemd/Caddy và allowlist đang có. A/B chia sẻ core tại seed. Bundle B gồm backend, frontend và lock có hash; firmware, shared core, model, schema, raw/DB, khóa riêng và cấu hình máy nằm ngoài ZIP. |

Firmware mới báo **`3.2.0 / pump_pwm_monitor.v5`**, capability **`pump_pwm_monitor_v1`**. Source hiện pin **min 80%, max 80%, bước 1%**. B chỉ mở slider hardware khi dải đã duyệt trong `pump_pwm_bounds` trùng chính xác với HELLO và dải chứa mức khác 80%. Native mock dùng 70–90%, bước 5%. Đây là dải giả lập, không lấy làm dải vận hành.

Timing Pi được giữ nguyên theo config production đã khảo sát **BASELINE 60 giây, WAIT chuẩn bị 30 giây và ổn định 60 giây, EXPOSURE 120 giây, RECOVERY 30 giây**. Product vẫn gửi CONFIG từ settings hiện hành. Không đổi dữ liệu, model Gallery Z+BME/F2, cà phê V6A, thuật toán, QC, ngưỡng, LED hay bảo mật. LED production đã đặt disabled từ trước. Scope PWM chỉ có trong kỳ MONITOR rảnh của HARDWARE và không lưu duty demo làm default.

## Artifacts và cách xác minh

Thư mục `/home/pi/PBL6/PBL6_web/robonose-pwm-ota-artifacts` chứa A, gói B, sketch, public key staging, checksum và bằng chứng kiểm thử.

| File | Nội dung |
| --- | --- |
| `robonose-pwm-managed-a.tar.gz` | Seed `baseline`, version `0.7.30`. Chứa source backend/core, frontend A và metadata. Venv, trust store, cấu hình và DB vận hành được provision riêng. |
| `robonose-pwm-b-0.7.34-STAGING.zip` | B `pi-pwm-b-0.7.34`, version `0.7.34`. Changelog “Đổi màu nhấn Admin; thêm điều khiển PWM ngoài lượt đo”. Đã xác minh chữ ký và allowlist bằng khóa staging; production cần ký với khóa tin cậy đã duyệt. |
| `robonose-esp32-3.2.0-full-sketch.zip` | Folder sketch đầy đủ 24 file, kiểm ZIP toàn vẹn. Firmware chưa build đích cho board đang lắp. |
| `robonose-esp32-3.1.0-source-reference.zip` | Source firmware cũ trong commit backup. Chưa có bộ BIN/offset/partition phục hồi đã xác minh. |
| `BUILD_MANIFEST.json`, `SHA256SUMS` | Hash artifact, provenance firmware, Git của A/B và hash backend/frontend liên quan. |

Bản ghi trạm 15:28:13 ngày 18/12/2026 ghi firmware `3.1.0 / usb_irq_handoff.v3`, serial USB JTAG native, đóng với OFF và duty 0. HELLO chỉ đối chiếu được version/revision. Thiếu hash binary và FQBN/Tools xác minh từ lần nạp thật. Pi có g++ để test host, chưa tìm thấy Arduino CLI/core ARM64, nên chưa tạo BIN/ELF MCU. Hướng dẫn nạp cho cả Pi và Arduino IDE Windows nằm ở `HUONG_DAN_NAP_FIRMWARE_PWM_VA_DEMO_OTA.md`.

## Kiểm thử

- Native C++ và host/USB test kiểm parser, range/step, idempotency, NACK ở OFF/đang thu, driver fault/OFF, PING ở duty khác 80%, lease và START. Test Qt đồ thị riêng cần PySide6, chưa chạy trong venv Product. Kết quả 59 test host/USB/firmware đã qua, cùng chương trình native PWM riêng. Xem `firmware-host-tests.log`.
- Byte transport emulator kiểm A/B với MCU legacy và mới, PWM 80% khi START, OFF khi đóng. Test worker kiểm stale ACK, thứ tự reset, mẫu qua barrier và timeout không phát lại lệnh. Pytest Product có 49 test qua, sau đó chạy 9 test PWM riêng, trong đó có thêm 2 ca qua worker và queue thật kiểm luồng thu/vệ sinh về 80% trước START. Bộ 49 test gồm User 403, CSRF/Origin, kiểu số chặt, OTA allowlist/hash, inference/LED hiện có.
- TypeScript/Vite và Vitest dùng Node trên Pi. Test UI kiểm slider chỉ gửi một lệnh sau Áp dụng, giữ draft và giữ duty thực khi NACK, khóa với firmware legacy. 30 test Vitest qua với một worker. TypeScript/Vite build A và B; frontend A build lại khớp từng byte với artifact đã chạy. Xem `frontend-tests.log`.
- Staging dùng Chromium qua HTTPS loopback, updater thật, Product user unit thử và DB cô lập. Bản thử đầu xác minh SHA-256 đã từ chối wheel Torch khác lock trước khi switch. Bổ sung kho Torch CPU từ bộ cài trước, kiểm đã khớp SHA-256 rồi tiếp tục với lock nguyên vẹn.
- Release `pi-pwm-b-0.7.34` đã cài từ trình duyệt, tiếp tục sau khi đóng tab, lên OFFLINE và qua health-check. B → A qua nút rollback giữ phiên đăng nhập và trở lại giao diện không có slider. Gói thử có chữ ký hợp lệ nhưng thiếu tham chiếu JS trong HTML bị lỗi health sau switch, updater tự trả về A. SQLite staging giữ schema `0003_model_selection` và qua `quick_check`. Kết quả E2E cuối và trạng thái job ghi ở `staging-e2e.log` và `staging-job-evidence.json`. Ảnh A/B lấy từ staging simulation. Mức áp thật và bơm vật lý vẫn chưa kiểm.

## Còn chờ trước khi áp dụng production

Xác minh board và bộ Tools/FQBN/core từ hồ sơ nạp thành công, chuẩn bị bộ phục hồi tương ứng, kiểm dải chạy bơm/driver/nguồn, xây BIN/ELF, nạp và nghiệm thu trong cửa sổ bảo trì được duyệt. Chuẩn bị trust production, managed updater và A ở OFF/drained trước buổi demo. Quy trình web A → B → A chỉ cập nhật ứng dụng Pi. Firmware 3.2.0 đã nghiệm thu một lần có thể giữ xuyên suốt khi chuyển ứng dụng. Đây là yêu cầu tương thích đã kiểm trên emulator, chưa là chứng nhận trên hardware thật.
