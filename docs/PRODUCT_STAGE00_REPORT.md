# RoboNose Product — Stage 0: kiểm kê và contract

> Báo cáo mốc lịch sử Stage0. Trạng thái hiện tại đã tiếp tục Stage2–7: [báo cáo tổng hợp](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md).

Ngày: 02/12/2026. Trạng thái: **hoàn thành phần chuẩn bị Stage 0; đã tiếp tục Stage 1 theo prompt được giao**.

## Căn cứ và mốc Git

- Workspace: `D:\HocTap\PBL6\PBL6-feature-web_system`.
- Nhánh bắt đầu: `feature/user-admin-web`; commit có sẵn `026c4f9` (`Taidz`); working tree sạch trước triển khai. Mốc này đủ làm baseline, không tạo commit hoặc đổi nhánh thay người dùng.
- Đã đọc AGENTS, target config, V2 trong Downloads, bản rà soát và source liên quan. Bản V2 đã được chép nguyên byte vào `docs/KE_HOACH_ROBONOSE_WEB_USER_ADMIN_V2.md` để repo tự chứa tài liệu nền.
- Prompt mới chỉ triển khai Stage 0–1, cho phép admin kết thúc phiên an toàn; không mở COM, không thu hardware, không sửa model/raw. Không thực hiện Stage 2–7.
- Skill Sites được áp dụng ở chế độ local-only, stack do người dùng chỉ định; không tạo Site cloud/hosting hay repository mới.

## Kết quả kiểm kê

| Thành phần | Hiện trạng | Quyết định |
| --- | --- | --- |
| `Session` trong `robonose_s3/session.py` | Có `start`, `post`, `snapshot`, `request_stop`; queue không chặn và worker thu riêng | Tái sử dụng ở Stage 2 qua adapter, không qua web dev |
| `HardwareEngine` | Projection phase/ACK MCU, preflight, heartbeat, fault | Giữ phase owner MCU; scheduler Stage 3 gửi các lệnh hợp lệ |
| `SerialDevice` | Một worker COM, bounded shutdown/OFF ACK | Không import hoặc tạo trong Stage 1; thiết kế exclusivity khi tích hợp |
| `Recorder` | Một writer, finalized theo barrier, summary worker, folder v2 | Giữ raw v1, filesystem là hồ sơ đo gốc; DB nghiệp vụ ở product |
| `web_server.py` và web dev | HTTP local, command và inference, chưa có auth sản phẩm | Giữ nguyên; product có server/port riêng |
| AI hiện có | ResCNN64/coffee có contract riêng, references artifact cố định | Không load/sửa/tự chọn cho sản phẩm; adapter Stage 5 |
| Test dev | Baseline thực `188 passed, 1 skipped` | Giữ hồi quy; skip native C++ do thiếu compiler, không phải hardware pass |
| Python | 3.11.9 x64 | Tạo `.venv-product`, không thay `.venv` |
| Node/npm | Không có trên PATH lúc đầu | Cài portable Node 26.14.0 LTS/npm 11.21.3 vào runtime product, kiểm SHA-256 |

Không cần chỉnh core hoặc firmware cho Stage 0–1. Các interface thiếu cho thông báo finalized/command receipt sẽ được kiểm bằng simulation/emulation trong Stage 2, không thêm trước khi cần.

## Kiến trúc đã chọn

```text
Browser React (User/Admin)
    → FastAPI một worker
       → auth/profile/admin services → SQLAlchemy → SQLite
       → presentation preview (tín hiệu giả lập, không có Session/Serial)

Stage 2–3 dự kiến:
    measurement service → adapter → Session/HardwareEngine → SerialDevice → MCU
                         → Recorder → export finalized → DB/reconcile

Stage 5 dự kiến:
    sample đã lưu → AI adapter (worker nền) → inference_results
```

Monolith một laptop, REST + polling 1 giây, không WS/cloud/Redis/PostgreSQL/MQTT. Entry point sản phẩm `python -m product.backend.cli serve`; port 8001, frontend dev 5173. Web dev giữ entry point cũ và cấu hình cũ.

Stage 1 chạy **simulation presentation**: số liệu sensor chỉ minh họa, không tạo raw hoặc trial. `mode=hardware` bị từ chối ở config; không giả vờ Stage 2 đã hoàn thành. Số tài khoản lấy từ DB, sample/measurement count bằng 0 vì các module đó chưa triển khai.

## Hợp đồng nghiệp vụ đã thống nhất

- Một account có role USER hoặc ADMIN. Person là hồ sơ mùi riêng sẽ triển khai Stage 4.
- Đăng ký account không tạo person hoặc mở thiết bị. USER không tự chọn role; admin bootstrap bằng CLI cục bộ, không có mật khẩu mặc định.
- Thu tương lai: BASELINE 60 → WAIT_EXPOSURE 90 (30+60, ghi raw, SAMPLE/PWM80) → EXPOSURE 120 → RECOVERY 60 → FINISH/name/NEXT nội bộ → finalized → DB commit.
- Timer tự động chạy backend theo MCU effective timestamps; browser không sở hữu deadline. `WAIT_NAME` không trở thành bước nhập liệu bắt buộc.
- Registration nhập person trước Start; query có tên tùy chọn; trống tự sinh `sampleN_YYYY-MM-DD`. Display name và technical path tách nhau, UUID bất biến.
- Hủy là abort lượt, giữ dữ liệu, không tự reference/AI. Bơm giữ vòng đời phiên; lỗi hoặc admin kết thúc phiên/thoát app vẫn phải OFF. Không có Pause/Resume trong luồng user.
- Mẫu hoàn chỉnh, finalized, DB committed, QC và readiness AI là các trạng thái khác nhau.
- Verify 1:1 cần đích được phép; identify 1:N tìm tập được phép; coffee độc lập. Chạy lại trên mẫu cũ không mở Serial. Chưa có AI → MODEL_NOT_CONFIGURED.
- Gắn collection protocol mới cho quy trình WAIT90; không mặc định tương thích model/manual dataset cũ.

## API đã có ở Stage 1

Prefix `/api/v1`; OpenAPI tại `/api/docs`.

| Route | Auth/quyền | Ý nghĩa |
| --- | --- | --- |
| `GET /health` | Public | Stage/mode/readiness nền tảng |
| `POST /auth/register` | Public + throttle/origin/JSON | Tạo USER, từ chối trường role/status/id |
| `POST /auth/login` | Public + throttle/origin/JSON | Cookie HttpOnly/SameSite + token CSRF |
| `GET /auth/me` | Login | Chỉ tài khoản hiện tại + CSRF |
| `PATCH /auth/me` | Login + CSRF | Đổi tên hiển thị của chính mình |
| `POST /auth/logout` | Login + CSRF | Revoke cookie session ở DB |
| `POST /auth/change-password` | Login + CSRF + mật khẩu cũ | Đổi mật khẩu, revoke mọi session |
| `GET /dashboard` | Login | Không gian cá nhân; không giả mẫu đã thu |
| `GET /device/status` | Login | Tám đại lượng synthetic trong cửa sổ 60 giây |
| `GET /models/status` | Login | Ba task MODEL_NOT_CONFIGURED |
| `GET /admin/dashboard` | ADMIN | Số account/session thật, trạng thái minh họa |
| `GET /admin/users?offset=0` | ADMIN | Tối đa 50 user mỗi trang, không trả password/token |
| `PATCH /admin/users/{id}/status` | ADMIN + CSRF | Khóa/mở USER; khóa revoke session; bảo vệ ADMIN |
| `GET /admin/logs` | ADMIN | 30 audit event gần nhất |

Routes measurement/person/sample/inference chưa có, trả 404 khi chưa triển khai, không trả thành công giả. Cần thêm ở Stage 2–5 theo bản rà soát; raw paths không được nhận tùy ý từ browser.

## Database và migration

Migration `0001_foundation` tạo bốn bảng nghiệp vụ và bảng version Alembic:

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : owns
    USERS o|--o{ SYSTEM_LOGS : acts
    USERS {
        string id PK
        string username UK
        string password_hash
        string role
        string status
    }
    AUTH_SESSIONS {
        string token_hash PK
        string user_id FK
        int expires_at
    }
    SYSTEM_LOGS {
        string id PK
        string actor_id FK
        string action
        string message
    }
    SETTINGS {
        string key PK
        string value
    }
```

Các bảng persons/device_sessions/measurements/odor_samples/sample_features/inference_results chưa tạo khi chưa có nghiệp vụ. Schema dự kiến và quan hệ nằm trong V2/bản rà soát; bổ sung bằng migration riêng ở stage tương ứng. Không tạo nhiều bảng rỗng hoặc seed dữ liệu giả như dữ liệu đo thật.

SQLite bật foreign keys và busy_timeout 5000 ms, transaction ngắn; chưa bật WAL vì tải Stage 1 chưa cần. Migration chỉ thực hiện khi gọi CLI hoặc script setup/start; startup API kiểm version rồi từ chối DB chưa migrate. Chạy migration lặp không reset record.

Auth session DB chỉ giữ SHA-256 token ngẫu nhiên; password hash Argon2 qua pwdlib. CSRF gắn với session, so sánh constant-time; khóa user/đổi mật khẩu thu hồi session. Cookie Secure được cấu hình cho HTTPS, mặc định localhost HTTP nên tắt Secure. Chưa triển khai LAN/HTTPS/email reset trong Stage 1.

## Hợp đồng adapter dự kiến, chưa code

Hardware adapter cần `open_session`, `snapshot`, `post_command`, `request_stop`, thông báo command applied/rejected và export finalized. Interface sẽ bọc core hiện có, không khởi COM trong mỗi API route. Chỉ một active measurement, khóa process/device, retry idempotent và xác nhận MCU; không dùng polling browser làm heartbeat.

AI adapter cần `get_model_status`, `prepare_reference`, `verify`, `identify`, `detect_coffee`; kích thước đặc trưng, metric/ngưỡng do nhóm AI cung cấp. Không truy cập model artifact bằng đường dẫn do frontend chỉ định.

Filesystem–DB: raw chốt trước, kiểm hash/finalized, commit sample sau; manifest/ánh xạ request–trial nhỏ và reconcile khi restart sẽ làm ở Stage 3. Không auto-resume lượt hardware dở. Chưa tạo lớp outbox/lease đa trạm.

## Chênh lệch và rủi ro

- AGENTS/target trước đây chỉ mô tả thu thủ công. Đã thêm product scope, đổi current stage, giữ nguyên hợp đồng hardware và cấu hình dev; không tự đổi firmware để thực hiện tự động.
- Prompt triển khai mới nhất cho admin kết thúc phiên an toàn; dùng làm căn cứ ưu tiên so với câu bỏ mọi nút dừng trong tài liệu rà soát cũ. Stage 1 chưa triển khai điều khiển này.
- Network trong sandbox ban đầu không tải được PyPI/Node do môi trường proxy/offline; cài lại qua thao tác có quyền network đã thành công. Không thay Python global hay ExecutionPolicy.
- USB short-write/ADS preflight là các rủi ro hardware còn phải kiểm riêng sau gate simulation/emulation. Stage 1 không chứng minh phần cứng đã ổn.
- Chưa có kết luận độ chính xác AI; model hiện có không bị load hay sửa trong nền tảng này.

Điều kiện chuyển Stage 1 đã đạt: scope và kiến trúc rõ, baseline dev có kết quả thật, môi trường product cài được, không có blocker buộc sửa core/phần cứng.
