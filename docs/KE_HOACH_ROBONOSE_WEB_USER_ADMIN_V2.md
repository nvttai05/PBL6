# KẾ HOẠCH TRIỂN KHAI HỆ THỐNG ROBONOSE V2

**Ngày cập nhật:** 02/12/2026  
**Trạng thái:** Kế hoạch triển khai — chưa xác nhận đã sửa code hoặc kiểm thử phần cứng.  
**Phạm vi:** Sản phẩm MVP một trạm đo, chạy trên laptop Windows; chuyển sang Raspberry Pi 4 ở giai đoạn sau.  
**Tài liệu nền:** `KE_HOACH_HE_THONG_WEB_USER_ADMIN.md` (V1). V2 thay thế phạm vi và thứ tự triển khai của V1, giữ các hợp đồng phần cứng và dữ liệu hiện có nếu không có yêu cầu thay đổi rõ ràng.

## 1. Mục tiêu và phạm vi sản phẩm

Xây dựng RoboNose thành hệ thống có thể vận hành qua website, bao gồm thu tín hiệu mảng cảm biến, quản lý hồ sơ mùi, lưu trữ dữ liệu, nhận diện/xác minh danh tính và phát hiện dấu hiệu mùi cà phê. Người dùng không cần biết COM, UUID, cấu trúc folder hay lệnh firmware để thực hiện phép đo.

### 1.1. Các quyết định đã chốt

| Nội dung | Phương án V2 |
| --- | --- |
| Máy chạy hệ thống hiện tại | Laptop Windows kết nối ESP32-S3 qua USB Serial |
| Raspberry Pi 4 | Chuyển sang sau khi bản laptop hoạt động ổn định; chưa triển khai trong MVP này |
| Đối tượng sử dụng | USER và ADMIN; một trạm, một lượt đo vật lý tại một thời điểm |
| Quy trình đo | Sau warm-up, nhấn một nút Start; tự thu baseline, chờ chuẩn bị, exposure, recovery và lưu |
| Cảnh báo chất lượng | Cảnh báo để người điều khiển tự quyết định; không tự kéo dài pha hoặc khóa đo vì tín hiệu chưa ổn định |
| Hồ sơ mùi | Một hoặc nhiều mẫu cho mỗi người, bổ sung dần không cần tạo lại hồ sơ |
| Xác minh danh tính | Thu xong và tự lưu mẫu; có nút Xác minh; chọn lại mẫu cũ để xác minh tiếp mà không phải đo lại |
| AI | Người phụ trách AI cung cấp model và thuật toán sau; phạm vi này xây dựng interface, dữ liệu, UI, mock kiểm thử và điểm tích hợp |
| Kiến trúc | Đơn giản, dễ vận hành, không xây hạ tầng đa trạm hoặc thương mại khi chưa cần |

### 1.2. Phân biệt phạm vi bàn giao

- **MVP phần mềm và thiết bị:** web user/admin, thu tự động trên laptop, lưu mẫu, quản lý hồ sơ, lịch sử, quyền truy cập, xử lý lỗi, interface AI và mock riêng.
- **MVP có AI thật:** bổ sung model do người phụ trách AI cung cấp, kiểm thử luồng nhận diện, xác minh và cà phê trên dữ liệu thực. Chỉ gọi là nhận diện/xác minh bằng AI thật khi đã tích hợp và kiểm chứng tương ứng.
- **Giai đoạn chuyển nền tảng:** Raspberry Pi 4, tự khởi động, kiểm tra hiệu năng và độ ổn định trên thiết bị đích. Không phải điều kiện nghiệm thu bản laptop.

Không triển khai cloud, MQTT, OTA, app mobile riêng, nhiều trạm, lịch đặt lượt, huấn luyện model trên web hoặc điều khiển khóa cửa/chấm công dựa vào kết quả mùi trong V2.

## 2. Kiến trúc và công nghệ

### 2.1. Sơ đồ tổng quan

```mermaid
flowchart TB
    U[Web User] --> API[FastAPI - API nghiệp vụ]
    A[Web Admin] --> API
    API --> DB[(SQLite)]
    API --> M[Measurement Controller]
    M --> G[Hardware Gateway - một owner Serial]
    G <--> ESP[ESP32-S3]
    ESP <--> H[Mảng cảm biến / Bơm / Van]
    G --> R[Recorder và kho raw hiện có]
    R --> M
    M --> DB
    API --> AI[AI Adapter - tích hợp sau]
    R --> AI
    DB --> AI
    AI --> DB
```

Toàn bộ backend, database, gateway, dữ liệu và AI adapter chạy trên laptop. Gateway có thể là một module chạy nền hoặc tiến trình riêng tùy core hiện có; không bắt buộc tạo dịch vụ mạng nội bộ riêng nếu một tiến trình đã đáp ứng an toàn và ổn định. Một owner duy nhất mở USB Serial. Không khởi tạo thêm gateway khi API reload hoặc mở nhiều tab.

| Lớp | Công nghệ đề xuất |
| --- | --- |
| Frontend | React + TypeScript + Vite; hai layout User/Admin, một ứng dụng |
| Backend | FastAPI, Python; modular monolith |
| Database | SQLite cục bộ; SQLAlchemy + Alembic |
| Live monitoring | HTTP REST + polling; mặc định khoảng 1 giây, cấu hình được |
| Phần cứng | USB Serial; tái sử dụng session, hardware engine và firmware hiện có |
| Raw | CSV/JSON, export và metadata theo layout hiện tại |
| AI | Python adapter, worker nền đơn giản, mock tách riêng dữ liệu thật |
| Môi trường | Windows, môi trường Python tương thích repo; frontend build static khi bàn giao |

SQLite sử dụng foreign keys, transaction ngắn, busy timeout và WAL nếu kiểm thử phù hợp; không lưu DB trên thư mục mạng. Không ghi từng điểm cảm biến vào SQLite nếu recorder hiện có đã đảm nhiệm việc đó. Không giữ transaction trong toàn bộ thời gian đo. API chạy một worker cho bản đầu; tắt chế độ reload khi dùng phần cứng thật. AI và thao tác lưu nặng không được chặn heartbeat/recorder.

### 2.2. Tái sử dụng code hiện tại

Theo kiểm kê ghi trong V1 (cần đối chiếu lại repository trước khi sửa):

| Thành phần | Hướng xử lý |
| --- | --- |
| `robonose_s3/session.py`, `hardware.py`, `serial_device.py`, `usb_protocol.py` | Giữ logic thu, ACK, phase và preflight; thêm bộ điều phối tự động |
| `recorder.py`, `storage_layout.py` | Giữ một writer, raw gốc, UUID và export; bổ sung liên kết DB |
| `quality.py`, `analysis.py`, `signals.py` | Tái sử dụng thống kê, kiểm tra dữ liệu và cảnh báo |
| `web_server.py`, `web/index.html`, `web/app.js` | Tham khảo dashboard dev; không công khai API điều khiển cũ cho user |
| `rescnn64.py`, `rescnn_worker.py`, `inference.py`, `coffee_detection/` | Giữ nguyên model và logic hiện có; chỉ tạo điểm tích hợp phù hợp, không tự sửa thuật toán |
| `tests/` | Giữ regression hiện có, bổ sung test luồng sản phẩm |

Không viết lại firmware, preprocessing hoặc đổi schema dataset nếu chưa có nhu cầu được chứng minh. Giữ khả năng chạy công cụ thu/test cũ, nhưng không cho hai chương trình cùng chiếm thiết bị.

## 3. Người dùng, quyền hạn và màn hình

### 3.1. USER và ADMIN

| Chức năng | USER | ADMIN |
| --- | --- | --- |
| Đăng nhập, đổi mật khẩu | Có | Có |
| Thu mẫu, đăng ký, xác minh, tìm danh tính, kiểm cà phê | Có, trong phạm vi được phép | Có |
| Xem lịch sử và mẫu đã lưu | Của mình / được cấp quyền | Quản lý toàn hệ thống theo nhiệm vụ |
| Bắt đầu hoặc hủy lượt đo | Lượt của mình | Có thể hỗ trợ/dừng lượt bất kỳ |
| Bổ sung, thu hồi mẫu tham chiếu | Hồ sơ của mình | Hồ sơ được quản lý, có căn cứ đồng ý |
| Warm-up, làm sạch bổ sung | Qua thao tác được cấp quyền và đúng trạng thái | Có |
| Điều khiển kỹ thuật bơm/van, cấu hình đo | Không tự điều khiển thô | Có trong chế độ bảo trì, qua gateway |
| Xem raw/export kỹ thuật/log lỗi | Không mặc định | Có quyền phù hợp |
| Quản lý tài khoản, khóa user, cấu hình hệ thống | Không | Có |

Phân quyền phải được kiểm tại API, không chỉ ẩn nút trên frontend. Tài khoản và hồ sơ danh tính là hai thực thể khác nhau. USER mặc định đăng ký cho bản thân; ADMIN có thể hỗ trợ người khác nếu có sự đồng ý. Tài khoản admin đầu tiên tạo cục bộ, không cho tự chọn role ADMIN khi đăng ký.

### 3.2. Màn hình User

| Trang | Nội dung |
| --- | --- |
| Đăng nhập / đăng ký / tài khoản | Thông tin cá nhân, đổi mật khẩu |
| Tổng quan | Trạng thái thiết bị, thao tác chính, hướng dẫn ngắn, lần đo gần nhất |
| Đăng ký mùi | Chọn hồ sơ, Start, tiến trình và kết quả lưu mẫu tham chiếu |
| Xác minh danh tính | Đo mẫu mới hoặc chọn mẫu đã lưu, chọn danh tính được phép, nút Xác minh |
| Tìm danh tính | Đo mới hoặc dùng mẫu đã lưu; đối sánh 1:N sau khi có AI |
| Kiểm tra cà phê | Đo mới hoặc chọn mẫu cũ phù hợp, kết quả độc lập |
| Hồ sơ và mẫu của tôi | Danh sách mẫu tham chiếu, trạng thái, bổ sung/thu hồi |
| Lịch sử đo | Danh sách lượt đo, chi tiết dữ liệu, chọn lại mẫu để chạy AI |
| Hướng dẫn | Cách chuẩn bị người/mẫu, vị trí lấy mẫu, thời điểm thao tác và xử lý lỗi |

### 3.3. Màn hình Admin

| Trang | Nội dung |
| --- | --- |
| Dashboard | Sẵn sàng/bận/lỗi, lượt đo thành công/thất bại, model có sẵn hay chưa |
| Live Monitoring & Device | Đồ thị cảm biến, warm-up, phase, Serial/ACK, mở/đóng phiên, làm sạch, dừng |
| Tài khoản và hồ sơ | Quản lý user, người, quyền truy cập và sự đồng ý |
| Mẫu mùi và lượt đo | Tìm kiếm/lọc, xem metadata, QC, raw/export, thu hồi mẫu, nhập dữ liệu cũ nếu cần |
| AI & cấu hình | Trạng thái adapter, model identifier/version, thông số thời gian đo; không có chức năng train hay sửa điểm AI |
| Nhật ký và dữ liệu | Lỗi, thao tác quản trị, dung lượng, backup/restore có hướng dẫn |

Không bắt buộc làm mỗi chức năng thành một trang riêng nếu có thể gộp hợp lý. Giao diện tiếng Việt, responsive trên laptop và điện thoại trong LAN được cấu hình. Hiển thị rõ thao tác tiếp theo, countdown, cảnh báo và lỗi thay vì chỉ dùng màu hoặc spinner vô hạn.

## 4. Quy trình thu tự động bằng một nút Start

### 4.1. Khởi động và warm-up

1. Người vận hành mở hệ thống/phiên thiết bị, backend kết nối ESP32-S3 và thực hiện handshake/preflight hiện có.
2. Warm-up theo cấu hình/hợp đồng phần cứng. Hiển thị đồ thị, thời gian và tình trạng cảm biến. Người vận hành xác nhận sẵn sàng khi warm-up hoàn tất theo quy trình.
3. Người dùng chọn mục đích đo, hồ sơ nếu cần và nhấn **Start** đúng một lần. Từ đó không cần nhấn nút chuyển pha hoặc nút lưu. Hệ thống chỉ chấp nhận một lượt đo hoạt động tại trạm.

### 4.2. Timeline một lượt đo

**Mốc mặc định V2:** hiểu 90 giây chuẩn bị được tính sau khi baseline hoàn thành, theo phương án đã trình bày ở lần trao đổi trước; giữ cửa sổ baseline/exposure/recovery cũ. Các mốc sau tính từ lúc baseline thực sự bắt đầu sau ACK, không tính từ lúc browser gửi HTTP.

| Pha | Thời gian | Mốc cộng dồn | Hành động hệ thống/người dùng |
| --- | ---: | ---: | --- |
| BASELINE | 60 s | 00:00–01:00 | Thu tín hiệu không khí nền; chưa đưa mẫu vào đường đo |
| PREPARE / WAIT_EXPOSURE | 30 s | 01:00–01:30 | Web hướng dẫn người ngồi đúng vị trí/chuẩn bị mẫu |
| STABILIZE / WAIT_EXPOSURE | 60 s | 01:30–02:30 | Chờ không khí buồng/khu vực lấy mẫu ổn định theo quy trình thực tế |
| EXPOSURE | 120 s | 02:30–04:30 | Tự gửi lệnh exposure đúng phase; thu tín hiệu mùi |
| RECOVERY | 60 s | 04:30–05:30 | Tự chuyển sang làm sạch theo hợp đồng bơm/van hiện tại |
| FINALIZING | Theo thời gian ghi file | Sau 05:30 | Tự finish/next nếu contract yêu cầu; đóng export, kiểm tra và lưu DB |
| COMPLETED | — | Sau lưu thành công | Hiển thị mẫu đã lưu và các nút tác vụ phù hợp |

Tổng thời gian pha theo cấu hình mặc định: **330 giây (5 phút 30 giây)**, chưa tính warm-up, handshake/ACK chuyển pha, lưu dữ liệu và AI. Không lấy 90 giây chuẩn bị đưa vào cửa sổ exposure của model. Nếu firmware/schema không hỗ trợ các mốc logic này, trước tiên thiết kế adapter và kiểm thử, không đổi cấu trúc raw tùy ý.

```mermaid
flowchart TD
    W[Warm-up và người vận hành sẵn sàng] --> S[Nhấn Start]
    S --> B[Baseline 60s]
    B --> P[Chuẩn bị người/mẫu 30s]
    P --> T[Ổn định 60s]
    T --> E[Exposure 120s]
    E --> R[Recovery 60s]
    R --> F[Tự chốt export và lưu DB]
    F --> C[Mẫu đã lưu - chọn tác vụ AI]
```

### 4.3. Điều phối và trạng thái

- Bộ đếm chạy ở backend/gateway hoặc MCU theo contract hiện có, không dựa vào JavaScript/browser. MCU vẫn là nguồn xác nhận pha thực tế; không chuyển UI sang pha mới chỉ vì timer hết hoặc HTTP 202.
- Tận dụng chuỗi hiện có `MONITOR → BASELINE → WAIT_EXPOSURE → EXPOSURE → WAIT_RECOVERY → RECOVERY → WAIT_FINISH → WAIT_NAME → MONITOR`. Tự động hóa các lệnh tại WAIT; 30 + 60 giây là hai mốc hướng dẫn trong WAIT_EXPOSURE, không nhất thiết thêm phase firmware mới.
- Không tự bật/tắt bơm, đổi van hay reinit sensor ngoài hợp đồng phần cứng. Xác nhận chính xác đường khí trong pha chuẩn bị, thời điểm chuyển recovery và việc người dùng/mẫu cần rời vị trí; hiển thị nhắc trước để người dùng thao tác kịp. Các pha chuyển tự động theo lịch, không cần xác nhận bằng nút.
- `finish`/`next` và nhãn file được điều phối theo API hiện có; tên file thân thiện sinh tự động kèm UUID. Không reset thiết bị sau mỗi lượt nếu core không yêu cầu.
- Trạng thái trạm đơn giản: OFFLINE, WARMING_UP, READY, BUSY, FAULT, MAINTENANCE. Trạng thái lượt đo: CREATED, CAPTURING, FINALIZING, COMPLETED, CANCELLED, FAILED. Trạng thái AI tách riêng khỏi trạng thái đo.
- Refresh, mất kết nối browser hoặc đổi tab không làm khởi động lại/nhân đôi lượt. Khi quay lại, lấy snapshot của lượt hiện tại. Double-click và retry cùng request không tạo hai lượt đo.
- Nếu bị hủy hoặc lỗi kỹ thuật, lưu phần dữ liệu thu được và lý do; không gắn COMPLETE/đủ điều kiện AI cho mẫu dở. Sau lỗi hoặc mất điện, không tự tiếp tục phép đo cũ.

### 4.4. Cảnh báo và quyền điều khiển

| Tình huống | Xử lý V2 |
| --- | --- |
| Nền chưa ổn định, nhiễu hoặc drift | Hiển thị cảnh báo; người vận hành có quyền quyết định tiếp tục |
| Tín hiệu sau recovery còn lệch nền | Cảnh báo tồn dư mùi; cho phép chủ động làm sạch thêm; không tự kéo dài recovery |
| Mẫu có dấu hiệu chất lượng thấp | Lưu raw và QC; cảnh báo, cho đo lại; AI adapter có thể trả UNAVAILABLE nếu đầu vào không phù hợp |
| USB/ACK lỗi, preflight phần cứng không đạt, writer lỗi | Dừng hoặc từ chối bắt đầu theo chính sách an toàn core; không ép chạy |
| Người dùng muốn dừng | Nút Hủy/Dừng luôn khả dụng cho người có quyền; xử lý tải theo gateway/MCU |

Cảnh báo chất lượng không phải interlock an toàn. Không cung cấp nút bỏ qua lỗi điều khiển phần cứng hoặc mất khả năng ghi dữ liệu. Cấu hình thời gian chỉ sửa khi trạm không đo, lưu snapshot cấu hình theo từng lượt; cảnh báo nếu khác cửa sổ model yêu cầu. Kiểm tra ngưỡng ổn định/tồn dư chỉ là tính năng hỗ trợ, không cam kết phát hiện mọi trường hợp.

## 5. Luồng nghiệp vụ mẫu mùi và xác minh

### 5.1. Phân biệt các loại dữ liệu

| Đối tượng | Ý nghĩa |
| --- | --- |
| Hồ sơ người (`person`) | Danh tính đăng ký, độc lập với tài khoản |
| Lượt đo (`measurement`) | Một lần thu vật lý, có UUID, thời gian, trạng thái và raw |
| Mẫu đã lưu (`sample`) | Dữ liệu một lượt đo đã chốt, có thể dùng lại; không mặc định là mẫu tham chiếu |
| Mẫu tham chiếu (`reference`) | Mẫu được đăng ký có chủ ý vào hồ sơ người, dùng đối sánh |
| Lần chạy AI (`inference_result`) | Một lần phân tích trên mẫu đã lưu, có mục đích/đích so sánh/kết quả riêng |

Một mẫu đo không tự trở thành mẫu tham chiếu chỉ vì đã chạy nhận diện hoặc xác minh. Không ghi đè raw hoặc kết quả cũ khi chạy AI lần nữa.

### 5.2. Đăng ký một hoặc nhiều mẫu mùi

1. USER mở trang Đăng ký mùi, chọn hồ sơ của mình hoặc tạo hồ sơ và xác nhận đồng ý sử dụng mẫu.
2. Nhấn Start; hệ thống chạy quy trình mục 4 và tự lưu mẫu.
3. Mẫu hoàn chỉnh được liên kết vào hồ sơ với mục đích tham chiếu theo yêu cầu đăng ký đã chọn trước; lưu trạng thái/QC. Có một mẫu hoàn chỉnh là đủ để hồ sơ có dữ liệu đăng ký; không bắt buộc thu thêm.
4. Có thể nhấn **Đăng ký thêm mẫu** để bắt đầu một lượt mới cho cùng hồ sơ, hoặc kết thúc. Mỗi lượt có UUID riêng. Mẫu lỗi/hủy vẫn có lịch sử nhưng không làm mẫu tham chiếu hoạt động.
5. Khi chưa có model, tham chiếu có trạng thái AI `PENDING_MODEL` hoặc `NOT_PROCESSED`; UI hiển thị “Đã lưu mẫu đăng ký — chưa sẵn sàng đối sánh”. Không báo đã xác minh danh tính. Sau khi model tích hợp, tạo đặc trưng cho các mẫu cũ hợp lệ và cập nhật trạng thái sẵn sàng.
6. Cho phép xem, bổ sung, thu hồi mẫu. Thu hồi loại khỏi tập tham chiếu cho lần AI tiếp theo, không sửa file raw. Không cần train lại chỉ vì thao tác lưu mẫu; cách tạo đặc trưng/đối sánh do module AI quyết định.

### 5.3. Xác minh danh tính 1:1 — luồng chính

Đây là chức năng chủ động do người dùng bấm, tách khỏi thời điểm kết thúc phép đo. Không tự động chạy xác minh chỉ vì thu xong.

**A. Đo mẫu mới rồi xác minh ngay**

1. Vào trang Xác minh danh tính → chọn **Thu mẫu mới**.
2. Nhấn Start và chờ hệ thống thu tự động, tự lưu raw/export và thông tin mẫu vào DB.
3. Khi lưu hoàn tất, màn hình hiển thị tên/mã mẫu, thời gian, QC và nút **Xác minh danh tính**. Người dùng có thể rời trang mà không mất mẫu.
4. Chọn hồ sơ đích cần xác minh (mặc định hồ sơ của mình nếu có; có thể chọn hồ sơ khác trong phạm vi được phép). Có thể chọn trước hoặc sau khi đo; bắt buộc có đích khi gửi yêu cầu xác minh.
5. Nhấn **Xác minh**. Backend lấy mẫu query đã lưu và các mẫu tham chiếu đang hoạt động, tương thích của hồ sơ đích; gửi vào AI adapter.
6. Hiển thị kết quả, lưu thêm bản ghi lần xác minh. Không khởi động lại cảm biến, bơm hoặc van khi chỉ chạy AI.

**B. Xác minh lại bằng mẫu đã lưu**

1. Vào trang Xác minh → **Chọn mẫu đã lưu**, hoặc vào Lịch sử đo → chọn mẫu → **Xác minh lại**.
2. Chọn mẫu query trước đây và hồ sơ đích được phép. Có thể chọn lại cùng đích hoặc đích khác được phép.
3. Nhấn Xác minh; dùng dữ liệu đã lưu, không thu mới, không cần warm-up và không chiếm trạm đo.
4. Lưu một lần chạy AI mới có `sample_id`, `target_person_id`, thời điểm chạy, model version, các mẫu tham chiếu thực tế sử dụng và kết quả. Giữ nguyên các kết quả trước đó.

```mermaid
flowchart TD
    A[Trang Xác minh] --> B{Nguồn mẫu}
    B -->|Đo mới| C[Start - tự thu và tự lưu]
    B -->|Mẫu cũ| D[Chọn từ lịch sử/mẫu đã lưu]
    C --> E[Mẫu query đã lưu]
    D --> E
    E --> F[Chọn hồ sơ đích được phép]
    F --> G[Nhấn Xác minh]
    G --> H[AI Adapter so với tập tham chiếu của đích]
    H --> I[Lưu lần chạy và hiển thị kết quả]
    I --> J[Chọn lại mẫu để xác minh tiếp]
    J --> D
```

**Quy tắc quan trọng:**

- Mẫu query dùng để xác minh được lưu lại mặc dù chưa nhấn Xác minh, model chưa có hoặc lần chạy AI thất bại. Lỗi AI không làm mất mẫu đã đo.
- Mẫu đã lưu dùng lại nếu user có quyền, còn file gốc/export, dữ liệu đã finalized và phù hợp đầu vào model. Mẫu lỗi hoặc thiếu file hiển thị lý do không dùng được.
- Không tự so một mẫu với chính nó: loại reference trùng sample/trial UUID hoặc hash dữ liệu query. Nếu không còn reference phù hợp, trả `NO_REFERENCE`/`UNAVAILABLE` thay vì xác minh giả.
- Thu hồi mẫu tham chiếu/hồ sơ hoặc thu hồi đồng ý phải có hiệu lực với các lần chạy mới. Lịch sử chỉ lưu kết quả đã xảy ra, không thay thế quyền truy cập hiện tại.
- Xác minh mẫu cũ là **phân tích lại dữ liệu đã thu**, không chứng minh người đó đang có mặt ở hiện tại. UI hiển thị cả thời gian thu và thời gian xác minh.

### 5.4. Nhận diện 1:N và phát hiện cà phê

- **Nhận diện:** thu mới hoặc chọn mẫu đã lưu → nhấn Nhận diện → AI adapter so với tập tham chiếu được phép → lưu kết quả. Không có model, gallery hoặc dữ liệu phù hợp thì hiển thị trạng thái riêng. Không coi ứng viên gần nhất là danh tính đã được xác nhận nếu adapter không hỗ trợ quyết định đó.
- **Cà phê:** thu mới hoặc chọn mẫu đã lưu → nhấn Kiểm tra cà phê → adapter coffee riêng → lưu kết quả. Không phụ thuộc hồ sơ mùi hoặc identity model. Kết quả chỉ mô tả dấu hiệu mùi cà phê trên mẫu đo, không suy ra việc uống cà phê hay sức khỏe.
- Có thể chạy nhiều tác vụ độc lập trên cùng mẫu đã lưu. Không bắt buộc gộp kết quả, lỗi tác vụ này không xóa kết quả tác vụ khác.

## 6. Thiết kế database và lưu trữ rút gọn

Đề xuất 9 bảng chính; có thể điều chỉnh schema lúc triển khai miễn giữ đúng quan hệ nghiệp vụ. Không cần tái tạo đầy đủ hơn 20 bảng của V1.

| Bảng | Các trường chính đề xuất |
| --- | --- |
| `users` | id, username, password_hash, role, status, created_at |
| `persons` | id, owner_user_id, display_name, status, consent_version, consent_at, consent_revoked_at |
| `device_sessions` | id/UUID gốc, firmware/profile, started_at, ended_at, status, fault |
| `measurements` | id, trial_uuid unique, session_id, owner_user_id, purpose, person_id nullable, status, start/end, phase, config_snapshot, idempotency_key |
| `odor_samples` | id, measurement_id unique, owner_user_id, reference_person_id nullable, reference_status, raw/export/meta relative paths, hash, finalized, QC, availability, created_at |
| `embeddings` | id, sample_id, model_id/version, preprocessing_version, vector hoặc artifact path; chỉ tạo dữ liệu khi AI cung cấp |
| `inference_results` | id, sample_id, requested_by, task, target_person_id nullable, reference_snapshot, model_version, status, decision, result_payload, error, requested_at, finished_at, idempotency_key |
| `system_logs` | id, actor_id nullable, action, severity, measurement_id nullable, message, timestamp |
| `settings` | key, value, updated_by, updated_at |

Có thể dùng thêm bảng `auth_sessions` nếu chọn session cookie lưu phía server; dùng bảng consent riêng nếu cần lưu lịch sử nhiều lần đồng ý. Đây là bổ sung có lý do, không phải yêu cầu mở rộng toàn bộ schema cũ.

Quan hệ: `users` 1:N `persons` / `measurements`; `device_sessions` 1:N `measurements`; `measurements` 1:0..1 `odor_samples`; `persons` 1:N mẫu tham chiếu; `odor_samples` 1:N `embeddings` / `inference_results`. Một hồ sơ có nhiều mẫu, một mẫu có nhiều lần xác minh. `target_person_id` chỉ lưu trong lần chạy AI, không làm đổi chủ mẫu query.

### 6.1. Quy tắc lưu dữ liệu

- Giữ layout raw/export hiện tại và UUID của trial. DB lưu đường dẫn tương đối theo data root, hash và metadata; không sửa tên/thông tin trong raw khi đổi tên hồ sơ.
- Recorder đóng file/export trước; kiểm tra tồn tại, trạng thái, hash; sau đó upsert measurement/sample trong transaction. Chỉ hiển thị “Đã lưu mẫu” sau commit. Không báo đã lưu nếu chỉ gửi lệnh `finish`.
- Giữ manifest/index hiện có hoặc thêm manifest hoàn tất nhỏ nếu cần; khởi động lại có bước đối chiếu file đã đóng và DB để khôi phục bản ghi thiếu. Không cần outbox/spool nhiều tầng ở MVP nhưng phải có khả năng retry đồng nhất, không nhân đôi mẫu.
- Lỗi DB/file: hiển thị chờ đồng bộ hoặc lưu thất bại, giữ raw còn hợp lệ; không chạy AI trên export chưa finalized. File thiếu hoặc hash sai đánh dấu không khả dụng, không tự sửa hash để bỏ qua lỗi.
- Lượt đo hủy/lỗi có lịch sử riêng, không tự tạo tham chiếu hoạt động. Mẫu query và kết quả lưu qua nhiều lần mở web; backup phải bao gồm DB và raw tương ứng.
- Nhập dữ liệu cũ là chức năng admin tùy nhu cầu: xem trước, đối chiếu UUID/hash, bỏ trùng, báo xung đột, xác nhận người và đồng ý trước khi dùng làm tham chiếu. Không tự nhập nhãn train thành người đã đăng ký. Mock/emulation không đưa vào dữ liệu thật.
- Thu hồi mẫu tham chiếu và xóa dữ liệu gốc là hai việc khác nhau. Session raw có thể chứa nhiều trial; không cắt/xóa trực tiếp một đoạn CSV. Chốt chính sách lưu giữ, quyền xử lý/xóa và thời hạn trước khi mở cho người dùng thực.

## 7. Điểm tích hợp AI (do người phụ trách AI triển khai sau)

### 7.1. Phạm vi bắt buộc của phần mềm

Chỉ xây dựng contract, adapter, lưu dữ liệu đầu vào/đầu ra, trạng thái, thao tác UI và mock có nhãn. Không tự chọn ResCNN64 hay model mới, không chốt embedding 64 chiều, cosine, ngưỡng, cách gộp nhiều mẫu, không train/hiệu chuẩn và không sửa artifact hiện có. V1 mô tả ResCNN64 và model coffee đã có, nhưng V2 không ràng buộc sản phẩm vào chúng.

Interface đề xuất (tên và kiểu chi tiết có thể chốt với người phụ trách AI):

```python
class AIAdapter:
    def get_model_status(self, task): ...
    def prepare_reference(self, sample, person_id): ...
    def identify(self, query_sample, references): ...
    def verify(self, query_sample, target_person_id, references): ...
    def detect_coffee(self, query_sample): ...
```

`sample` cung cấp ID, export/raw đã chốt, metadata, cấu hình thu, hash và QC qua đối tượng nội bộ đã kiểm quyền. `references` gồm các mẫu tham chiếu hợp lệ, hoặc artifact đặc trưng tương thích do AI cung cấp. Không gửi đường dẫn tùy ý từ frontend. `prepare_reference` có thể trả embedding, artifact hoặc kết quả chuẩn bị phù hợp; lưu đặc trưng chỉ khi cần, không yêu cầu cố định kích thước.

### 7.2. Kết quả và trạng thái

| Trạng thái | Ý nghĩa |
| --- | --- |
| `MODEL_NOT_CONFIGURED` | Chưa tích hợp model cho tác vụ |
| `PENDING` / `RUNNING` | Đã yêu cầu / đang chạy AI |
| `SUCCEEDED` | Adapter trả kết quả hợp lệ theo contract |
| `UNAVAILABLE` / `NO_REFERENCE` | Dữ liệu hoặc mẫu tham chiếu không đủ |
| `FAILED` | Adapter lỗi hoặc vượt timeout |

Quyết định nghiệp vụ (tách khỏi trạng thái chạy): identify có thể trả `MATCHED`, `UNKNOWN`, `RANKED_ONLY`, `UNCERTAIN`; verify có thể trả `VERIFIED`, `NOT_VERIFIED`, `SIMILARITY_ONLY`, `UNCERTAIN`; coffee có thể trả `DETECTED`, `NOT_DETECTED`. Chỉ hiển thị quyết định được adapter hỗ trợ và chứng minh phù hợp; không giả ngưỡng hoặc biến điểm tương đồng thành xác suất.

Mỗi kết quả lưu task, sample_id, target_person_id nếu có, model/preprocessing version, tham chiếu được sử dụng, decision, score nếu model cung cấp, message/reason, timestamp. Có thể lưu JSON payload mở rộng, nhưng không để UI phụ thuộc vào cấu trúc nội bộ của từng model.

Khi chưa có AI thật, nút Xác minh/Nhận diện/Kiểm cà phê có thể trả thông báo “Chưa tích hợp model”; vẫn xem/chọn/lưu được mẫu. Mock dùng ở môi trường test, hiển thị rõ `MOCK`, không tạo kết quả thật. Chạy AI trên worker nền đơn giản có timeout và giới hạn số job; retry tạo lần chạy mới khi người dùng chủ động yêu cầu, retry HTTP cùng idempotency key không tạo bản ghi trùng. Khi backend restart, đánh dấu job dở là gián đoạn hoặc cho chạy lại có chủ ý, không tự báo thành công.

## 8. API đề xuất và giao diện theo dõi

API `/api/v1`, route bên dưới là thiết kế mới, chưa phải endpoint đang tồn tại. Ưu tiên ít endpoint, giữ quyền truy cập theo tài khoản và tài nguyên.

| Method / Route | Chức năng |
| --- | --- |
| `POST /auth/register`, `/auth/login`, `/auth/logout` | Tài khoản và phiên đăng nhập |
| `GET /auth/me`, `POST /auth/change-password` | Thông tin/đổi mật khẩu |
| `GET /device/status`, `GET /device/signals` | Trạng thái, phase, timer, tín hiệu/cảnh báo đã lọc |
| `POST /measurements` | Start tự động; purpose, person_id nếu đăng ký, idempotency key |
| `GET /measurements`, `GET /measurements/{id}` | Lịch sử và snapshot lượt đo |
| `POST /measurements/{id}/cancel` | Hủy/dừng lượt thuộc quyền |
| `GET /persons`, `GET/PATCH /persons/{id}` | Hồ sơ trong phạm vi cho phép; có thể thêm POST tạo hồ sơ |
| `GET /samples`, `GET /samples/{id}` | Danh sách mẫu đã lưu; bộ lọc mục đích, QC, availability |
| `POST /samples/{id}/revoke-reference` | Thu hồi tư cách mẫu tham chiếu |
| `POST /samples/{id}/inferences` | Chạy identify/verify/coffee trên mẫu đã lưu; verify có target_person_id |
| `GET /samples/{id}/inferences`, `GET /inferences/{id}` | Lịch sử và tiến trình từng lần chạy |
| `GET /models/status` | Trạng thái adapter theo tác vụ |
| `/admin/users`, `/admin/persons`, `/admin/samples` | Quản lý dữ liệu theo quyền |
| `POST /admin/device/actions`, `GET/PATCH /admin/settings` | Warm-up/mở phiên, bảo trì, làm sạch, dừng, cấu hình |
| `GET /admin/logs`, `/admin/storage` | Lỗi, nhật ký, dung lượng, thông tin backup |

Ví dụ yêu cầu xác minh lại, không phát lệnh xuống ESP32:

```json
{
  "task": "VERIFICATION",
  "target_person_id": "person-uuid",
  "idempotency_key": "new-run-uuid"
}
```

Mẫu query lấy từ `{id}` trong đường dẫn `/samples/{id}/inferences`. Mỗi lần bấm xác minh chủ ý dùng key mới; HTTP retry dùng lại key đó. API kiểm quyền mẫu query, hồ sơ đích, dữ liệu tham chiếu và tình trạng file trước khi chạy.

Live monitoring lấy snapshot bằng polling; biểu đồ có cửa sổ giới hạn, không tải toàn bộ raw mỗi giây. Browser refresh lấy lại phase và thời gian từ server. Trạm bận trả 409; thiếu quyền 401/403 hoặc 404 theo chính sách; input sai 422; lỗi thiết bị có mã lỗi rõ. ACK/receipt nội bộ là nguồn xác nhận thao tác, HTTP 202 chỉ nghĩa đã tiếp nhận.

## 9. Vận hành, an toàn và bảo mật ở mức MVP

- Một trạm, một lượt đo hoạt động. Dùng khóa/transaction ngắn và khóa thiết bị để chống Start đồng thời; không cần hệ thống lease/xếp hàng phức tạp. Người dùng khác xem lịch sử hoặc báo trạm bận.
- Gateway giữ quyền Serial độc quyền, kiểm phase và lệnh hợp lệ, không cho frontend gửi lệnh Serial/PWM tùy ý. Manual bơm/van chỉ ở chế độ bảo trì và không chồng lên phép đo.
- Giữ preflight, heartbeat, ACK, timeout và chính sách dừng của core. Không mù quáng retry lệnh khi chưa rõ MCU đã nhận chưa. Phân biệt lệnh OFF, ACK OFF và trạng thái cơ khí thật chưa được xác nhận.
- Các lỗi USB short-write và ADS preflight đã nêu trong V1 cần được kiểm tra riêng; không nới timeout/bỏ kiểm tra chỉ để web có vẻ chạy ổn. Kiểm nguồn, đường khí, cảm biến và khả năng dừng tải an toàn trước test thật.
- Mật khẩu hash bằng thư viện chuẩn, session có thời hạn, cookie HttpOnly/SameSite, chống CSRF nếu dùng cookie, rate limit đăng nhập, revoke session khi khóa tài khoản. Không lưu mật khẩu/token/secret trong repo hoặc log.
- API lọc ownership, đặc biệt route chọn lại mẫu đã lưu và target xác minh. Chỉ công bố tên/dữ liệu danh tính trong phạm vi đồng ý. Không trả raw path, token hoặc traceback cho USER.
- Mặc định chạy localhost. Khi cần điện thoại trong LAN: cấu hình bind/firewall có chủ ý và HTTPS phù hợp nếu truyền thông tin đăng nhập/mẫu danh tính; không mở Internet. Web dev giữ local, không chạy song song giữ Serial.
- Backup SQLite theo cơ chế nhất quán của SQLite (không chỉ copy file DB đang ghi), kèm raw, config, manifest và model nếu đã có. Có hướng dẫn thử restore, không tự khởi động tải khi restore.
- Bàn giao bằng script khởi động/dừng trên Windows, cấu hình đường dẫn và COM ngoài code, hướng dẫn vận hành ngắn. Chưa bắt buộc đóng gói installer hay tự chạy lúc boot Windows; ưu tiên người vận hành khởi động có chủ ý.

## 10. Kế hoạch triển khai theo Stage

Không cần viết lại toàn bộ repo trong một lần. Mỗi stage có phạm vi, kiểm thử và báo cáo chênh lệch source; chỉ chuyển stage khi gate tương ứng đạt. Có thể chuẩn bị giao diện mock song song khi phần cứng chưa ổn định.

| Stage | Công việc chính | Điều kiện hoàn thành |
| --- | --- | --- |
| 0 — Kiểm kê và chốt contract | Đọc source/AGENTS/config/firmware; xác nhận lệnh chuyển WAIT, đường khí, timeline 90s, raw/export, mô hình module và quyền truy cập | Có đặc tả, sơ đồ trạng thái, ERD/API tối thiểu; chưa mở COM hoặc sửa raw/model |
| 1 — Nền tảng web | FastAPI, React, SQLite/migration, auth, USER/ADMIN, cấu hình Windows | Đăng nhập/phân quyền/ownership test đạt; chạy được môi trường mock |
| 2 — Tích hợp phần cứng | Gateway một owner, snapshot, biểu đồ, warm-up, preflight, cảnh báo, cancel/maintenance | Mock/emulator chạy đúng; kiểm phần cứng có giám sát khi được phép |
| 3 — Thu tự động một nút | Điều phối timeline, ACK, tự finish/next, đặt tên, lưu mẫu, reconcile lỗi | Một Start → đủ pha → dữ liệu finalized → DB lưu; refresh/double-click không tạo lượt mới |
| 4 — Hồ sơ và thư viện mẫu | Person, đăng ký một/nhiều mẫu, mẫu query lưu riêng, lịch sử, chọn lại mẫu, thu hồi | Đăng ký nhiều mẫu cùng người; query được lưu ngay cả chưa chạy AI; mẫu đã lưu chọn lại được |
| 5 — Chuẩn bị AI | Adapter/status/mock, verify sau thu, verify lại mẫu cũ, identify và coffee độc lập | Có thể chạy UI qua mock; chưa có model báo đúng; mỗi lần xác minh lưu kết quả riêng, không mở COM |
| 6 — Hoàn thiện UI/Admin | Trang user, admin, logs, cấu hình, quyền, hướng dẫn, backup/restore | Người mới dùng được luồng chính; admin xử lý lỗi thông thường không sửa code |
| 7 — Test và bàn giao laptop | E2E, nhiều lượt thật, mất USB/DB, hủy, restart, quyền truy cập, script chạy, tài liệu | Đạt checklist mục 11; tách bằng chứng mock/hardware/AI thật |
| Sau MVP — AI thật và Pi 4 | Người phụ trách AI tích hợp/kiểm chứng model; khi bản laptop ổn định thì chuyển Pi | Không coi AI thật hoặc Pi đã hoàn thành khi mới có interface hay sơ đồ |

Không đưa dự toán 7–9 tuần của V1 sang V2 như cam kết: chưa kiểm kê khối lượng sửa firmware/gateway, tiến độ nhóm hoặc thời gian kiểm phần cứng. Chốt ước lượng sau Stage 0.

## 11. Kiểm thử và tiêu chí nghiệm thu

### 11.1. Phần mềm, dữ liệu và AI adapter

- [ ] USER không truy cập được trang/API admin hoặc mẫu/lịch sử của người khác chỉ bằng đổi URL/UUID.
- [ ] Đăng ký một mẫu, rồi bổ sung nhiều mẫu cùng người; không tạo hồ sơ mới ngoài ý muốn.
- [ ] Một lần Start hoàn thành luồng tự động và tự lưu, không cần nút xác nhận giữa các pha hay nút Save.
- [ ] Timer không phụ thuộc browser; refresh/mất browser không làm bắt đầu lại; hai user Start đồng thời chỉ một lượt được chấp nhận.
- [ ] Mẫu xác minh được lưu dù người dùng chưa nhấn Xác minh hoặc model chưa được tích hợp.
- [ ] Sau thu và lưu, có nút Xác minh rõ ràng; chọn đích hợp lệ rồi chạy được adapter.
- [ ] Chọn mẫu cũ và xác minh lại ít nhất hai lần không thu mới, không mở COM/chiếm trạm, không sửa raw, không ghi đè kết quả trước.
- [ ] Mẫu query không tự thành reference; không tự so với cùng trial/hash; thu hồi reference có hiệu lực lần chạy sau.
- [ ] Model chưa có → MODEL_NOT_CONFIGURED, không giả danh tính/cà phê; mock phân biệt rõ với thật.
- [ ] Coffee độc lập identity; lỗi một tác vụ không xóa dữ liệu hoặc kết quả khác.
- [ ] Lỗi file/DB sau thu, khởi động lại, file thiếu/hash sai được nhận biết; retry không tạo sample trùng.
- [ ] Backup/restore giữ được hồ sơ, liên kết mẫu, lịch sử và raw đúng.

### 11.2. Phần cứng thật và trải nghiệm

- [ ] Đọc ổn định đủ mảng cảm biến theo cấu hình đang dùng; kiểm mapping kênh và profile.
- [ ] Warm-up, preflight, ACK và các pha bơm/van đúng hợp đồng; kiểm tín hiệu và quan sát đường khí thực tế.
- [ ] Timeline 60 + 30 + 60 + 120 + 60 giây đúng cấu hình, ghi mốc thực tế và sai lệch chuyển pha nếu có.
- [ ] Cảnh báo ổn định/tồn dư không tự khóa phép đo vì chất lượng tín hiệu; lỗi điều khiển nghiêm trọng vẫn xử lý an toàn.
- [ ] Hủy ở các pha, rút USB có giám sát, timeout ACK, lỗi ghi và restart không gây tự tiếp tục lượt cũ; xác nhận dừng tải thực tế theo quy trình an toàn.
- [ ] Thử liên tục ít nhất 30–60 phút sau warm-up, qua nhiều lượt và blank; đề xuất tối thiểu 5 lượt hoàn chỉnh liên tiếp làm gate demo, tăng thêm nếu lỗi cũ chưa được loại trừ. Đây là mục tiêu kiểm thử, không phải chứng nhận độ bền.
- [ ] Người mới tự thao tác trên laptop: đăng ký, đo xác minh, chọn lại mẫu đã lưu, xem kết quả/lịch sử; admin xem trạng thái và hỗ trợ khi lỗi.
- [ ] Bàn giao script chạy/dừng và hướng dẫn sử dụng; không cần sửa code hay gõ lệnh giữa các lượt đo.

MVP laptop được nghiệm thu khi các chức năng phần mềm/thiết bị trong phạm vi chạy thật đạt gate, còn AI được ghi rõ trạng thái tích hợp. Khi chưa có AI thật hoặc chưa kiểm chứng, không công bố độ chính xác hay tuyên bố đã xác minh danh tính thành công bằng mùi.

## 12. Các quyết định còn mở và hướng chuyển Pi 4

### 12.1. Việc cần đối chiếu ở Stage 0

| Nội dung | Mặc định của V2 / việc cần kiểm tra |
| --- | --- |
| Mốc 90 giây | Sau baseline 60s, gồm 30s chuẩn bị và 60s ổn định; xác nhận nếu ý định thực tế là tính từ Start |
| Đường khí khi chuẩn bị | Chưa tự suy diễn trạng thái bơm/van; xác nhận cơ khí và firmware để không thu nhầm pha |
| Recovery tự động | Xác nhận quy trình chuyển đường khí và hướng dẫn người rời vị trí; giữ window 60s, không đổi model input |
| Model contract | Chốt với người phụ trách AI khi cung cấp model; hiện chỉ interface linh hoạt |
| Quyền chọn hồ sơ đích | Mặc định chính mình; hồ sơ khác phải được cấp quyền/đồng ý, admin hỗ trợ theo phạm vi |
| Chính sách lưu/xóa | Chốt thời hạn, xử lý consent/revoke, quyền truy cập raw trước pilot người dùng thực |
| Môi trường chạy | Laptop Windows trước, kiểm Python/driver/config thực tế; SQLite và polling là phương án đơn giản hóa đề xuất |

### 12.2. Chuẩn bị chuyển Raspberry Pi 4 sau này

Ngay từ bản laptop, tách cấu hình COM/serial, đường dẫn data root, môi trường và model path khỏi logic nghiệp vụ. Dùng `pathlib`, không hardcode `D:\\...` hoặc `COM8` trong service; không phụ thuộc script Windows trong core Python. Giữ DB/migration và định dạng file có thể chuyển nền tảng.

Khi chuyển Pi: kiểm tương thích Python/ARM64 và model, USB permissions/by-id, RAM/CPU, tốc độ suy luận, lưu trữ, chạy dịch vụ tự khởi động có kiểm soát tải, chuyển DB/raw nhất quán, kiểm lại toàn bộ luồng phần cứng. Chưa làm các việc này trong V2 laptop.

### 12.3. Prompt triển khai Stage 0 cho Codex

```text
Đọc AGENTS.md, configs/project_target.json (nếu có), tài liệu protocol/dataset hiện hành,
code hiện tại và KE_HOACH_ROBONOSE_WEB_USER_ADMIN_V2.md. V2 là phạm vi sản phẩm mới;
giữ contract phần cứng và dữ liệu hiện có, báo mọi xung đột trước khi thay đổi.

Chỉ thực hiện Stage 0: kiểm kê source, xác định các interface có thể tái sử dụng,
chốt thiết kế FastAPI/React/SQLite đơn giản trên laptop Windows, một owner Serial,
state machine tự động một nút Start với baseline 60s, WAIT 30+60s, exposure 120s,
recovery 60s, tự finish/next và lưu raw/export/DB. Xác minh logic bơm/van và ACK
trong các pha. Cảnh báo ổn định/tồn dư chỉ là cảnh báo, không bỏ bảo vệ lỗi kỹ thuật.

Thiết kế hồ sơ nhiều mẫu; tách sample query khỏi reference. Xác minh sau khi
thu và lưu thành công bằng nút Xác minh, cho phép chọn mẫu đã lưu để xác minh lại
không đo mới. Mỗi lần AI có bản ghi độc lập. AI chỉ chừa adapter, status và mock;
không train, sửa model, chọn thuật toán hay tự hiệu chuẩn.

Đầu ra: đặc tả triển khai, ERD tối giản, state machine, API contract, danh sách
file/module dự kiến thay đổi, backlog Stage 1–7, test gate và điểm chưa rõ.
Chưa thực hiện Stage 1, không sửa firmware/raw/model, không mở COM, không bật tải.
Không triển khai Raspberry Pi 4 trong phạm vi hiện tại. Ưu tiên đơn giản nhưng
không bỏ quyền truy cập, khóa trạm, ACK, lưu dữ liệu nhất quán và dừng an toàn.
```

---

**Kết luận:** RoboNose V2 hướng tới một sản phẩm đồ án một trạm dễ sử dụng: laptop điều khiển ESP32-S3, một nút Start hoàn thành phép đo, dữ liệu tự lưu và tái sử dụng, web User/Admin đủ chức năng, AI tích hợp qua interface độc lập. Bản kế hoạch không thay đổi source hiện tại và không xác nhận các gate đã đạt.
