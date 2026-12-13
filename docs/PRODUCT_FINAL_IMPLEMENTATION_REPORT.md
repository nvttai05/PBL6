# RoboNose Product — báo cáo triển khai cuối Stage 2–7

**Cập nhật 04/12/2026:** model ResCNN64/cà phê thật đã được tích hợp qua plugin riêng theo yêu cầu mới, xem [báo cáo tích hợp](PRODUCT_REAL_AI_INTEGRATION_REPORT.md). Nội dung Stage 2–7 dưới đây giữ mốc lịch sử 02/12. Hardware, accuracy protocol mới và ngưỡng danh tính vẫn chưa nghiệm thu.

Ngày **02/12/2026**, Asia/Saigon. Workspace `D:\HocTap\PBL6\PBL6-feature-web_system`, nhánh `feature/user-admin-web`, baseline commit `026c4f9`. **Đã triển khai phần mềm product trên nền Stage 0–1; chưa nghiệm thu phần cứng hoặc AI thật.** Không commit/push.

## Kết quả

User/Admin chạy riêng hệ dev, FastAPI + React/TypeScript/Vite + SQLite/SQLAlchemy/Alembic + HTTP polling. Có đăng nhập/phân quyền, hồ sơ/consent, nhiều reference cho một person, query độc lập, one-Start thu tự động, hủy, tự lưu/tên, thư viện, lịch sử, dùng mẫu cũ, AI adapter/background jobs, vận hành admin, backup/restore/export. Không còn trang ComingSoon cho chức năng chính.

Timeline mặc định **60 + 30 + 60 + 120 + 60 = 330 giây**, chưa kể ACK/chốt file. WAIT_EXPOSURE90 vẫn thu raw liên tục, SAMPLE/ON/B, PWM80. Backend tự FINISH/name/NEXT; không bắt WAIT_NAME/Save, không Pause/Resume. Recorder finalized + kiểm hash + DB transaction thành công mới báo “Đã lưu”. COMPLETE, QC, AI readiness được phân biệt. Lỗi kỹ thuật đi qua OFF/fault core; cảnh báo quality không tự kéo dài/khóa lượt.

| Stage | Trạng thái | Báo cáo |
| --- | --- | --- |
| 0 | Hoàn thành kiểm kê/contract, giữ như mốc lịch sử | [Stage00](PRODUCT_STAGE00_REPORT.md) |
| 1 | Hoàn thành nền tảng account/layout, tiếp tục trên source này | [Stage01](PRODUCT_STAGE01_REPORT.md) |
| 2 | Adapter core, simulation/emulation đã kiểm; hardware chưa kiểm | [Stage02](PRODUCT_STAGE02_REPORT.md) |
| 3 | Điều phối một Start, auto save/hủy/timing đã kiểm | [Stage03](PRODUCT_STAGE03_REPORT.md) |
| 4 | Schema/migration/person/sample/ownership/reconcile đã kiểm | [Stage04](PRODUCT_STAGE04_REPORT.md) |
| 5 | AI interface/worker/MOCK đã kiểm; model thật chưa tích hợp | [Stage05](PRODUCT_STAGE05_REPORT.md) |
| 6 | Giao diện User/Admin, responsive và browser đã kiểm | [Stage06](PRODUCT_STAGE06_REPORT.md) |
| 7 | Integration/regression/scripts/tài liệu và bằng chứng phần mềm | [Stage07](PRODUCT_STAGE07_REPORT.md) |

Prompt Stage 2–7 mới nhất mở phạm vi vượt giới hạn Stage 0–1 trong tài liệu cũ. AGENTS và target đã cập nhật theo yêu cầu mới; không sửa bản kế hoạch V2 gốc để giả vờ nó là biên bản nghiệm thu. Stage00/01 mô tả trạng thái tại thời điểm bàn giao cũ.

## Kiến trúc cuối

```mermaid
flowchart TB
    UI[React User / Admin] -->|HTTP polling + cookie / CSRF| API[FastAPI - một process]
    API --> DB[(SQLite - Alembic)]
    API --> ST[StationService - một workflow owner]
    ST --> AD[HardwareAdapter]
    AD --> CORE[Session / Engine hoặc HardwareEngine]
    CORE --> REC[Recorder - một writer]
    CORE --> IO[SerialDevice hoặc emulator]
    IO -. chỉ vận hành sau này .-> MCU[ESP32-S3]
    REC --> RAW[Raw / metadata / summary theo mode]
    RAW --> SYNC[Finalized + SHA256 + DB commit]
    SYNC --> DB
    API --> AI[AI worker - queue16]
    DB --> AI
    RAW --> AI
    AI --> PLUG[Unconfigured / MOCK / plugin model tương lai]
    AI --> DB
```

Không thêm microservices/Redis/WS/MQTT/cloud. Không HTTP vòng qua API dev, không sao chép hoặc sửa core. MCU giữ owner timer pha chính; product tự gửi lệnh hợp lệ tiếp theo sau state/ACK. Startup chỉ tạo service OFFLINE, không mở COM; admin mở phiên hardware mới chạy preflight/BEGIN và PWM80. Simulation có thể tự mở khi User Start. Dev giữ nguyên quy trình thủ công và entry point cũ.

OS lease theo DB và writer lease theo root/mode loại trừ nhiều owner phần mềm; Windows COM có exclusive open khi thử thật. Không tuyên bố đã kiểm contention Serial vật lý. Gallery/dữ liệu tách SIMULATED/EMULATED/HARDWARE; admin có quyền quản lý rộng nhưng inference vẫn dùng gallery cùng owner của query. Registration mới chỉ chọn person của account đang đo.

## Các file quan trọng

| Nhóm | File/thư mục |
| --- | --- |
| Adapter / điều phối | `product/backend/adapters/hardware.py`, `services/measurement.py` |
| Nghiệp vụ / database | `models.py`, `api/workflows.py`, `migrations/versions/0002_workflows.py` |
| AI / backup | `services/ai.py`, `services/backup.py` |
| Lifecycle / config / CLI | `main.py`, `config.py`, `cli.py`, `configs/product.example.json` |
| UI | `product/frontend/src/workflows.tsx`, `App.tsx`, `types.ts`, `components.tsx`, `styles.css` |
| Scripts | `scripts/product.ps1`, `product_e2e.py`; giữ `product_tools.py` của Stage1 |
| Tests | `tests/product/test_workflows.py`, `test_recovery_ai_backup.py`, test nền tảng cập nhật, frontend component/E2E |
| Bàn giao | `PRODUCT_RUN.md`, `PRODUCT_AI_INTEGRATION.md`, `PRODUCT_HARDWARE_PREPARATION.md`, Stage02–07 và báo cáo này |
| Căn cứ | `AGENTS.md`, `configs/project_target.json`; chỉ cập nhật phạm vi/product status |

Giữ working tree Stage0–1 có sẵn, không reset/checkout ghi đè. Các test data/build/env/ảnh/log/ZIP nằm trong Git ignore. Không có diff trên firmware, `robonose_s3`, models hoặc raw cũ.

## Database và lưu trữ

Migration head `0002_workflows`, nâng từ `0001_foundation` bằng create bảng mới, giữ tài khoản có sẵn. Không reset database. Bảng cuối:

| Bảng | Nội dung / ràng buộc chính |
| --- | --- |
| users | Account USER/ADMIN, hash Argon2, ACTIVE/DISABLED |
| auth_sessions | Token SHA256, user FK, expiry; cookie HttpOnly/SameSite |
| system_logs | Audit actor/action/message/time |
| settings | Timing, counter tên mẫu theo ngày |
| persons | Owner, code unique, tên, consent, ACTIVE/REVOKED |
| device_sessions | Core UUID, mode, relative session path, status/device/off info |
| measurements | Owner/person/session/trial UUID, purpose/status, tên, config snapshot, cancel/error; unique owner+idempotency key và active station slot |
| odor_samples | Một sample/measurement, owner/reference person/status, tên, mode, relative path/hash, process/finalized/QC/AI readiness |
| inference_results | Một record/lần chạy; sample/task/target/requester, trạng thái, synthetic, payload/version/hash/reference snapshot; unique requester+key |
| alembic_version | Revision schema |

Core layout v2 và raw schema không đổi. `data/product/<mode>/...` giữ phiên/lượt kỹ thuật; product-links manifest riêng gắn business ID. Đổi display name không rename folder hoặc sửa raw. Không nhập dữ liệu train cũ vào reference.

Startup đối chiếu measurement dở với file: finalized/COMPLETE/hash hợp lệ thì phục hồi sample/commit; partial/thiếu/sai hash thì FAILED, nhả slot, không resume hay ghi sửa raw. Hard crash trước finalize không được nhận là mẫu hoàn chỉnh. Tạo sample và kết thúc measurement nằm cùng transaction. Cửa sổ START đã ACK nhưng chưa ghi được trial UUID vẫn có thể chỉ còn raw phiên; không tự đoán danh tính hoặc sửa export để lấp khoảng này.

Backup dùng SQLite online backup + raw product + manifest SHA256. Chỉ tạo khi station OFFLINE; CLI cần server đã dừng. Restore kiểm path/hash/integrity/FK, tạo vùng mới, clear auth sessions, không ghi đè DB đang chạy. Giới hạn archive5GB. Không bao gồm artifact model hay dataset dev cũ.

## API

OpenAPI thực có **29 path / 37 operation** dưới `/api/v1`, tài liệu tại `/api/docs`; inventory ở `runtime/product/api_inventory.json`.

| API | Chức năng |
| --- | --- |
| health; auth/register/login/me/logout/change-password | Nền tảng, session/CSRF, profile/password |
| dashboard; device/status; models/status | Số liệu thật DB, telemetry/mode và AI readiness từng task |
| GET/POST persons; PATCH persons/{id} | Hồ sơ, consent/revoke reference liên quan |
| GET/POST measurements; GET/PATCH measurements/{id}; POST cancel | Lịch sử, one-Start/idempotency, draft name, hủy |
| GET samples; GET/PATCH samples/{id}; POST revoke-reference | Tìm/lọc/phân trang, detail/rename/revoke |
| GET/POST samples/{id}/inferences; GET inferences/{id} | Job AI nền, kết quả/lịch sử riêng |
| admin/dashboard/users/logs; PATCH user status | Quản lý, disable thu hồi session |
| POST admin/device/actions; GET/PATCH admin/settings | Open/close/clean/fault thử, timing khi rảnh |
| GET/POST admin/backups; GET backup/{id}; POST restore | Backup/download/restore vùng mới |
| GET admin/samples/{id}/export | Tải raw COMPLETE đã kiểm hash |

USER chỉ dữ liệu mình, admin route bảo vệ backend, thay đổi cần CSRF; không nhận role/admin từ registration. Input strict, origin/JSON/size boundary và throttle auth của Stage1 giữ nguyên. Không lộ password/token trong response/log. Mode/fault injection chỉ cấu hình/administration; không cho inject fault hardware.

## Cấu hình và môi trường

Python product 3.11.9 x64 riêng, lock **34 package** (Stage1 33, thêm pyserial3.5). FastAPI0.165.0/Uvicorn0.55.0, SQLAlchemy2.0.58/Alembic1.20.1; React19.3.1, TS5.9.3/Vite7.3.8, Vitest4.1.12/Playwright1.65.2; portable Node26.14.0/npm11.21.3 đã có từ Stage1. `.venv` và requirements dev không đổi. `pip check`: No broken requirements found.

Mặc định mode simulation, speed1, timeline330s, `ai_adapter=unconfigured`, localhost8001. Có mode emulation và hardware enable/cổng/speed guard. AI plugin chọn `plugin:module:Class`, queue16, timeout30s; không cố định thuật toán/tham số. Timing thay qua admin trong giới hạn core, snapshot mỗi lượt. Không dùng password admin mặc định hoặc seed test vào DB vận hành.

## Kết quả kiểm thử thực tế

Kết quả cuối được ghi sau khi chạy lệnh; không lấy số ca chưa chạy làm PASS.

| Kiểm tra | Kết quả |
| --- | --- |
| Backend product đầy đủ | **43 passed**, 74.95s; JUnit `runtime/product/stage07_backend.xml` |
| Frontend components | **3 passed**: số đo cung cấp, null gap, channel rỗng |
| TypeScript + production build | **PASS**, `tsc --noEmit && vite build`, 44 modules |
| Edge browser E2E | **22 passed** = 21 nghiệp vụ + 1 restart; không skipped/flaky |
| Hồi quy dev `.venv -m pytest -q` | **188 passed, 1 skipped**, bằng baseline; skip thiếu compiler C++ native |
| Core/model/firmware/data cũ | **1.169 hash kiểm tra, 0 thay đổi/mất** |
| `git diff --check` | PASS, không lỗi whitespace; có notice CRLF theo core.autocrlf hiện hữu |
| Start/migrate/backup/restore CLI | Chạy thật trên vùng restore riêng; health/login/OpenAPI200, application shutdown complete |
| Hardware/model thật | **CHƯA KIỂM**, không mở COM/nạp firmware/bật tải/load model thật |

Backend bao phủ adapter/core sim+emulation, 330 giây ảo giữ WAIT90/PWM/route, hủy4pha, idempotency, busy/ownership, ACK timeout, sensor null, sample loss, writer fault, OFF, restart/reconcile, DB migration1→2 giữ account, corrupt export, consent, unconfigured/no reference/hash mismatch, AI timeout không chặn acquisition, backup/restore và ZIP traversal/corrupt hash.

E2E bao phủ các mục yêu cầu: account/login/quyền; person; enroll mẫu1+2; query một nút; auto/custom name; verify mới/cũ nhiều lần; identify MOCK; coffee độc lập; kết quả/history; cancel BASELINE/WAIT; hai user tranh trạm; refresh/đóng tab; fault simulation/OFF/close; admin account/sample; ownership; backup/download/restore; force-kill và restart thật của backend thử. Các pha hủy còn lại và mất mẫu emulator được kiểm backend.

Có warning deprecation `starlette.testclient`/httpx và Node NO_COLOR; không phải lỗi test. Không đổi dependency lớn chỉ để xóa warning. PTY Ctrl+C trả exit1 do ngắt terminal, log Uvicorn đã ghi application shutdown complete; không nhận đó là test hardware/OFF thật.

## Bằng chứng browser và ảnh

Run cuối xem đường `run` trong `runtime/product/stage07_browser_results.json`; JSON đầy đủ `browser-main.json`/`browser-restart.json`. Main ảnh trong `artifacts`, restart riêng `artifacts-restart` để không bị Playwright dọn ảnh lượt trước. Có `user-desktop.png`, `user-mobile.png`, `admin-desktop.png`, `user-sample-ai.png`, `backup.zip`. Ảnh thử synthetic/MOCK, không phải dataset/model thật. Đã mở ảnh để kiểm bố cục laptop/mobile và độ rõ của nhãn.

Run nghiệm thu cuối: `runtime/product/e2e/4924fb6b11` (21 ca 70.76s; restart 1 ca 1.64s, không skipped/unexpected/flaky). Bản sao bốn ảnh đã lưu trong `docs/assets/product_stage07/` để cùng bàn giao source; database/raw test/ZIP/runtime vẫn được ignore.

![User dashboard — dữ liệu simulation](assets/product_stage07/user-desktop.png)

![Admin dashboard — dữ liệu simulation](assets/product_stage07/admin-desktop.png)

[Ảnh User trên điện thoại](assets/product_stage07/user-mobile.png) · [Ảnh thư viện và AI MOCK](assets/product_stage07/user-sample-ai.png)

## Khởi chạy và bàn giao

```powershell
.\scripts\product.ps1 -Action start -Simulation
```

Mở `http://127.0.0.1:8001`, đăng ký USER; tạo ADMIN bằng `-Action create-admin -Username admin` nếu chưa có. Không có mật khẩu mặc định. Ctrl+C dừng server, đóng trạm trước khi chờ AI.

- Cài/cấu hình/lệnh đầy đủ: [PRODUCT_RUN.md](PRODUCT_RUN.md).
- Tích hợp model do nhóm AI cung cấp: [PRODUCT_AI_INTEGRATION.md](PRODUCT_AI_INTEGRATION.md).
- Chuẩn bị thử ESP/COM, đường khí và OFF thực: [PRODUCT_HARDWARE_PREPARATION.md](PRODUCT_HARDWARE_PREPARATION.md).

## Giới hạn còn lại

1. Hardware/board/USB/pin/van/bơm, timeout và watchdog vật lý cần người vận hành kiểm thật; OFFLINE không thay OFF ACK/kiểm vật lý. Chưa flash hoặc mở COM lần này.
2. Chưa có model thật; không accuracy, threshold, feature schema cố định hay cam kết tương thích dữ liệu WAIT90 với model cũ. MOCK không chứng minh nhận diện mùi.
3. Hard crash trước finalized/thiếu UUID link có thể để lại raw phiên cần kiểm thủ công; hệ thống không tự sửa/trộn dataset. Không auto resume/reconnect.
4. Plugin AI tin cậy cùng process; thread quá timeout không bị kill an toàn. Cần kiểm tải model thật, restart sau khi sửa plugin kẹt.
5. Local một trạm; LAN/Internet/HTTPS, Raspberry Pi, multi-station và tải lớn chưa nghiệm thu. SQLite/gallery/trang có giới hạn MVP; backup restore tối đa5GB.
6. Dữ liệu thử/runtime/DB không được commit; model/raw/firmware/core cũ đã giữ nguyên. Các server test được dừng khi kết thúc kiểm thử.
