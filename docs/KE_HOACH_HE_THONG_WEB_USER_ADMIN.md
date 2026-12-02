# Kế hoạch hệ thống RoboNose dành cho người dùng và quản trị viên

Ngày lập: **02/12/2026**, Asia/Saigon. Trạng thái: **ĐỀ XUẤT TRIỂN KHAI — chưa triển khai**.

Tài liệu này được lập theo yêu cầu xây dựng web sản phẩm từ hệ thu/test hiện có. Lần làm việc này chỉ đọc source và viết kế hoạch; không thay source, firmware, cấu hình, model, database hay dữ liệu thu, không mở COM và không chạy tải. Các thành phần, đường dẫn và API mang nhãn “đề xuất” chưa tồn tại chỉ vì được mô tả trong tài liệu.

## 1. Mục tiêu và phạm vi

Hệ thống có hai không gian giao diện: **người dùng** và **admin**, dùng chung một backend, database và các dịch vụ đo/suy luận. Người dùng thực hiện tác vụ theo hướng dẫn, không phải biết trial UUID, COM, terminal, profile BME hoặc câu lệnh firmware.

Hai nhóm chức năng chính:

1. **Danh tính qua mẫu mùi:** đăng ký hồ sơ mùi từ một lần đo, lưu vào database; đo mẫu mới để tìm người giống nhất trong danh sách đã đăng ký. Bổ sung xác minh 1:1 khi người dùng chọn trước một danh tính.
2. **Dấu hiệu mùi cà phê trên mẫu đo:** đo một mẫu và trả kết quả có/không phát hiện dấu hiệu cà phê hoặc không đủ dữ liệu. Đây là kết quả phân loại tín hiệu mùi; không suy ra người đó đã uống cà phê, liều lượng hay tình trạng sức khỏe.

Admin quản lý tài khoản, hồ sơ danh tính, mẫu tham chiếu, phiên đo, thiết bị, model, sự cố và nhật ký. Web dev hiện tại tiếp tục phục vụ chẩn đoán riêng trong quá trình chuyển đổi.

### Phạm vi MVP

- Một laptop Windows gắn một ESP32-S3; một tác vụ đo vật lý tại một thời điểm.
- User/admin đăng nhập; giao diện tiếng Việt, dùng được trên laptop và trình duyệt điện thoại trong LAN được cấu hình.
- Thu đủ baseline/exposure/recovery bằng bộ điều khiển hiện có, lưu raw bất biến, chạy model thật.
- Đăng ký một mẫu hợp lệ là đủ để tạo hồ sơ ACTIVE; cấu trúc dữ liệu cho phép bổ sung nhiều mẫu sau này.
- Gallery danh tính nằm trong database và thay đổi theo đăng ký/thu hồi mẫu.
- Chưa công khai Internet, chưa cần microservices, MQTT, OTA, mobile app hay tự huấn luyện model trên web.

### Giả định để lập kế hoạch

- Người đo trực tiếp có mặt tại trạm; tài khoản đăng nhập và danh tính sinh học được đăng ký là hai thực thể khác nhau.
- USER mặc định đo cho bản thân; admin được hỗ trợ tạo hồ sơ cho người khác với căn cứ đồng ý được lưu.
- Trạm thu phục vụ lần lượt; người dùng khác có thể xem lịch sử hoặc chờ lượt.
- Chức năng cà phê độc lập với đăng ký danh tính, không yêu cầu hồ sơ mùi trước đó.
- Có thể dùng cùng một lượt đo cho hai kết quả nếu người dùng chọn mục đích kết hợp; lỗi một model không xóa kết quả model còn lại.
- Đây là các mặc định đề xuất, có thể điều chỉnh trước giai đoạn thiết kế chi tiết mà không ngăn việc chuẩn bị phần mềm.

## 2. Những gì source hiện tại đã có và còn thiếu

| Thành phần hiện có | Bằng chứng source | Cách sử dụng trong sản phẩm |
| --- | --- | --- |
| Session/command queue | `robonose_s3/session.py` | Dùng lại cơ chế thu không chặn, đưa vào gateway thiết bị |
| MCU sở hữu pha, ACK và preflight | `hardware.py`, `serial_device.py`, `usb_protocol.py`; firmware dataset | Giữ hợp đồng phần cứng; API sản phẩm chuyển yêu cầu nghiệp vụ thành lệnh hợp lệ |
| Một writer và raw theo phiên/lượt | `recorder.py`, `storage_layout.py` | Raw tiếp tục là hồ sơ đo gốc; database lưu liên kết, hash và trạng thái |
| Thống kê/QC | `quality.py`, `analysis.py`, `signals.py` | Tái sử dụng, bổ sung chính sách đủ điều kiện đăng ký/nhận diện |
| Web HTTP nội bộ | `web_server.py`, `web/index.html`, `web/app.js` | Tham khảo snapshot/luồng lệnh; chưa phải API sản phẩm có tài khoản |
| ResCNN64 | `rescnn64.py`, `rescnn_worker.py` | Tái sử dụng preprocessing và encoder; bổ sung interface embedding và gallery database |
| Kho tham chiếu cố định | `models/rescnn64/20261119_053351_6b8717/references.json` | Chỉ làm nguồn nhập có kiểm duyệt; không tự coi mọi nhãn train là user đã đăng ký |
| Model cà phê | `coffee_detection/__init__.py`, `coffee_detection/model.json` | Tái sử dụng trích đặc trưng và phân loại; tách thành job độc lập |
| Job inference | `inference.py` | Tham khảo worker/queue; trạng thái hiện nằm trong RAM, cần lưu bền trong DB |
| Kiểm thử | `tests/test_rescnn64.py`, `test_web_dashboard.py`, `test_serial_*`, `test_dataset.py` | Giữ regression và bổ sung test nghiệp vụ/phân quyền |

Các khoảng trống quan trọng đã thấy trong code:

- Chưa có tài khoản, RBAC, ownership, migration database, hồ sơ người, enrollment hoặc gallery động.
- `ResCNN64Predictor.predict_identity()` dùng labels/references từ artifact; đăng ký mẫu mới lên filesystem chưa làm nó xuất hiện trong kho đối sánh hiện tại.
- `_embedding()` đang là phương thức nội bộ; cần interface dịch vụ ổn định trước khi dùng cho enrollment.
- Kết quả danh tính chưa hiệu chuẩn có `status=RANKED_ONLY` nhưng vẫn có thể chứa `predicted_id` bằng nhãn gần nhất. API sản phẩm phải căn cứ `status`/calibration, không biến nhãn này thành “đã xác minh”.
- Coffee hiện chạy trong nhánh identity của `InferenceCoordinator`; identity lỗi có thể làm job tổng lỗi dù coffee đã tính được. Sản phẩm cần kết quả độc lập theo từng tác vụ.
- Catalog filesystem không phải nguồn phân quyền. Chỉ thêm route `/admin` hoặc ẩn nút không bảo vệ được dữ liệu.
- Các log đã phân tích trước đây có USB short-write và lỗi preflight ADS. Cần hoàn thành gate hardware trước nghiệm thu sản phẩm, không coi UI mới là cách sửa các lỗi này.

## 3. Vai trò và phân quyền

| Hành động | USER | ADMIN |
| --- | --- | --- |
| Xem/sửa tài khoản của mình | Có | Có; hỗ trợ quản lý tài khoản khác có audit |
| Đăng ký/thu bổ sung mẫu cho bản thân | Có | Có |
| Đo để tìm danh tính hoặc kiểm cà phê | Có, khi giữ quyền tác vụ tại trạm | Có |
| Xem kết quả và lịch sử | Của mình; kết quả tìm kiếm theo giới hạn công bố | Toàn hệ thống theo nhiệm vụ |
| Xem raw, wire log, COM và cấu hình kỹ thuật | Không | Có quyền chẩn đoán/export riêng |
| Thu hồi mẫu tham chiếu | Mẫu của mình | Toàn hệ thống, có lý do |
| Gán một mẫu cho người khác | Không | Có với nguồn gốc và căn cứ đồng ý |
| Đổi nhãn model, threshold, profile đo | Không | Model/profile theo version và gate kiểm chứng |
| Bảo trì, mở/đóng phiên thiết bị, xử lý fault | Không tự tùy biến phần cứng | Có; vẫn qua gateway và MCU |
| Dừng tác vụ đang do mình điều khiển | Có | Có thể can thiệp mọi tác vụ; phải log lý do |
| Xóa dữ liệu của người khác, cấp quyền admin | Không | Quyền hạn riêng, có kiểm tra phía server |

MVP dùng hai role USER/ADMIN, chưa tạo role OPERATOR riêng. Khi mở rộng nhiều trạm có thể tách quyền vận hành khỏi quyền quản trị danh tính. Tài khoản admin đầu tiên tạo bằng quy trình bootstrap cục bộ; đăng ký công khai không nhận trường tự cấp role admin.

## 4. Luồng người dùng

### 4.1 Tài khoản và trang chủ

Đăng ký tài khoản/đăng nhập → xem trạm sẵn sàng hay đang bận → chọn một trong ba thẻ: “Đăng ký mùi của tôi”, “Tìm/xác minh danh tính”, “Kiểm tra mùi cà phê”. Đăng ký tài khoản không tự đăng ký mùi và không mở thiết bị. Trang chủ hiển thị hồ sơ đã đăng ký, lần đo gần nhất, tình trạng trạm và hướng dẫn chuẩn bị.

MVP có đổi mật khẩu và admin đặt lại bằng mã một lần có thời hạn; khôi phục qua email là giai đoạn sau khi có SMTP. Chưa cần tên miền/email để demo tại trạm.

### 4.2 Đăng ký mùi từ một lần đo

1. USER tạo/chọn hồ sơ của mình, xác nhận thông tin hiển thị và phạm vi sử dụng mẫu.
2. Backend tạo `measurement_request` với mục đích ENROLLMENT, chưa đưa hồ sơ vào gallery.
3. Kiểm trạm và giữ lượt đo bằng lease; nếu bận, hiển thị vị trí chờ, không bắt đầu timer pha.
4. Wizard hướng dẫn baseline 60 s → chờ đặt mẫu → exposure 120 s → chờ recovery → recovery 60 s → chốt lượt. Tối thiểu 4 phút cộng warm-up và thời gian người dùng thao tác.
5. `finish` rồi `next` qua gateway để đóng export. Chỉ khi có export finalized, metadata và hash mới chuyển sang kiểm tra đầu vào model.
6. Chạy preprocessing/encoder; nếu dữ liệu không đạt, lưu lượt thất bại và lý do, cho phép đo lại bằng request/trial mới.
7. Nếu đạt, tạo embedding 64 chiều và mẫu đăng ký STAGED; user xác nhận lưu hồ sơ. Một transaction kích hoạt enrollment, cập nhật gallery revision và audit.
8. Thông báo “Đã lưu hồ sơ mùi” sau commit, không thông báo chỉ vì lệnh đã vào queue.

Một mẫu hợp lệ được chấp nhận cho MVP; gợi ý 2–3 mẫu ở các phiên/ngày khác nhau để khảo sát độ ổn định, không ép người dùng thu nhiều mẫu trước khi được đăng ký lần đầu. Đăng ký không tự train lại encoder. Kiểm gần trùng với hồ sơ khác chỉ là cảnh báo cho admin, không tự gán danh tính.

### 4.3 Nhận diện 1:N trong database

1. USER chọn “Tìm danh tính”, giữ trạm và thu một lượt mới; query không tự trở thành mẫu đăng ký.
2. Chạy QC/encoder, đối sánh với gallery ACTIVE tương thích cùng encoder/preprocessing version.
3. Loại mẫu tự so bằng trial UUID và raw hash. Gom kết quả theo `person_id`, không theo tên hiển thị; tên có thể trùng.
4. Với chính sách MVP, điểm người là cosine lớn nhất trong các mẫu ACTIVE của người đó; version hóa chính sách này. Giới hạn số mẫu ACTIVE/người bằng cấu hình đã đánh giá để tránh một người có quá nhiều mẫu được lợi không kiểm soát.
5. Trả người giống nhất và điểm tương đồng. Nếu chưa có ngưỡng hiệu chuẩn, trạng thái RANKED_ONLY: “Mẫu gần nhất: …; chưa đủ căn cứ xác nhận đã đăng ký”. Không đổi cosine thành phần trăm chắc chắn.
6. Sau khi hiệu chuẩn, dùng similarity threshold và margin giữa hai người khác nhau để cho MATCHED hoặc UNKNOWN; lưu threshold version/gallery revision cùng kết quả.

Không có gallery → EMPTY_GALLERY. Có một người → vẫn xếp hạng, nhưng không có margin top-2; chính sách MVP chưa kết luận MATCHED 1:N trong trường hợp này. Mẫu lỗi → UNAVAILABLE với hướng dẫn đo lại, không UNKNOWN. USER chỉ xem tên hiển thị được cho phép trong kết quả gần nhất; không duyệt toàn bộ gallery, email, raw hoặc hồ sơ của người khác. Admin xem bảng xếp hạng đầy đủ.

### 4.4 Xác minh 1:1

USER khai báo hồ sơ cần xác minh (mặc định chính mình) → đo mẫu mới → so với mẫu ACTIVE của hồ sơ đó. Kết quả gồm similarity và VERIFIED/NOT_VERIFIED chỉ khi có ngưỡng 1:1 đã hiệu chuẩn; nếu chưa, trả SIMILARITY_ONLY. Ngưỡng này độc lập với ngưỡng nhận diện 1:N; không dùng margin top-2 khi chỉ so một danh tính. MVP ưu tiên tìm gần nhất 1:N; có thể giao xác minh 1:1 ở đợt bổ sung.

### 4.5 Kiểm tra mùi cà phê độc lập

USER chọn “Kiểm tra mùi cà phê” → thu cùng wizard → chốt export → chạy coffee model → trả một trong:

- DETECTED: “Phát hiện dấu hiệu mùi cà phê trong mẫu đo”.
- NOT_DETECTED: “Không phát hiện dấu hiệu mùi cà phê trong mẫu đo”.
- UNAVAILABLE: thiếu độ phủ/cờ valid/thời gian hoặc model lỗi; không gán thành “không có”.

Không cần gallery hoặc model danh tính sẵn sàng. MVP giữ quyết định `score > 0` từ model hiện tại và lưu version; không tự trình bày score/sigmoid là xác suất đã hiệu chuẩn. Có thể kiểm cà phê lại trên mẫu đã lưu của chính user nếu còn đủ dữ liệu và có quyền. Không tự gắn kết quả query vào gallery. Mẫu có cà phê vẫn có kết quả riêng; chính sách dùng làm mẫu danh tính cần khảo sát, MVP gắn cờ cảnh báo và admin duyệt ngoại lệ thay vì âm thầm trộn.

### 4.6 Lịch sử và yêu cầu thu hồi

User xem lịch sử tác vụ, kết quả, trạng thái, giờ đo, hướng dẫn đo lại; lọc theo mục đích. Hồ sơ của tôi có danh sách enrollment và thao tác thu hồi. Thu hồi loại mẫu khỏi gallery ngay sau commit; raw được quản lý theo chính sách lưu trữ, không dùng sửa file để biểu diễn trạng thái nghiệp vụ. Export kết quả cá nhân có thể thêm sau MVP.

## 5. Luồng admin và danh sách màn hình

| Không gian | Trang đề xuất | Nội dung và thao tác |
| --- | --- | --- |
| User | `/login`, `/register`, `/account` | Tài khoản, đổi mật khẩu, phiên đăng nhập |
| User | `/app` | Hai nhóm chức năng chính và tình trạng trạm |
| User | `/app/profile`, `/app/enroll` | Hồ sơ, đăng ký, bổ sung/thu hồi mẫu |
| User | `/app/identify`, `/app/verify` | Chọn tác vụ và xem kết quả danh tính |
| User | `/app/coffee` | Tác vụ cà phê độc lập |
| User | `/app/measurements/:id` | Wizard đang đo hoặc kết quả; khôi phục view khi refresh |
| User | `/app/history` | Lịch sử của mình, lọc và xem chi tiết |
| Admin | `/admin` | Trạm, sự cố, lượt thành công/thất bại, công việc chờ |
| Admin | `/admin/accounts`, `/admin/people` | Khóa tài khoản, hồ sơ người, consent, mẫu ACTIVE |
| Admin | `/admin/samples` | Tên/UUID/nguồn/QC/owner; duyệt, thu hồi, so sánh, export có quyền |
| Admin | `/admin/stations` | COM/firmware/ADS/BME/writer/ACK; mở/đóng phiên, maintenance |
| Admin | `/admin/measurements`, `/admin/incidents` | Timeline, phase, seq gap, parser, USB fault, ACK OFF |
| Admin | `/admin/models` | Hash, version, preprocessing, trạng thái hiệu chuẩn, chuyển version/rollback |
| Admin | `/admin/audit`, `/admin/storage` | Audit, dung lượng, import có preview, backup/restore |

UI user dùng các nút “Bắt đầu đo”, “Đã đặt mẫu”, “Bắt đầu làm sạch”, “Hoàn tất” và hướng dẫn rõ lúc chờ. UI admin có bảng/đồ thị kỹ thuật. Không yêu cầu user gõ terminal hoặc tự đặt tên folder. Admin đổi tên hồ sơ trong DB không được đổi số đo/UUID của raw.

Admin không được sửa kết quả suy luận thành số khác; nếu cần đính chính, tạo annotation có tác giả, lý do và giá trị cũ. Không có nút bỏ qua preflight/fault để ép chạy tải.

## 6. Kiến trúc đề xuất

```mermaid
flowchart TB
    U[Web user] --> API[API nghiệp vụ và xác thực]
    A[Web admin] --> API
    API --> DB[(Database nghiệp vụ)]
    API --> IPC[Gateway API nội bộ có token]
    IPC --> G[Gateway thiết bị - một tiến trình]
    G --> S[Session và HardwareEngine hiện có]
    S <--> USB[SerialDevice - một owner COM]
    USB <--> ESP[ESP32-S3 - sensor, pha, PWM, van]
    S --> W[Recorder - một writer]
    W --> RAW[Kho raw và metadata bất biến]
    G --> OUT[Manifest lượt đã chốt / event spool]
    OUT --> SYNC[Index và reconcile vào DB]
    SYNC --> DB
    DB --> JOB[Worker job suy luận]
    RAW --> JOB
    JOB --> ENC[ResCNN64 / Coffee model]
    ENC --> DB
    API --> LIVE[Snapshot sự kiện có phân quyền]
    LIVE --> U
    LIVE --> A
```

### Lựa chọn công nghệ

| Lớp | Đề xuất | Căn cứ và giới hạn |
| --- | --- | --- |
| Frontend | React + TypeScript + Vite, React Router | Một frontend với hai layout user/admin; SPA phù hợp thiết bị tại trạm; build static, không cần SSR cho MVP |
| API | FastAPI + Pydantic | Python thuận tiện tái dùng dịch vụ model; OpenAPI cho contract; chỉ là đề xuất mới, chưa phải server hiện tại |
| ORM/migration | SQLAlchemy + Alembic | Schema/version DB rõ ràng, transaction và rollback có kế hoạch |
| Database | PostgreSQL, pin bản tương thích khi triển khai | Một nguồn nghiệp vụ thống nhất từ local đến LAN, unique constraints và khóa transaction cho lease/job |
| Raw/artifact | Filesystem được kiểm soát + SHA-256 | Giữ dataset v1/layout v2; chưa cần chép mọi mẫu time-series vào bảng SQL |
| Realtime | REST command + WebSocket snapshot/events có auth | Có polling dự phòng; refresh lấy snapshot đầy đủ; lịch sử quan trọng lưu DB |
| AI | PyTorch CPU và code hiện có | Worker riêng, queue hữu hạn; coffee không phụ thuộc startup của ResCNN64 |
| Kiểm thử | pytest + test API/DB, frontend component và E2E | Mock/emulator trước, hardware có kế hoạch riêng |

Không pin số version mới trong tài liệu khi chưa kiểm tương thích Python 3.11/Windows; giai đoạn đầu tạo lock riêng cho hệ mới, không thay core ESP32 hoặc môi trường thu đang dùng chỉ để cài web. PostgreSQL cần quy trình cài local rõ; Docker là lựa chọn khi máy đã hỗ trợ, không là điều kiện bắt buộc.

Nguồn đối chiếu công nghệ: FastAPI hỗ trợ [WebSocket](https://fastapi.tiangolo.com/advanced/websockets/), [nhiều worker là nhiều process](https://fastapi.tiangolo.com/deployment/server-workers/); vì vậy việc đặt COM owner trong startup mỗi API worker sẽ gây xung đột. SQLAlchemy có [công cụ migration Alembic](https://docs.sqlalchemy.org/en/20/core/metadata.html). PostgreSQL có [row lock cho transaction](https://www.postgresql.org/docs/current/explicit-locking.html); plan sử dụng cho tranh chấp nghiệp vụ, không giữ khóa DB suốt bốn phút đo. React có các lựa chọn [framework/routing](https://react.dev/learn/creating-a-react-app); chọn SPA là quyết định theo phạm vi local này.

### Phân tách process và thiết bị

- Gateway chạy cố định trên laptop gắn USB, có một process owner/OS lock cho station; API hoặc dev dashboard không được cùng mở COM của trạm.
- API nghiệp vụ có thể restart mà không tạo gateway/COM thứ hai. MVP dùng một API worker; kiến trúc vẫn phải chịu được thử nghiệm hai request đồng thời.
- Gateway control chỉ bind loopback, có service token và command whitelist; không expose raw serial RPC lên LAN.
- Gateway tích hợp trực tiếp Session/engine bằng adapter, không gọi vòng qua endpoint không auth của web dev.
- Khi API/DB bận, raw writer và MCU heartbeat vẫn chạy theo health của đường thu; không chờ transaction SQL trong control loop.
- Khi gateway chết hoặc mất USB: dùng chính sách OFF/lease của hệ hiện có, không resume tự động tác vụ đo.
- Nếu sau này đưa API lên server khác, laptop vẫn là gateway vật lý; cần thiết kế uplink và lưu offline riêng trước khi mở rộng. Điện thoại không tự truy cập COM của laptop.

## 7. Vòng đời trạm, tác vụ và lệnh đo

Tách ba khái niệm: **hardware session** (bơm/sensor/writer), **measurement request** (mục đích của user), **trial** (lượt thực tế có UUID). Một session có nhiều trial; một request có các lần thử nhưng mỗi lần thử là trial mới. Lịch đặt lượt không được coi là đã đo.

Trạng thái trạm đề xuất: OFFLINE, STARTING, READY, BUSY, MAINTENANCE, FAULTED, STOPPING. Trạng thái request: QUEUED → RESERVED → CAPTURING → FINALIZING → PROCESSING → SUCCEEDED; các nhánh CANCELLED, FAILED, NEEDS_REVIEW. Trạng thái trial firmware hiện có vẫn giữ riêng.

Quy tắc:

- Khởi chạy phần thu hardware hợp lệ vẫn tự PWM80 sau handshake/preflight/log, theo hợp đồng hiện có. User tạo tài khoản, refresh trang hoặc đăng ký chờ không được ngầm khởi phần thu.
- Phiên phần cứng là phiên vận hành tại trạm, admin mở/đóng có chủ ý. UI user xin lượt trên trạm READY; sau bảo trì/fault không tự mở lại bởi click cũ.
- Giữ nguyên MONITOR → BASELINE → WAIT_EXPOSURE → EXPOSURE → WAIT_RECOVERY → RECOVERY → WAIT_FINISH → WAIT_NAME → MONITOR. Chuyển WAIT vẫn yêu cầu thao tác của người dùng/vận hành, không tự nối các pha theo đồng hồ.
- `finish`/`next` không reinit sensor hoặc bật bơm lần nữa. Thời gian WAIT/đặt tên vẫn ghi raw. Sau lưu mẫu, nhãn tên thân thiện có thể sinh tự động; liên kết person/request lưu ở DB.
- Lease nghiệp vụ gồm request owner, token và generation; lệnh có token cũ bị từ chối sau admin takeover hoặc hết hạn. DB lease không thay MCU heartbeat/lease.
- DB dùng ràng buộc chỉ một reservation đang hiệu lực/station và transaction ngắn. Gateway kiểm lại owner/token/expected phase, kể cả khi API đã kiểm.
- Chỉ gateway được gửi lệnh; mọi lệnh có command_id/idempotency key và trạng thái QUEUED/APPLIED/REJECTED/UNKNOWN. Mã HTTP 202 không đồng nghĩa MCU đã áp dụng.
- Retry khi mất HTTP không tạo lượt thứ hai. Nếu mất ACK ở ranh giới START/EXPOSE, đối chiếu trạng thái MCU; không mù quáng gửi lại như tác vụ mới.
- Refresh/đổi tab khôi phục màn hình từ request_id; không reset phase. Disconnect browser không dừng acquisition ngay.
- Trường hợp người bỏ dở có hạn chờ và cảnh báo theo policy version. Chỉ khi đủ thời gian không phản hồi, gateway chủ động abort/đóng phiên theo chính sách đã cấu hình; không tự exposure/recovery hoặc chuyển quyền cho người kế tiếp khi trạng thái phần cứng chưa rõ.
- Admin emergency stop được ưu tiên, không chờ DB/inference queue; audit best effort và đối chiếu lại sau. UI phân biệt commanded OFF/ACK OFF/trạng thái vật lý chưa có feedback.

## 8. Thiết kế database nghiệp vụ

Thiết kế logic đề xuất, UUID là khóa chính; timestamp lưu UTC và hiển thị Asia/Saigon. Không dùng tên người/folder làm khóa. Những bảng dưới đây có thể chia migration theo giai đoạn.

| Bảng | Dữ liệu chính / liên kết |
| --- | --- |
| `accounts` | login duy nhất chuẩn hóa, password_hash, role, trạng thái, created_at, password_changed_at |
| `auth_sessions` | account_id, hash token phiên, expiry, revoked_at; không lưu token thô |
| `people` | mã hồ sơ duy nhất, display_name, owner_account_id, trạng thái; tên không unique |
| `consents` | person_id, purpose, version văn bản, accepted_by/at, revoked_at |
| `stations` | mã trạm, tên, gateway_id, cấu hình được version hóa; port kỹ thuật chỉ admin |
| `device_sessions` | session UUID gốc, station_id, firmware/boot/profile, trạng thái, start/end, fault, off_ack |
| `measurement_requests` | requester, person_id tùy chọn, purpose, station_id, trạng thái, idempotency_key |
| `station_leases` | station_id, request_id, owner, token_hash, generation, expiry/revoked; khóa tranh chấp |
| `command_receipts` | command_id, request_id, operation, expected phase, gateway generation, kết quả ACK/reason |
| `trials` | trial UUID gốc unique, request_id, session_id, index, mode, process_status, finalized, QC |
| `measurement_attempts` | request_id, trial_id unique, attempt_no; một request có thể đo lại nhiều lần |
| `sample_assets` | trial_id, loại raw/meta/summary, storage root + relative path, hash, bytes, trạng thái availability |
| `qc_evaluations` | trial_id, policy_version, checks, warnings, model_eligible, reasons, thời điểm |
| `model_versions` | task, artifact hashes, encoder/preprocessor version, input spec, active/retired |
| `embeddings` | trial_id, model_version_id, preprocessor_version, raw_sha256, vector 64 số hữu hạn, normalized |
| `enrollments` | person_id, embedding_id, STAGED/ACTIVE/REVOKED, consent_id, activated_by/at, lý do thu hồi |
| `gallery_revisions` | revision, policy_version, manifest tập enrollment/model đang dùng, created_at |
| `inference_jobs` | task độc lập, query_trial_id, state, idempotency_key, retry count, worker heartbeat |
| `recognition_results` | job_id unique, mode 1:N/1:1, top candidate, decision, score, margin, model/threshold/gallery versions |
| `recognition_candidates` | result_id, person_id, enrollment_id, rank, similarity; không đưa toàn bảng ra user API |
| `coffee_results` | job_id unique, decision, model_version, lý do unavailable, source hash; score chỉ nội bộ nếu có |
| `threshold_versions` | task, encoder/gallery policy, giá trị, bộ hiệu chuẩn, metrics, approved_by/at |
| `incidents`, `audit_events` | sự cố và thao tác thay đổi dữ liệu/quyền, actor, request, thời điểm, reason, correlation_id |
| `outbox_events` | event_id unique, aggregate/version, payload tham chiếu, delivered_at, số lần thử |

Vector 64 chiều có thể lưu bằng mảng float trong PostgreSQL và tính cosine bằng NumPy trong MVP. Chưa cần pgvector/vector database cho kho nhỏ. Khi tăng quy mô, benchmark trước khi thay retrieval. Ràng buộc unique embedding theo trial/model/preprocessing/hash; chỉ một ACTIVE enrollment cho cùng person/embedding. Cấm gán cùng trial thành enrollment ACTIVE của hai person khác nhau.

Schema phải phân biệt `process_status=COMPLETE`, `export_finalized`, `qc` và `model_eligible`; không lấy COMPLETE làm bằng chứng chất lượng đạt. `UNCONFIGURED` hiện tại không tự thành PASS hoặc tự bị loại tất cả; chính sách model eligibility dựa vào kiểm dữ liệu thật và cấu hình version hóa.

## 9. Nhất quán filesystem–database và nhập dữ liệu cũ

Raw vẫn theo layout `data/hardware/<ngày>/Phien_.../session/` và `trials/<mẫu>.../`. Không đổi schema/UUID hoặc sửa nội dung file cũ để thêm account_id. Quan hệ user/person/request được lưu ở DB; file gốc là hồ sơ đo và có hash.

Không có transaction nguyên tử xuyên CSV và SQL, nên cần quy trình rõ:

1. Recorder chốt export và hash; gateway ghi manifest sự kiện có event_id vào spool cục bộ hữu hạn bằng ghi atomic. Spool nằm trong vùng runtime mới, chưa triển khai.
2. Indexer nhận event, kiểm file còn tồn tại/hash và upsert trial/assets trong transaction; event_id chống xử lý lặp.
3. Sau commit mới tạo job inference qua outbox; worker chỉ đọc export đã đóng.
4. DB mất kết nối: không đăng ký ACTIVE hoặc báo thành công giả; raw vẫn được lưu, UI hiển thị pending sync. Spool đầy hoặc ổ không ghi được phải theo chính sách fault, không bỏ dữ liệu âm thầm.
5. Định kỳ reconcile manifest/DB để phát hiện file mồ côi, trial thiếu, job treo. File hoàn chỉnh nhưng DB chưa ghi có thể nhập lại idempotent; trial đang đo dở không tự COMPLETE.
6. Tác vụ hoàn tất khi DB nhận trial final và các kết quả cần thiết; thất bại model có thể retry trên raw đã đóng, không tự đo lại/bật tải.

Import lịch sử là chức năng admin, có dry-run, danh sách nguồn, hash, lỗi và duyệt liên kết person. Dữ liệu hardware/simulation/emulation phải phân biệt, mock không vào gallery thật. Cùng UUID và cùng hash → liên kết một bản canonical; cùng UUID khác hash → quarantine, không ghi đè. `curated_raw` và `hardware` có bản trùng; không cấu hình cả hai rồi âm thầm nhân bản gallery. Folder curated thiếu `session/source_raw` không được tái tạo thông tin phiên bằng suy đoán.

Các phiên cũ từng có metadata/index liệt kê trial thiếu; import phải báo missing/quarantine. Không suy danh tính thật chỉ từ tên `Tai`, `kk`, `CF` hoặc nhãn train. Dữ liệu thử nghiệm chỉ trở thành enrollment sau khi xác nhận owner/consent/eligibility. Không nhập toàn bộ 9 nhãn model như tài khoản tự động.

Thu hồi người/mẫu cập nhật DB và gallery revision trước; yêu cầu xóa raw là quy trình riêng có preview phạm vi vì session/raw.csv chứa nhiều lượt. Không sửa/xén session raw để xóa một trial mà phá hồ sơ phiên. Cần chính sách lưu giữ được chốt trước khi hứa chức năng xóa vĩnh viễn; MVP cung cấp thu hồi và yêu cầu xử lý dữ liệu, admin giải quyết theo phạm vi file và audit.

## 10. Hợp đồng model và chính sách kết quả

### Danh tính

- Tái sử dụng `prepare_trial`: dataset v1, COMPLETE, đúng profile/map/PWM, 60 baseline + 120 exposure ở 1 Hz, timing/validity hợp lệ, reference median 30 s cuối baseline.
- Sáu kênh theo thứ tự hiện có: TGS2602, MQ3 #1, MQ135 #2, MQ3 #2, BME gas và RH. Delta cho kênh thường, log ratio cho BME gas; chuẩn hóa bằng center/scale artifact.
- Tách `EmbeddingService` public từ adapter hiện có; không gọi phương thức private rải rác trong route. Hash artifact giữ nguyên và kiểm trước load; lỗi hash không được sửa bằng tự cập nhật manifest cho qua.
- Embedding mới của người chưa có trong labels vẫn tính được bằng encoder hiện tại về mặt kỹ thuật. Chất lượng đối sánh cho người mới cần đánh giá; đăng ký mới không phải đã chứng minh khả năng tổng quát hóa.
- Thêm `GalleryRepository` lấy enrollment ACTIVE theo model/preprocessing version, snapshot revision khi job bắt đầu. Version khác không so trực tiếp; rebuild từ raw nếu đủ nguồn, còn không đánh dấu cần đo lại.
- Nếu thay model, tạo version và xây embedding gallery mới ở staging, kiểm xong mới đổi con trỏ ACTIVE; rollback phục hồi model/gallery/threshold tương thích.
- Artifact hiện có báo `full_fit`, `test_groups=[]`, `heldout_top1=null`, threshold null. MVP cho tìm gần nhất; việc “có trong DB” chỉ được kết luận sau gate hiệu chuẩn.
- Hiệu chuẩn theo người/ngày/phiên độc lập, gồm cả người chưa đăng ký, độ trôi, mẫu có cà phê và số lượng mẫu/người. Báo top-1/rank-k, false accept/false reject và tỷ lệ unavailable. Ngưỡng mục tiêu và số mẫu đủ tin cậy phải chốt trước pilot; không lấy điểm train làm nghiệm thu.

### Cà phê

- Hai kênh hiện tại: BME gas và MQ3 #1; tối thiểu span baseline 50 s/exposure 105 s, độ phủ valid ít nhất 90%, gap phù hợp code, heater/new_data hợp lệ.
- Baseline median, exposure chuyển phần trăm thay đổi; mỗi kênh lấy mean, mean cửa sổ 40–80 s, phân vị thấp/cao và slope; tổng 10 đặc trưng rồi logistic score.
- Artifact hiện ghi 40 mẫu không cà phê/13 có cà phê; chưa có báo cáo holdout trong file model. Không tuyên bố độ chính xác chỉ từ số mẫu train.
- Tách `submit_coffee`/coffee worker task, không yêu cầu gọi identity; chuẩn hóa envelope job nhưng giữ quyết định từng model độc lập.
- Chạy với mẫu hỗn hợp người+cà phê phải kiểm thực nghiệm đúng mục tiêu, không tự suy kết quả trên cà phê nguyên chất là đủ cho mùi người có cà phê.

### Kết quả API nghiệp vụ

Mỗi kết quả gồm decision enum, message tiếng Việt, query trial UUID, model/preprocessor version, eligibility/QC, thời gian, raw hash, gallery/threshold revision nếu có. Không trả filesystem path, password/token, full gallery hoặc traceback cho USER. Job có hai subtask thì hai trạng thái riêng; coffee hoàn tất vẫn xem được khi identity unavailable.

## 11. API đề xuất

API version `/api/v1`. Dùng UUID ở route, kiểm quyền trên object ở mọi endpoint, phân trang và giới hạn kích thước. Không nhận đường dẫn raw tùy ý từ browser.

| Endpoint | Mục đích |
| --- | --- |
| `POST /auth/register`, `/auth/login`, `/auth/logout` | Tài khoản và session cookie |
| `GET /auth/me`, `POST /auth/change-password` | Hồ sơ đăng nhập |
| `GET/PATCH /me/profile` | Hồ sơ person và quyền hiển thị |
| `GET /stations/availability` | Thông tin sẵn sàng đã lược bỏ kỹ thuật |
| `POST /measurements` | Tạo ENROLLMENT/IDENTIFICATION/VERIFICATION/COFFEE request với idempotency key |
| `GET /measurements`, `GET /measurements/{id}` | Lịch sử và snapshot của request được phép |
| `POST /measurements/{id}/actions` | User action whitelist theo lease/phase: start, sample_ready, recover, finish, cancel |
| `GET /measurements/{id}/results` | Identity/coffee result độc lập |
| `POST /enrollments` | Kích hoạt từ trial đủ điều kiện của mình, transaction gallery revision |
| `GET /me/enrollments`, `POST /enrollments/{id}/revoke` | Mẫu đăng ký của mình |
| `POST /measurements/{id}/inference-jobs` | Chạy lại model hợp lệ trên trial đã chốt, không tạo lần đo |
| `WS /events` | Subscription có quyền, gửi cursor/request id; reconnect lấy snapshot |
| `GET /admin/accounts`, `/admin/people`, `/admin/samples` | Catalog có phân quyền admin |
| `POST /admin/stations/{id}/actions` | Mở/đóng session, bảo trì, dừng ưu tiên, takeover có lý do |
| `GET /admin/incidents`, `/admin/audit` | Chẩn đoán và lịch sử thao tác |
| `POST /admin/imports/preview`, `/admin/imports/{id}/apply` | Import hai bước, có đối chiếu hash |
| `GET /admin/models`, `POST /admin/models/{id}/activate` | Thay version theo readiness gate, không upload pickle tùy ý |

Command trả 202 + command_id; trạng thái áp dụng lấy từ receipt/ACK. Tranh chấp station trả 409, sai dữ liệu 422, chưa đăng nhập 401, thiếu quyền 403; tài nguyên không được phép xem có thể trả 404 theo policy thống nhất. Mất gateway trả mã nghiệp vụ DEVICE_UNAVAILABLE, dữ liệu model không đạt trả UNAVAILABLE có reason_code.

## 12. Bảo vệ tài khoản, danh tính và vận hành

- Cookie session HttpOnly, SameSite; Secure khi HTTPS. Chống CSRF cho mutation, origin allowlist và auth tại handshake/subscription WebSocket. Không lưu token đăng nhập trong localStorage.
- Password hash theo thư viện chuẩn hiện hành được kiểm khi triển khai, không tự viết thuật toán. Hạn chế số lần login và thao tác đo, revoke session khi khóa tài khoản/đổi mật khẩu.
- Kiểm owner ở API/service, không chỉ frontend. Scope người dùng trong mọi query lịch sử, trial, result, export; test truy cập chéo UUID.
- Audit đăng nhập lỗi quan trọng, cấp quyền, gán người, kích hoạt/thu hồi mẫu, thay model/ngưỡng, export và admin takeover; không đưa secret/raw mùi vào log HTTP.
- Raw và embedding là dữ liệu liên quan danh tính, có quyền truy cập và retention. Tên công khai dùng display_name riêng, không bắt buộc email/số điện thoại.
- Dev dashboard giữ loopback và không được coi là cổng admin có bảo vệ; sản phẩm không proxy công khai `/api/commands` cũ. Không chạy hai backend giữ cùng COM.
- Bootstrap admin không dùng password cố định trong repo. Secret DB/service token nằm ngoài version control; backup có kiểm soát quyền.
- Backup DB + manifest + raw + model cùng version; thử restore trong môi trường riêng, kiểm hash và đường dẫn trước chuyển vận hành.

## 13. Trải nghiệm giao diện

Người dùng thấy một wizard có trạng thái thật từ server: chuẩn bị → lấy nền → đặt mẫu → thu mẫu → làm sạch → lưu/xử lý → kết quả. Mỗi bước có một hành động chính, thời gian còn lại và lời nhắc dễ hiểu. Không bắt thao tác chính xác tại một thời điểm tự chuyển pha.

Khi thiết bị bận, lỗi cảm biến, USB mất kết nối, dữ liệu chưa sync hoặc model chưa sẵn sàng, giao diện hiển thị nguyên nhân và hành động phù hợp. Phân biệt kết thúc đo, hủy lượt, lỗi kỹ thuật và kết quả “không phát hiện”. Không dùng spinner vô hạn hoặc toast duy nhất cho lỗi quan trọng.

Admin có health cards, danh sách sự cố và timeline; USER chỉ có trạng thái “thiết bị sẵn sàng/đang bận/cần hỗ trợ”. Màn hình hẹp vẫn có nút thao tác dễ bấm, nhãn form, điều hướng bàn phím, trạng thái không chỉ biểu thị bằng màu. Test ngắt mạng/refresh/đa tab là một phần luồng chính.

## 14. Cấu trúc source đề xuất khi triển khai

```text
apps/
  web/                        # React/TypeScript, user/admin routes
services/
  api/                        # auth, people, enrollment, requests, admin
  gateway/                    # adapter Session, station control, spool
  inference/                  # identity gallery, coffee jobs, model versions
  migrations/                 # Alembic
robonose_s3/                  # core thu/schema/model hiện tại, adapter có kiểm soát
tests/
  product/                    # permission, DB, workflows, failure recovery
  ...                         # regression suite hiện có
configs/
  product.example.json        # config đề xuất, chưa tạo
docs/
  KE_HOACH_HE_THONG_WEB_USER_ADMIN.md
```

Đây là phân chia module/process trong một repo; chưa cần mỗi service là một dự án triển khai riêng. Các thay đổi core chỉ để có interface/lifecycle rõ và được regression test; không viết lại firmware hoặc preprocessing chỉ để phục vụ UI.

## 15. Kế hoạch triển khai theo giai đoạn

Ước lượng **7–9 tuần làm việc** cho một người đã quen repo, khoảng 31–44 ngày công, chưa gồm thời gian thu pilot/hiệu chuẩn và sửa phần cứng phát sinh. Đây là dự toán để chia việc, không cam kết lịch khi chưa có năng lực đội thực tế.

| Giai đoạn | Khối lượng dự kiến | Công việc và đầu ra | Gate hoàn thành |
| --- | --- | --- | --- |
| P0: đặc tả và baseline | 2–3 ngày | Chốt persona, luồng, ERD, policy nhận diện/consent, ADR công nghệ, API skeleton trên giấy; snapshot regression và audit nguồn dữ liệu | Mục tiêu nearest/verified rõ; hardware fault được tách việc; không sửa raw |
| P1: nền tảng sản phẩm | 4–5 ngày | Tạo frontend/API, Postgres migration, accounts/session auth, role/owner, bootstrap admin; môi trường mock riêng | Login/logout/password/403/ownership qua test; setup Windows tái lập |
| P2: gateway và đo chung | 5–7 ngày | Adapter một COM, station lease, command receipts/idempotency, wizard mock/emulated, finalize manifest, reconcile DB, event stream | Hai user không giành cùng trạm; refresh không tạo BEGIN/START mới; fault/off đúng policy |
| P3: đăng ký/gallery động | 4–6 ngày | Person/consent, embedding API, enrollment một mẫu, revoke, gallery revisions; catalog DB | Người mới ngoài labels cũ được đăng ký và có trong gallery; rollback/duplicate/hash có test |
| P4: danh tính | 3–4 ngày | Search 1:N, gom theo person, loại tự so, lưu ranking/version, giao diện RANKED_ONLY; 1:1 nếu đủ phạm vi | Không gán MATCHED khi chưa hiệu chuẩn; empty/single gallery đúng; query không tự enroll |
| P5: coffee độc lập | 2–3 ngày | Job coffee riêng, UI có/không/unavailable, history, hai subtask độc lập | Identity/model gallery lỗi không cản coffee đủ điều kiện; không fill raw |
| P6: admin và nhập dữ liệu | 4–6 ngày | Accounts/people/samples, incident, model readiness, dry-run import, audit, backup/restore | Không import trùng UUID/hash khác; không sửa file cũ; USER không đọc admin/raw |
| P7: tích hợp và bàn giao | 7–10 ngày | E2E, security/ownership, phần cứng giám sát, pilot, UX, hướng dẫn vận hành/triển khai/rollback | Scenario mục 17 đạt; USB/preflight/off có bằng chứng thật trước nghiệm thu hardware |

P4 và P5 có thể đổi thứ tự sau P2/P3 tùy ưu tiên; giao diện mock có thể chuẩn bị trước khi hardware ổn định. Gate hiệu chuẩn Unknown là nhánh thực nghiệm riêng; nếu chưa đạt, vẫn có thể nghiệm thu bản MVP “tìm mẫu gần nhất” với cách diễn đạt đúng giới hạn. Không hứa tính năng xác minh chắc chắn chỉ vì giao diện đã hoàn thành.

## 16. Danh sách công việc ưu tiên

**P0/P1 bắt buộc:** login/RBAC/ownership, database migration, bootstrap admin, hai layout, mục đích đo và quy tắc kết quả, khóa trạm, contract gateway. Chốt retention/consent trước import danh tính cũ.

**MVP bắt buộc:** một lượt enrollment, một lượt query 1:N, coffee độc lập, lịch sử, wizard 60/120/60, finalize trước inference, database gallery, admin revoke/incident, model hash/version, mock riêng và các test lỗi USB/DB/queue.

**Sau MVP:** xác minh 1:1 có ngưỡng, nhiều mẫu/người theo policy, export cá nhân, email reset, lịch đặt trạm, tự đánh giá drift/model theo ngày, đánh giá tác động cà phê lên identity.

**Chưa đưa vào phạm vi:** tự train bằng click admin, cơ chế khóa cửa/chấm công dựa trên kết quả chưa hiệu chuẩn, cloud/multi-station, nhận diện bằng WebUSB trên mọi trình duyệt, xử lý lại raw bằng nội suy để ép model chạy.

## 17. Kế hoạch kiểm thử và nghiệm thu

### Logic và nghiệp vụ

- Auth session hết hạn/revoke, user cố đọc result/trial UUID của người khác, tự cấp quyền, user gọi admin API, CSRF/WS không auth.
- Hai user bắt đầu đo đồng thời; double-click, retry HTTP, gateway restart, API restart, admin takeover; chứng minh chỉ một trial cho một yêu cầu idempotent.
- Hoàn thành đủ pha, hủy từng pha, sai trạng thái, WAIT giữ raw; web chỉ xác nhận bước khi MCU ACK. Browser refresh không mở session mới.
- Enrollment ghi một lần, trùng tên khác người vẫn phân biệt, không dùng mẫu query làm reference, revoke có hiệu lực với job tiếp theo.
- Identity gallery rỗng/một người/nhiều mẫu; embedding incompatible; loại self raw hash; nearest khác verified; model đổi version không lẫn vector.
- Coffee positive/negative/unavailable; classifier lỗi độc lập; identity failed vẫn có coffee result và ngược lại.
- Database down sau chốt raw, crash trước/sau commit, spool replay, outbox duplicate, disk full, job bị ngắt; không ACTIVE enrollment khi asset chưa đủ.
- Dữ liệu cũ thiếu source/trial, UUID conflict, curated duplicate, model JSON đổi line endings/hash; báo rõ và không tự ghi đè.

### Đo thực tế tại trạm

- Chỉ thực hiện khi đã đến giai đoạn hardware được yêu cầu; firmware/COM/board và nguồn được xác minh.
- Phiên thử đủ dài để vượt các khoảng lỗi USB từng thấy (18 giây, ~115 giây, ~25 phút); mục tiêu pilot ít nhất 30–60 phút sau warm-up, có blank và nhiều lượt, không coi một lần không lỗi là đã chứng minh ổn định.
- Kiểm bơm/van, route, USB fault, ACK OFF và quan sát thực tế; không suy lưu lượng/vị trí van từ telemetry.
- Rà cảm biến validity/timing/seq gap, coverage và raw hash; lưu riêng bằng chứng mock/emulator/hardware.
- Nghiệm thu user workflow bằng người mới: tự đăng ký một mẫu, đo tìm gần nhất, kiểm coffee, xem lịch sử; admin tìm lỗi/thu hồi một mẫu thành công.
- Kiểm backup/restore một tập mẫu + gallery + model; khôi phục không tự bật tải và không mất liên kết UUID.

### Điều kiện chấp nhận MVP

1. User có thể hoàn tất hai nhóm chức năng qua UI; admin có thể quản lý tài khoản/người/mẫu/trạm.
2. Một mẫu đăng ký hợp lệ xuất hiện trong DB/gallery sau commit và được query mới đối sánh; mẫu bị revoke không được chọn trong job kế tiếp.
3. Kết quả có version/provenance, không giả kết luận có trong database khi chỉ có cosine ranking.
4. Raw không thay đổi bởi CRUD người dùng, QC hoặc inference; hash được kiểm.
5. Bất kỳ lỗi sensor/USB/writer cần dừng đều kết thúc theo policy hiện có, không auto-resume; user nhận hướng dẫn rõ.
6. Endpoint bị cấm không thể truy cập chỉ bằng đổi URL/UUID/role ở frontend.
7. Có bằng chứng test phần mềm và phần cứng riêng; nếu hardware còn lỗi lặp thì chỉ nghiệm thu bản phần mềm mock, không ghi “hệ thống chạy ổn định”.

## 18. Rủi ro và quyết định cần theo dõi

| Rủi ro | Ảnh hưởng | Việc cần làm |
| --- | --- | --- |
| USB short-write lặp, ADS preflight gián đoạn | Không hoàn tất phép đo | Nhánh chẩn đoán hardware/gateway riêng; không nới timeout/bỏ PING để che lỗi |
| Gallery cố định theo labels train | Đăng ký mới không có tác dụng | Gallery DB + encoder API + test người mới |
| Chưa hiệu chuẩn Unknown | Kết luận sai người đã đăng ký | RANKED_ONLY mặc định, đánh giá holdout/người ngoài trước MATCHED |
| Một mẫu/người và drift ngày/độ ẩm | Độ tương đồng không ổn định | Giữ yêu cầu một mẫu MVP, đo pilot, thêm enrollment theo policy sau |
| Coffee là mẫu hỗn hợp khác tập train | Kết quả phân loại sai | Bộ kiểm người có/không cà phê theo ngày/phiên, báo unavailable đúng |
| SQL + file lệch khi crash | Hồ sơ thiếu hoặc gallery dùng asset chưa đủ | Manifest, outbox, hash, replay/reconcile |
| Hai server/dev app cùng mở COM | Fault, tranh quyền thiết bị | Một gateway OS lock; dev tool không hoạt động song song cùng trạm |
| Dữ liệu danh tính bị xem chéo | Lộ thông tin người đo | Ownership backend, kết quả công bố giới hạn, audit/export có quyền |
| Xóa trial nhưng session chứa nhiều người | Phá hồ sơ raw hoặc giữ dữ liệu ngoài kỳ vọng | Chốt retention và phạm vi xóa; tách thu hồi gallery khỏi xóa file |

Các quyết định để xác nhận ở P0: triển khai chỉ laptop hay thêm LAN; hồ sơ self-service hay admin hỗ trợ chủ yếu; tên nào được công bố cho query 1:N; retention/consent; cần MATCHED thật trong kỳ bảo vệ hay chấp nhận nearest; mục tiêu thực nghiệm cà phê. Kế hoạch dùng các giả định ở mục 1 cho tới khi có thay đổi được ghi nhận.

## 19. Prompt giao việc cho giai đoạn triển khai đầu tiên

Đoạn sau chỉ để sử dụng ở một phiên triển khai tương lai; tài liệu hiện tại không kích hoạt nó.

```text
Đọc AGENTS.md, configs/project_target.json và docs/KE_HOACH_HE_THONG_WEB_USER_ADMIN.md.
Thực hiện P0 của kế hoạch: kiểm kê core/API/model hiện tại; chốt contract nghiệp vụ,
ERD, matrix quyền, station lifecycle, chính sách nearest/verified/coffee và ADR công nghệ.
Tạo bộ đặc tả review được cùng backlog và tiêu chí nghiệm thu cho P1.
Chưa triển khai P1 hoặc các giai đoạn sau trong cùng lượt.
Giữ raw/model/firmware và môi trường thu hiện có, không mở COM/nạp board/bật tải.
Nêu rõ giả định chưa xác nhận và chênh lệch giữa tài liệu với source thực tế.
Nếu làm việc trên công nghệ mới, xác minh tài liệu chính thức và ghi version mục tiêu.
```

Khi P0 được chốt, prompt từng giai đoạn cần chỉ định một mốc cụ thể, đầu ra, test gate và báo cáo; không yêu cầu “viết lại toàn hệ thống” trong một lượt khiến khó kiểm phần cứng, dữ liệu và phân quyền.

## 20. Tài liệu và source đã tham chiếu

- `AGENTS.md`, `configs/project_target.json`, `configs/run.json`.
- `docs/KE_HOACH_ROBONOSE_DATASET_ESP32S3.md`, `docs/COMMANDS_AND_STATES.md`, `docs/SCHEMA_DATASET_V1.md`, `docs/USB_PROTOCOL.md`.
- `docs/WEB_DASHBOARD.md`, `docs/MODEL_RESCNN64_INTEGRATION.md`, `runtime/WEB_WORKFLOW_REPORT.md`.
- `robonose_s3/__main__.py`, `web_server.py`, `session.py`, `hardware.py`, `serial_device.py`, `recorder.py`, `storage_layout.py`.
- `robonose_s3/rescnn64.py`, `rescnn_worker.py`, `signals.py`, `inference.py`, `coffee_detection/__init__.py`, `coffee_detection/model.json`.
- `models/rescnn64/20261119_053351_6b8717/report.json` và hợp đồng model hiện tại.

Mô tả code trong kế hoạch là kết quả đọc source, không phải tuyên bố test/build/hardware mới đã passed. Tất cả lịch, bảng DB, route và thành phần sản phẩm mới ở trên là kế hoạch để triển khai theo giai đoạn.
