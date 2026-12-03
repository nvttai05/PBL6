# RoboNose Product — báo cáo Stage 1

> Báo cáo mốc lịch sử Stage1. Các giới hạn “chưa Stage2–7” bên dưới đúng ở mốc này; xem [báo cáo tổng hợp hiện tại](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md).

Ngày: **02/12/2026**, Asia/Saigon. Trạng thái: **đã hoàn thành nền tảng Stage 0–1 và kiểm thử phần mềm trong phạm vi này**. Chưa triển khai Stage 2–7, không kiểm phần cứng hoặc AI thật.

## Kết quả bàn giao

- Product source riêng trong `product/`, entry point `product.backend.cli`, không thay web dev.
- `.venv-product` riêng đã cài, backend FastAPI chạy được.
- Frontend React/TypeScript/Vite có hai layout USER/ADMIN; build static được phục vụ trực tiếp bởi backend tại 8001; Vite dev tại 5173 đã kiểm hoạt động.
- SQLite trong `runtime/product/database/product.sqlite3` được tạo bằng Alembic migration `0001_foundation`. Chạy migrate lại bảo toàn record, đã kiểm bằng test có dữ liệu.
- Đăng ký USER, login/logout, cookie session có hạn, CSRF, đổi tên cá nhân và đổi mật khẩu hoạt động.
- Admin bootstrap CLI không có password mặc định. API/UI quản trị xem tài khoản, khóa/mở USER và xem audit. USER bị chặn ở backend và điều hướng khỏi trang admin.
- Tín hiệu dashboard synthetic có nhãn rõ, tám đại lượng; không mở COM, không tạo raw/measurement, không đưa dữ liệu giả vào dataset thật.
- Trang danh tính/cà phê/lịch sử thể hiện điểm tích hợp tương lai và khóa thao tác chưa triển khai. AI status là MODEL_NOT_CONFIGURED.
- Scripts cài/migrate/admin/build/start/backend/frontend/test/e2e đã tạo; setup/test/e2e/start/frontend đã được chạy thực tế.

DB vận hành ban đầu có **0 account**, không seed tài khoản test/admin mặc định. Người dùng tự đăng ký USER trên web; tạo ADMIN bằng lệnh tương tác trong hướng dẫn chạy. E2E dùng DB và mật khẩu ngẫu nhiên riêng trong runtime, không lưu password vào log hoặc CLI arguments.

## Các file đã thay đổi

| Nhóm | File/thư mục | Lý do |
| --- | --- | --- |
| Tài liệu quy định | `AGENTS.md` | Bổ sung product scope theo prompt, phân biệt quy trình dev và kế hoạch tự động; sửa nhãn mốc dev cũ thành tham chiếu |
| Target spec | `configs/project_target.json` | Đánh dấu Stage 1 product và liên kết spec/config; giữ pin map, điện áp, USB/phase contract của hệ dev |
| Test discovery | `pytest.ini` | Không tự thu `tests/product` khi dùng `.venv` dev; môi trường product chạy test explicit |
| Cấu hình mới | `configs/product.example.json` | DB/log/dist/port/mode/session/origin riêng |
| Backend mới | `product/backend/config.py`, `database.py`, `models.py`, `schemas.py`, `security.py`, `main.py`, `cli.py` | Nền tảng ứng dụng, xác thực, quyền và server |
| Migration mới | `product/backend/migrations/` | Tạo bảng/version bằng Alembic, không create_all/reset DB mỗi lần chạy |
| Service preview | `product/backend/services/preview.py` | Synthetic telemetry riêng; không import Serial/core thu |
| Backend dependencies | `product/backend/requirements.in`, `requirements-lock.txt` | Dependency đầu vào và lock riêng |
| Frontend mới | `product/frontend/` | React components/pages/layout/auth, CSS responsive, Vite/TypeScript và npm lock |
| Scripts mới | `scripts/product.ps1`, `product_tools.py`, `product_e2e.py` | Setup/start một lệnh, portable Node checksum, browser tests cách ly DB |
| Test mới | `tests/product/`, frontend component test và E2E | Authentication, ownership, migration, safety boundary và trình duyệt |
| Tài liệu mới | V2 được copy vào docs, `PRODUCT_STAGE00_REPORT.md`, `PRODUCT_STAGE01_REPORT.md`, `PRODUCT_RUN.md` | Source of truth trong repo, báo cáo và lệnh bàn giao |

Không có diff trên `robonose_s3/`, `firmware/`, `models/`, source S3 reference, requirements dev hoặc `configs/run.json`. Không stage/commit/push thay người dùng. Các database/env/log/build/ảnh test đều ở vùng Git ignore.

## Môi trường và dependencies thực tế

| Thành phần | Version đã dùng |
| --- | --- |
| Python product | 3.11.9 x64 |
| Node portable | 26.14.0 LTS |
| npm | 11.21.3 |
| FastAPI / Uvicorn | 0.165.0 / 0.55.0 |
| SQLAlchemy / Alembic | 2.0.58 / 1.20.1 |
| Pydantic / pwdlib | 2.14.4 / 0.4.2 (Argon2) |
| pytest / httpx | 9.2.0 / 0.29.0 |
| React / React DOM | 19.3.1 / 19.3.1 |
| React Router DOM | 7.18.7 |
| TypeScript / Vite | 5.9.3 / 7.3.8 |
| Vitest / Playwright | 4.1.12 / 1.65.2 |

Backend lock chứa 33 package; npm ci cài 168 package và audit báo 0 vulnerabilities tại thời điểm chạy. Lock đầy đủ là nguồn tái lập, không lấy bảng version này thay dependency lock. Node ZIP tải từ nodejs.org và kiểm SHA-256 trước giải nén; PATH chỉ thay trong process script và phục hồi khi thoát.

Nguồn công nghệ đã đối chiếu: [Node distribution index](https://nodejs.org/dist/index.json), [FastAPI password hashing](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/), [Vite guide](https://vite.dev/guide/). Thiết kế auth ở đây dùng server-side cookie session, không dùng JWT chỉ vì ví dụ FastAPI có JWT.

## Kiểm thử đã chạy

| Lệnh/kiểm tra | Kết quả thực tế |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q` trước sửa | **188 passed, 1 skipped**, 36.93 s |
| `.venv\Scripts\python.exe -m pytest -q --ignore=tests/product` sau triển khai | **188 passed, 1 skipped**, 31.65 s |
| `.venv\Scripts\python.exe -m pytest --collect-only -q` sau cấu hình discovery | **189 test dev**, không kéo product dependencies vào môi trường cũ |
| `.venv-product\Scripts\python.exe -m pytest tests/product --confcutdir=tests/product -q` | **16 passed** |
| `product.ps1 -Action test` | **16 backend + 3 component tests passed** |
| `npm run build` | TypeScript check và Vite production build thành công, 43 module |
| `product.ps1 -Action setup` | Cài đúng locks, pip check, migration và build thành công; không reset DB |
| `product.ps1 -Action e2e` | **2 Playwright/Edge tests passed**, 3.3 s ở lần bàn giao |
| `product.ps1 -Action start -Simulation` | Migration/build/server chạy được tại `http://127.0.0.1:8001` |
| `product.ps1 -Action frontend` | Vite tại `http://127.0.0.1:5173`, ready 220 ms |
| HTTP loopback | 200 cho 8001 health/login, 5173 HTML và proxy health |
| Model artifact | 4 file vẫn khớp SHA-256 trong artifact manifest |
| Git diff vùng bảo vệ | Core/dev/firmware/model/reference không thay đổi |
| `git diff --check` | Không có lỗi whitespace trên các thay đổi tracked |

Backend tests bao gồm: username chuẩn hóa/trùng, chống tự cấp role, không lộ password trong validation, cookie/session rotation/logout/expiry, ownership cập nhật profile, USER gọi admin API, khóa user revoke session, password change revoke, origin/CSRF/JSON/body size, rate limit, migration lặp/persistence, không import serial, hardware mode bị từ chối và endpoint chưa triển khai trả 404.

Browser test thực: đăng ký USER mới, login, xem waveform minh họa, reload giữ session, chặn truy cập `/admin`, nút đo disabled, sửa profile, viewport mobile 390 px không tràn chiều ngang toàn trang, logout; ADMIN login, tám chart, account list, audit và chuyển không gian admin/user. Screenshot desktop/mobile đã được xem để kiểm bố cục.

Bằng chứng runtime (Git ignore):

- `runtime/product_stage00_baseline.xml`.
- `runtime/product/stage01_dev_regression.xml`.
- `runtime/product/stage01_backend_tests.xml`.
- `runtime/product/stage01_browser_results.json`.
- `runtime/product/e2e/070b53973b/artifacts/`: `register-desktop.png`, `user-desktop.png`, `user-mobile.png`, `admin-desktop.png`.

Các server dùng để smoke test đã được dừng sau kiểm tra; `start` và `frontend` khởi chạy lại khi người dùng cần. Uvicorn báo application shutdown complete khi Ctrl+C. Không có server tự chạy nền sau khi bàn giao.

## Cách chạy trên máy hiện tại

```powershell
# Tạo admin một lần, password nhập tương tác; hoặc đăng ký USER trên web:
.\scripts\product.ps1 -Action create-admin -Username admin

# Khởi chạy cả backend + bản frontend đã build:
.\scripts\product.ps1 -Action start -Simulation
```

Mở **http://127.0.0.1:8001**. Không cần chạy lại setup trên máy hiện tại. Xem [PRODUCT_RUN.md](PRODUCT_RUN.md) cho checkout mới, lệnh trực tiếp không cần `.ps1`, Vite dev và kiểm thử.

## Giới hạn và công việc còn lại

- Stage 1 hoàn thành nền tảng; chưa có Hardware Adapter, scheduler WAIT90, person/enrollment, measurement/sample DB, reconcile raw, AI adapter chạy job, backup/export UI. Các mục đó đúng phạm vi Stage 2–7, không phải đã triển khai rồi đang tắt.
- Các lỗi USB short-write/ADS preflight từ hệ thu chưa được sửa hoặc đo lại. Stage 1 không có kiểm hardware, không kết luận đã hết lỗi.
- C++ native test vẫn skip vì máy chưa có compiler; không thay core/toolchain để biến skip thành pass.
- Backend tests có một deprecation warning từ Starlette TestClient về httpx. Test pass; đây là cảnh báo dependency test, không bỏ cảnh báo để báo sạch giả. npm cảnh báo allowScripts của esbuild; native binary package vẫn hoạt động và build thực đạt. Playwright có cảnh báo màu terminal từ môi trường, không ảnh hưởng assertions.
- DB vận hành còn trống account. Admin phải được tạo tương tác; không in/lưu mật khẩu tự sinh để làm tài khoản bàn giao.
- Localhost HTTP là mục tiêu hiện tại; chưa có triển khai LAN/HTTPS hoặc Internet.

Điều kiện chuyển **Stage 2**: review source/config/report Stage 0–1, giữ baseline kiểm thử hiện có, sau đó triển khai adapter một owner với simulation/emulation trước. Việc mở COM hoặc chạy tải thật cần yêu cầu/gate riêng; không tự chuyển tiếp trong lần triển khai này.
