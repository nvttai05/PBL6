# Chạy RoboNose Product trên Windows

**Bản16/12/2026:** hướng dẫn danh sách mẫu hiển thị trực tiếp, chọn mọi mẫu hoàn chỉnh và thêm/xóa/đổi mùi hồ sơ ở [PRODUCT_LISTS_PROFILES_RUN.md](PRODUCT_LISTS_PROFILES_RUN.md).

**Bản User hiện hành 13/12/2026:** xem [PRODUCT_SIMPLE_USER_RUN.md](PRODUCT_SIMPLE_USER_RUN.md) cho luồng đăng ký tự liên kết, nhận diện không có1:1 và Gallery Z+BME mặc định. Các mô tả ResCNN64/VERIFICATION cũ bên dưới không thay hướng dẫn mới này.

Product nằm riêng trong `product/`, dùng `.venv-product`, FastAPI + React + SQLite. Hệ dev, firmware, dữ liệu/model cũ được giữ nguyên. Đã có thu tự động qua core adapter, hồ sơ, thư viện, User/Admin và AI adapter. **Cập nhật 04/12: đã nối model ResCNN64/cà phê cũ, kiểm phần mềm bằng model thật và emulation; chưa nghiệm thu accuracy mùi thật hoặc hardware.** Example nền tảng vẫn unconfigured; local hiện tại dùng AI thật/simulation. Xem [chạy AI thật và test hardware](PRODUCT_REAL_AI_RUN.md).

Frontend hiện dùng vùng làm việc sáng, sidebar navy, font Inter local và bố cục tách theo từng tác vụ. Xem [bản cập nhật giao diện sáng và giảm mật độ](PRODUCT_UI_LIGHT_SPACIOUS_REPORT.md); [bản redesign dark trước đó](PRODUCT_UI_REDESIGN_REPORT.md) là mốc lịch sử. Quy trình đo và các lệnh bên dưới giữ nguyên.

Cập nhật User monitoring 04/12: tổng quan có Bật/Tắt hệ thống thu mùi và đồ thị chung 5 đường (4 điện áp V, BME gas trục kΩ riêng). User chỉ mở/đóng phiên, không có quyền cấu hình/vệ sinh/giả lập lỗi; không được tắt khi tài khoản khác đang đo. Đăng ký và màn hình đang thu ENROLLMENT có 8 biểu đồ riêng, min–max và đánh giá chất lượng. Sau cập nhật phải kết thúc phiên cũ an toàn rồi restart backend để nạp API mới; không chỉ refresh trang. Xem [báo cáo](PRODUCT_USER_MONITORING_REPORT.md).

## Chạy trên máy hiện tại

Mở PowerShell tại `D:\HocTap\PBL6\PBL6-feature-web_system`:

```powershell
.\scripts\product.ps1 -Action start -Simulation
```

Script migrate bảo toàn dữ liệu, build React rồi chạy **http://127.0.0.1:8001**. Giữ terminal mở; Ctrl+C đóng phiên thiết bị và server. Đăng ký USER tại `/register`. Tạo ADMIN một lần bằng terminal khác hoặc trước khi start:

```powershell
.\scripts\product.ps1 -Action create-admin -Username admin
```

Nhập mật khẩu 10–128 ký tự và xác nhận ở terminal. Không có tài khoản/mật khẩu admin mặc định; username có sẵn bị từ chối, không bị đổi quyền hay mật khẩu.

User: Danh tính mùi → tạo hồ sơ và đồng ý → chọn Đăng ký mẫu tham chiếu + person → Bắt đầu thu mẫu. Có thể đăng ký nhiều mẫu cho cùng person. Chọn mục đích xác minh/nhận diện để thu query độc lập; cà phê có trang riêng. Tên để trống tự sinh `sampleN_YYYY-MM-DD`. Backend tự điều phối và lưu; không có màn hình bắt nhập tên hoặc nút Save cuối lượt. Hủy giữ raw, không tạo reference hoạt động và không đồng nghĩa tắt bơm.

Thư viện: chọn mẫu mới hoặc cũ, chọn tác vụ AI và danh tính đối sánh nếu xác minh 1:1. Chạy phân tích nhiều lần không cần thu lại hay chiếm trạm. Mặc định trả **Chưa cấu hình model / MODEL_NOT_CONFIGURED**. MOCK có nhãn rõ và chỉ thử luồng phần mềm.

Admin: tài khoản, hồ sơ, mẫu, thiết bị, timing, phiên/warm-up/vệ sinh, AI status, nhật ký, backup/export. Khóa user thu hồi phiên đăng nhập; raw/lượt đo không bị xóa. Đổi tên mẫu chỉ đổi display name trong DB.

## Cài đặt/cập nhật

Yêu cầu Python 3.11 x64 + launcher `py`, Windows x64; Edge để chạy E2E. Script dùng Node portable 26.14.0 trong runtime, không thay PATH toàn máy hoặc `.venv` dev.

```powershell
.\scripts\product.ps1 -Action setup
.\scripts\product.ps1 -Action create-admin -Username admin
.\scripts\product.ps1 -Action start -Simulation
```

Setup cài backend lock, portable Node có SHA256, `npm ci`, migrate và build. Không reset database. Có thể gọi lại setup/migrate/build; `npm ci` tái tạo dependencies frontend theo lock. Backend lock đã thêm pyserial 3.5 cho adapter, không đổi requirements dev.

Không dùng BAT, không activate venv và không đổi ExecutionPolicy. Nếu máy chặn `.ps1`, gọi Python/Node trực tiếp sau khi dependencies đã có:

```powershell
.\.venv-product\Scripts\python.exe -m product.backend.cli migrate
.\.venv-product\Scripts\python.exe -m product.backend.cli create-admin --username admin
.\.venv-product\Scripts\python.exe -m product.backend.cli serve
```

Build/test frontend trực tiếp:

```powershell
$env:PATH = (Resolve-Path 'runtime\product\tools\node-v26.14.0-win-x64').Path + ';' + $env:PATH
Push-Location product\frontend
& '..\..\runtime\product\tools\node-v26.14.0-win-x64\npm.cmd' run build
& '..\..\runtime\product\tools\node-v26.14.0-win-x64\npm.cmd' test
Pop-Location
```

## Cấu hình và chế độ

Mặc định đọc `configs/product.example.json`; `configs/product.local.json` được ưu tiên nếu có. `-Config` hoặc biến `ROBONOSE_PRODUCT_CONFIG` chọn file khác. Các đường tương đối tính từ root workspace. Không ghi đè file local của người dùng.

```powershell
.\scripts\product.ps1 -Action backend -Config configs\product.local.json
# Giao diện dev ở terminal khác:
.\scripts\product.ps1 -Action frontend
```

Production build được backend phục vụ tại 8001; Vite dev tại 5173, proxy API mặc định tới 8001. Nếu đổi port backend, cập nhật allowed_origins và `ROBONOSE_PRODUCT_API_URL` cho Vite. Dùng thống nhất `127.0.0.1` hoặc `localhost` để giữ cookie cùng host. API docs: `/api/docs`.

| Chế độ | Hành vi |
| --- | --- |
| simulation | Dùng Session/Recorder/core simulation, tạo raw thử, tự mở phiên khi User Start lần đầu; không import/open Serial thật |
| emulation | Dùng HardwareEngine + SerialDevice qua byte emulator trong bộ nhớ; admin mở phiên trước, không mở COM |
| hardware | Phải có `hardware_enabled=true`, cổng xác nhận, clock speed 1 và AI không MOCK; admin mở phiên mới bắt đầu preflight/COM/BEGIN |

`-Simulation` luôn ép simulation cho process hiện tại, kể cả config chọn mode khác; script phục hồi biến môi trường khi thoát. Mặc định `simulation_speed=1`, timeline 60 + 30 + 60 + 120 + 60 = **330 s** chưa kể ACK/chốt file. Chỉ test profile mới dùng speed/timing rút ngắn. Thời gian admin thay đổi được snapshot vào từng measurement; firmware vẫn sở hữu deadline pha chính.

Muốn thử MOCK, copy example sang file local mới và đổi `ai_adapter` thành `mock`, giữ `mode=simulation` (hoặc emulation). Restart server để đổi adapter. Đổi `mode=emulation` để test protocol, rồi admin → Thiết bị & tín hiệu → Mở phiên & warm-up. Không chuyển mode để dùng chung reference: inference chỉ lấy reference cùng mode và owner của query.

Hardware chỉ chuẩn bị theo [PRODUCT_HARDWARE_PREPARATION.md](PRODUCT_HARDWARE_PREPARATION.md); chưa chạy lệnh hardware trong lần triển khai. Không chạy dev và product cùng sở hữu COM. Không dùng Uvicorn nhiều worker hoặc reload.

## Dữ liệu, lỗi và phục hồi

- `runtime/product/database/product.sqlite3`: tài khoản/session/audit/settings và bảng nghiệp vụ; migration head `0002_workflows`.
- `data/product/simulation`, `data/product/emulation`, `data/product/hardware`: tách dữ liệu theo mode. Core giữ layout phiên/lượt v2, raw, metadata, summary, UUID. Thư mục `product-links` trong phiên lưu liên kết nghiệp vụ riêng, không sửa schema raw.
- `runtime/product/logs/api.log`: log xoay vòng. Nhật ký thao tác/lỗi cũng ở DB.
- `runtime/product/e2e/<run>/`: DB, dữ liệu, báo cáo và ảnh test cô lập; không seed dữ liệu test vào DB vận hành.

“Đã lưu” chỉ xuất hiện sau finalized export, kiểm hash và DB commit. COMPLETE, QC, DB committed, AI readiness độc lập. Cảnh báo chất lượng không tự kéo dài hoặc khóa lượt; lỗi kỹ thuật đi qua bảo vệ core, OFF/fault và chặn lượt mới.

Refresh/đóng tab không dừng timer backend. Restart backend không tự tiếp tục lượt dở hoặc mở lại thiết bị. Startup đối chiếu các measurement còn pending với export: file hoàn chỉnh hợp lệ thì dựng sample/commit; file thiếu, chưa finalized hoặc sai hash thì FAILED, giữ nguyên raw để kiểm tra. Không tự sửa metadata/raw bị cắt khi mất điện. Đóng phiên lỗi trước khi mở lại; `OFFLINE` nói kết nối đã đóng, không chứng minh bơm đã tắt nếu OFF ACK chưa xác nhận. Chi tiết ACK ở trang admin.

AI chạy queue riêng; chưa có model trả MODEL_NOT_CONFIGURED. AI timeout/kẹt yêu cầu xử lý plugin rồi restart, không tự sinh thêm worker vô hạn. Hướng dẫn tích hợp: [PRODUCT_AI_INTEGRATION.md](PRODUCT_AI_INTEGRATION.md).

## Backup và restore

Trên web admin: kết thúc phiên để trạm OFFLINE → Sao lưu → Tạo bản sao → tải ZIP. Bao gồm snapshot SQLite và toàn bộ data_root product, manifest/hash; không bao gồm model/dataset dev cũ. Restore trên web tạo thư mục mới trong runtime, không thay DB đang chạy, thu hồi các cookie session trong bản khôi phục.

CLI khi server đã dừng:

```powershell
.\scripts\product.ps1 -Action backup
.\scripts\product.ps1 -Action restore -Archive runtime\product\backups\TEN_BACKUP.zip -Destination runtime\product\restores\ban_khoi_phuc_moi
```

Thay `TEN_BACKUP.zip` bằng file thực. Destination phải mới/rỗng. CLI in đường config của bản restore. Để dùng bản đó, dừng server hiện tại rồi:

```powershell
.\scripts\product.ps1 -Action start -Config runtime\product\restores\ban_khoi_phuc_moi\product.local.json
```

Config restore mặc định simulation/AI chưa cấu hình; cần đăng nhập lại. Không xóa DB live để “restore”, không copy riêng DB mà bỏ raw tương ứng. Archive corrupt/path traversal bị từ chối. Giới hạn restore 5 GB; bản lớn cần quy trình mở rộng có kiểm chứng.

## Kiểm thử

```powershell
.\scripts\product.ps1 -Action test
.\scripts\product.ps1 -Action build
.\scripts\product.ps1 -Action e2e
.\.venv\Scripts\python.exe -m pytest -q
```

Test product backend chạy explicit bằng `.venv-product` với `--confcutdir=tests/product`; pytest dev không tự thu test product. E2E dùng Edge headless, simulation rút ngắn + MOCK, DB/password ngẫu nhiên; runner sở hữu và dừng server test. Có hai lượt: 21 ca nghiệp vụ và một ca restart thật của process test. Tổng hợp ở `runtime/product/stage07_browser_results.json`; ảnh trong `artifacts`, restart trong `artifacts-restart`. Không thao tác hardware.

## Xử lý lỗi thường gặp

| Hiện tượng | Xử lý |
| --- | --- |
| Thiếu `.venv-product` / Node | Chạy setup; không đổi môi trường dev |
| Migration required | Dừng server, chạy migrate; không xóa DB |
| Trạm đang bận | Chờ lượt hiện tại hoặc chủ lượt Hủy; AI trên mẫu cũ vẫn dùng được |
| Trạm FAULT | Xem log/ACK/writer, kết thúc phiên, sửa nguyên nhân rồi mở lại; không tự reconnect |
| Không có mẫu tham chiếu | Đăng ký mẫu COMPLETE có consent, cùng owner/mode; query không tự trở thành reference |
| MODEL_NOT_CONFIGURED | Đúng mặc định; tích hợp adapter/model hoặc chọn MOCK khi test |
| Cổng web bận | Dừng đúng process cũ hoặc chọn port config khác; không giành COM của dev |
| Too many login / 429 | Chờ khoảng một phút; không reset DB |
| Setup tải không được | Kiểm network/proxy/offline; giữ interpreter và dependency lock |

Phạm vi hiện tại là một laptop/local station. Mặc định bind loopback; public Internet, HTTPS/LAN, Raspberry Pi và hard isolation cho model nặng chưa được nghiệm thu.
