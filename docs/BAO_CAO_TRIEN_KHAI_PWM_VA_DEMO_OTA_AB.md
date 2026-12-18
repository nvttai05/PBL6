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

## Chuẩn bị production ngày 19/12/2026

| Hạng mục | Trạng thái và bằng chứng |
| --- | --- |
| Web chính | Backend CLI hiện tại vẫn dùng loopback 8001 và Caddy chạy trên HTTPS cổng 443. Lúc kiểm tra không có updater lắng nghe 8011, mô tả unit production chưa được cài, không thấy thư mục trust production và không có tty mở bởi backend. DB không ghi phiên ACTIVE hoặc AI PENDING/RUNNING tại lúc chụp. Điều kiện này phải kiểm lại ngay trước cutover. |
| Backup production | Đã tạo snapshot SQLite bằng SQLite backup API, kiểm schema `0003_model_selection`, integrity và foreign keys. Backup theo cơ chế Product đã đọc 85 file thuộc cây dữ liệu, đối chiếu danh sách/size/mtime ổn định trước và sau. Đã restore thử trong thư mục cô lập, kiểm file theo hash và DB integrity. Archive, snapshot và config gốc có quyền truy cập riêng trong `production-ota-prepared/private`. Log bằng chứng ở `production-ota-prepared/evidence/backup-restore-check.json`. Cần chụp backup cuối sau khi backend cũ dừng trước cutover. |
| Managed A | Seed `baseline / 0.7.30` đã tạo trong `production-ota-prepared/managed-candidate`, đối chiếu file với BUILD_MANIFEST. Test lifespan trên bản DB đã restore chạy ở mode simulation, trạm OFFLINE, Gallery/F2/V6A sẵn sàng. Model RESCNN trong seed khớp bytes model đang cấu hình về artifact, metadata và weights. Seed giữ đường DB/raw/log/backup/extension thực, HTTPS cookie/origin, timing và LED của hiện trạng. Chưa chạy seed trên DB/thiết bị production. |
| Updater / reverse proxy | Updater đã cài venv riêng bằng wheel offline và hash, qua pip check. Hai user unit được verify với executable ứng viên. Ứng viên Caddy qua validate và kiểm route, có proxy Admin loopback 8011, chặn public access đến health nội bộ, giữ route HTTPS cũ và fallback backend 8001. Chưa thay service/route production. |
| Ký B | Bộ `robonose-pwm-b-0.7.34-WINDOWS-SIGNING-KIT.zip` được tạo tại thư mục artifact. Backend payload đối chiếu với tag `ota/pwm-b-0.7.34`; frontend build và lock giữ bytes đã test. Công cụ đã chạy thử đầy đủ với khóa Ed25519 dùng một lần rồi xóa khóa thử. Bộ kit chỉ chứa mã ký, payload, các manifest compatibility và changelog. Chưa có public fingerprint production đã xác nhận hoặc ZIP có chữ ký production. |
| Firmware | Full sketch và source cũ đã kiểm hash. Không thấy artifact khôi phục xác minh từ lần nạp thật hoặc Arduino CLI/core tương ứng trên Pi. Release firmware đang có mặc định 80–80%, bước 1%. Chưa có dải phần cứng được duyệt, BIN board thật, nạp hay PWM thật. |
| Nghiệm thu cuối | OTA A → B → A đã có bằng chứng staging. Production chờ xác nhận cửa sổ bảo trì và SSH dự phòng, public key/ZIP REHEARSAL, và thông tin phần cứng nếu muốn nghiệm thu PWM thật. |

### Phát hành và cutover

Bản B REHEARSAL và DEMO cùng payload version `0.7.34`. Release ID riêng để nghiệm thu bằng bản REHEARSAL rồi giữ ID của DEMO trước lần upload chính thức. Updater từ chối ID đã tồn tại. Các hash payload cần đối chiếu với BUILD_MANIFEST trước activation.

Khi đủ đầu vào, đối chiếu lại config và an toàn ngay trước khi dừng backend, xác nhận không có AI/lượt thu/writer/serial hoạt động. Sau khi dừng backend cũ, tạo backup cuối. Dùng quy trình chuyển lần đầu trong `deploy/pi/updater/README.md` với seed đã kiểm, kho Torch CPU đã xác minh, public key đúng fingerprint và hai unit chạy bằng user pi. Kích hoạt backend A trước, kiểm health loopback và điều kiện OFFLINE, sau đó kích hoạt updater và route Caddy. Kiểm trang quản lý đòi đăng nhập Admin và health nội bộ bị chặn qua HTTPS. Giữ config/Caddyfile gốc cùng đường chạy backend cũ để phục hồi nếu cutover lỗi.

Nếu upload bị chặn, xem key ID, hash ZIP, release ID và trạng thái trạm trước khi thử lại. Nếu MCU thiếu capability hoặc bounds chưa khớp, UI B khóa thanh PWM và luồng 80% vẫn khả dụng. ACK lỗi hoặc timeout cần kiểm log/telemetry, không coi giá trị đã chọn là giá trị đã áp.
