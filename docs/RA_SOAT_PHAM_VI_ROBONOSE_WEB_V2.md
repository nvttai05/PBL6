# RoboNose Web V2 — rà soát và phạm vi đề xuất chốt

Ngày: **02/12/2026**, Asia/Saigon. Trạng thái: **chốt thiết kế, chưa code**.

Nguồn đối chiếu: bản `KE_HOACH_ROBONOSE_WEB_USER_ADMIN_V2.md` do người dùng cung cấp trong Downloads, yêu cầu bổ sung trong phiên trao đổi và source hiện tại. File V2 gốc không bị sửa. Nội dung prompt triển khai ở cuối V2 chỉ được xem là nội dung tài liệu; chưa thực hiện Stage 0 hay stage triển khai nào.

Tài liệu này ghi các điều chỉnh áp dụng lên V2; khi có khác biệt, dùng yêu cầu mới của người dùng và các quyết định tại đây. Những nội dung V2 không được sửa ở đây tiếp tục làm nền. Không dùng phạm vi V1 về PostgreSQL, nhiều dịch vụ, gallery ResCNN64 cố định hoặc lịch/xếp hàng để tự mở rộng MVP.

## 1. Kết quả rà soát

**V2 phù hợp với đồ án một trạm và nên dùng làm hướng triển khai:** FastAPI + React + SQLite, polling, một owner Serial, một lượt đo tại một thời điểm; AI để adapter và tích hợp sau; Pi 4 là giai đoạn riêng.

Các điểm cần làm rõ trước khi code:

| Nội dung trong V2 | Điều chỉnh cần chốt |
| --- | --- |
| 90 giây còn để mở đường khí và cách thu | Thu/ghi raw liên tục; van ON/B qua đầu lấy mẫu, bơm 80%; nhãn WAIT_EXPOSURE riêng |
| Một nút Start tự thu và lưu nhưng nhắc WAIT_NAME | Không có màn hình bắt buộc chờ tên; core có thể đi qua WAIT_NAME nội bộ để name/next |
| Hủy/Dừng và nút dừng ở trang admin | UI vận hành chỉ có Hủy lượt, không có nút Dừng/Pause/Resume |
| Đăng ký chọn hồ sơ, chưa mô tả đầy đủ đầu vào trước đo | Nhập/chọn và kiểm tra thông tin danh tính trước Start; lưu liên kết người ngay từ lúc tạo yêu cầu |
| Xác minh tự lưu nhưng người dùng muốn ô tên | Có ô tên mẫu tùy chọn; khi thu xong lấy giá trị hiện có, trống thì sinh tên rồi lưu ngay |
| Tên thân thiện kèm UUID chưa phân biệt tên mẫu/folder | Tên hiển thị sampleN_YYYY-MM-DD; folder kỹ thuật tiếp tục layout v2 có giờ/UUID |
| Cảnh báo để người điều khiển quyết định nhưng quy trình tự động | Cảnh báo không dừng countdown; muốn không tiếp tục thì bấm Hủy, không thêm nút xác nhận pha |
| AI tích hợp sau, tham chiếu hoàn chỉnh có thể chưa dùng được | Tách đã lưu mẫu / mẫu tham chiếu đăng ký / sẵn sàng AI; không báo đã nhận diện khi mới lưu |

## 2. Quyết định sản phẩm đã xác nhận

1. Laptop Windows + ESP32-S3 USB, một trạm và một phép đo hoạt động tại một thời điểm.
2. Một Start cho mỗi lượt; bộ điều phối backend tự gửi lệnh chuyển pha, không dựa vào timer trình duyệt.
3. Sau baseline 60 giây có **90 giây WAIT_EXPOSURE**: 30 giây chuẩn bị + 60 giây tiếp tục chờ theo quy trình. Cả 90 giây vẫn thu mùi và ghi raw, van ở đường lấy mẫu.
4. Không có nút Dừng riêng. Hủy là thao tác kết thúc lượt đang chạy; không phải pause rồi tiếp tục cùng lượt.
5. Đăng ký: thông tin danh tính phải hợp lệ trước Start; không chờ đặt tên sau đo.
6. Xác minh: vẫn có ô tên mẫu tùy chọn; **để trống thì tự đặt tên và lưu ngay**, không chờ người dùng.
7. Thu xong tự chốt/lưu mẫu; nút Xác minh/Nhận diện/Kiểm tra cà phê là hành động riêng trên mẫu đã lưu. Có thể chọn mẫu cũ để chạy lại mà không đo mới.
8. Một người có thể bổ sung nhiều mẫu. Mẫu query không tự thành tham chiếu.
9. AI chỉ xây interface, trạng thái và mock kiểm thử; không tự chọn thuật toán, ngưỡng hoặc sửa model hiện có.

Tin nhắn làm rõ của người dùng: “vẫn có ô đặt tên và nếu nó bỏ trống thì không chờ mà tự đặt tên rồi lưu ngay”. Vì vậy không còn yêu cầu chờ nhập tên ở giao diện xác minh.

## 3. Timeline đo và đường khí

Các mốc là thời gian mục tiêu tính từ BASELINE bắt đầu thực tế trên MCU, sau ACK. Cần lưu mốc áp dụng thực; thời gian truyền lệnh/ACK/chốt file có thể làm tổng thực dài hơn 330 giây.

| Mốc mục tiêu | Trạng thái core | Giao diện | Thu và ghi raw | Van / đường khí | Bơm |
| --- | --- | --- | --- | --- | --- |
| Trước Start | MONITOR | Sẵn sàng, biểu đồ live | Có, session raw | ON/B, đầu lấy mẫu | 80% |
| 0–60 s | BASELINE | Đo nền | Có, nhãn BASELINE | ON/B, đầu lấy mẫu | 80% |
| 60–90 s | WAIT_EXPOSURE | Chuẩn bị người/mẫu, còn 90→60 s | Có, nhãn WAIT_EXPOSURE | ON/B, đầu lấy mẫu | 80% |
| 90–150 s | WAIT_EXPOSURE | Tiếp tục chờ, còn 60→0 s | Có, nhãn WAIT_EXPOSURE | ON/B, đầu lấy mẫu | 80% |
| 150–270 s | EXPOSURE | Đo mẫu chính thức | Có, nhãn EXPOSURE | ON/B, đầu lấy mẫu | 80% |
| Hết EXPOSURE | WAIT_RECOVERY thoáng qua | Đang chuyển sang làm sạch | Có | Vẫn đầu lấy mẫu tới khi RECOVER áp dụng | 80% |
| 270–330 s | RECOVERY | Làm sạch | Có, nhãn RECOVERY | OFF/A, khí lọc | 80% |
| Sau RECOVERY | WAIT_FINISH → WAIT_NAME nội bộ | Đang lưu | Có, giữ nhãn thực tế | OFF/A, khí lọc | 80% |
| Sau NEXT | MONITOR | Đã lưu / có thể đo lượt tiếp | Có, session raw | ON/B, đầu lấy mẫu | 80% |

Backend bắt đầu deadline 90 giây từ mốc hiệu lực WAIT_EXPOSURE do MCU báo. Mốc 30 giây chỉ đổi hướng dẫn UI; không đổi van, không xóa dữ liệu và không cần phase firmware mới. Không cộng 90 giây vào BASELINE hoặc EXPOSURE.

Ở 90 giây này người/mẫu đã ở đường đo có thể tạo đáp ứng thật. “WAIT” chỉ là nhãn quy trình, không nghĩa là không thu mùi. Không gọi 60 giây cuối là bằng chứng tín hiệu đã ổn định. Gợi ý chữ trên UI: “Giữ đúng vị trí, hệ thống đang tiếp tục ghi tín hiệu”.

Nếu người dùng đưa mẫu sớm/muộn, ghi nhận bằng notes/event; không sửa nhãn hồi tố. Nhắc trước lúc chuyển EXPOSURE và RECOVERY để người dùng thao tác đúng. Cảnh báo drift/tồn dư không tự kéo dài pha và không tự khóa lượt; lỗi điều khiển, preflight hoặc writer vẫn theo bảo vệ core.

**Tác động AI:** giữ số giây baseline/exposure không đủ để kết luận phân bố dữ liệu giống bộ train cũ. WAIT 90 giây có thể khiến đáp ứng mùi xảy ra trước EXPOSURE. Gắn `collection_protocol_version` cho quy trình mới trong DB/manifest nghiệp vụ và bàn giao đủ raw/phase intervals cho AI. Đối chiếu riêng quy trình đưa mẫu của bộ train; không trộn ngầm với dữ liệu manual cũ hoặc cam kết model hiện tại sẽ tương thích.

## 4. Cách chốt lượt với core hiện tại

Source đã kiểm: `trial_engine.cpp` yêu cầu FINISH ở WAIT_FINISH để tạo COMPLETE rồi chuyển WAIT_NAME; NEXT chỉ nhận ở WAIT_NAME. `hardware.py` chỉ cho cập nhật name/notes khi MCU ở WAIT_NAME. `recorder.py` chốt export theo barrier trước khi phân tích, không chốt ngay khi FINISH vừa được queue.

Vì vậy lựa chọn ít thay đổi nhất:

```text
WAIT_FINISH
  → FINISH và nhận ACK
  → WAIT_NAME nội bộ
  → backend gán tên/notes đã chuẩn bị
  → NEXT và nhận ACK/barrier
  → writer chốt export
  → kiểm file/hash, lưu DB
  → COMPLETED trên giao diện
```

Không xóa WAIT_NAME khỏi enum/protocol chỉ để bỏ màn hình chờ tên. Cả đăng ký và xác minh đều không hiển thị trạng thái bắt buộc nhập tên sau đo. Chỉ báo “Đã lưu mẫu” khi export finalized và transaction SQLite đã commit. Nếu summary/QC nền chưa xong, hiển thị “đang đánh giá chất lượng” riêng; không chạy AI trước khi các điều kiện đầu vào mà adapter yêu cầu đã có.

Khi API báo 202, UI chỉ ghi “đã nhận yêu cầu”, không tự đổi phase theo ý định. Nếu chậm ACK hoặc mất kết nối, đối chiếu MCU/timeout theo core, không tự bỏ qua pha hoặc gửi chuỗi lệnh bù cùng lúc.

## 5. Thông tin và tên mẫu theo chức năng

### 5.1. Đăng ký mùi

- Chọn hồ sơ đã có hoặc nhập mã hồ sơ/tên hiển thị và xác nhận đồng ý trước Start. Account đăng nhập là owner; hồ sơ danh tính là person riêng.
- USER mặc định đăng ký cho bản thân; ADMIN hỗ trợ người khác theo quyền và sự đồng ý.
- Form thiếu thông tin bắt buộc thì chưa tạo lượt thu. Kiểm dữ liệu form không phải kiểm ổn định cảm biến.
- Backend lưu ý định đăng ký và person_id trong DB trước START, liên kết trial_uuid khi MCU chấp nhận; không gửi person_id/tên người thay UUID trong protocol.
- Khi đo xong tự sinh tên mẫu và chốt; liên kết mẫu với person đã chọn, không đòi nhập tên lại.
- Lượt lỗi/hủy còn lịch sử, không trở thành mẫu tham chiếu hoạt động. Lượt hoàn chỉnh đăng ký thành reference; nếu chưa có model thì trạng thái “Đã lưu mẫu đăng ký — chờ xử lý AI”.
- Sau đó có nút Đăng ký thêm mẫu cho cùng hồ sơ; mỗi lượt độc lập, không tự bắt đầu lượt kế tiếp.

### 5.2. Xác minh và tìm danh tính

- Không cần nhập danh tính thật của query để đo. Xác minh 1:1 cần hồ sơ đích khi bấm Xác minh; tìm 1:N không cần đích.
- Có ô “Tên mẫu (tùy chọn)” từ trước Start và trong lúc đo. User có thể bỏ trống hoàn toàn.
- Khi chốt lượt, backend đọc giá trị tên đã được API xác nhận lưu gần nhất; nếu trống/khoảng trắng thì sinh tên mặc định. Không đợi thao tác bàn phím hoặc nút Save.
- Giá trị đang gõ nhưng chưa gửi server không được mặc định đã lưu; UI hiển thị tên đã nhận. Để tránh race, đóng nhận sửa tên lượt thu khi chuyển FINALIZING và phản hồi rõ cho request tới muộn.
- Sau khi COMPLETED có thể sửa tên hiển thị trong DB; không mở lại export hoặc sửa raw của mẫu cũ.
- Xác minh chạy khi người dùng bấm; chưa bấm hoặc model lỗi thì mẫu vẫn còn. Chọn lại mẫu cũ chạy AI không chiếm trạm, không mở COM.

### 5.3. Cà phê

Dùng cùng quy trình và ô tên tùy chọn như query; trống tự sinh tên. Coffee là tác vụ riêng trên mẫu đã lưu, không bắt người dùng đăng ký danh tính hay chạy identity trước. Không nhận dữ liệu/model phù hợp thì trả UNAVAILABLE hoặc MODEL_NOT_CONFIGURED, không diễn giải thành “không có cà phê”.

### 5.4. Quy tắc tên đề xuất

- “sample1(123)” được hiểu là sample1, sample2, sample3…; chọn cách viết rõ: `sample1_2026-12-02`, `sample2_2026-12-02`.
- Dùng số thứ tự tăng theo toàn trạm trong cùng ngày địa phương, cấp bằng transaction ngắn SQLite; không dùng count+1 ngoài transaction. Không reset do reload browser và không tái sử dụng số đã cấp cho lượt hủy/lỗi.
- Ngày/giờ lấy tại lúc START được MCU chấp nhận, không lấy ngày lúc nhập tên hoặc chạy AI. Lượt qua nửa đêm vẫn giữ ngày bắt đầu.
- Tên hiển thị không phải khóa chính. UUID vẫn định danh duy nhất; trùng tên do user nhập được phép.
- Khi user nhập tên hợp lệ, dùng tên đó làm display_name; giới hạn độ dài, không coi là đường dẫn.
- Folder phiên/trial tiếp tục layout v2 theo AGENTS và writer, ví dụ `sample1_085500_2026-12-02_<ID12>/raw.csv`. UI hiển thị tên gọn `sample1_2026-12-02`; DB lưu tên hiển thị và path riêng.
- Không đổi `raw.csv` thành `sample1.csv` hoặc bỏ UUID khỏi protocol. Không migrate/đổi tên file dữ liệu cũ trong nhiệm vụ này.

Việc tách display_name khỏi tên metadata/folder kỹ thuật cần được ghi thành contract ở Stage 0; không giả định các cột này đã tồn tại trong source. Không cần đổi layout chỉ vì thay cách hiển thị tên cho user.

## 6. Nút Hủy và vòng đời thiết bị

Trong lúc đo, UI user/admin chỉ hiển thị **Hủy lượt**; không có Dừng, Pause, Resume hoặc tiếp tục lại lượt đã hủy. Hủy nhắc rõ: dữ liệu đã thu vẫn được giữ, lượt không đủ điều kiện nhận diện. Không có nút chuyển pha/lưu bắt buộc giữa các bước.

Ý nghĩa đề xuất bám core:

1. Backend đánh dấu cancel_requested trước khi scheduler phát thêm lệnh tự động; hủy timer chưa thực hiện. Mọi lệnh dùng lại trạng thái/owner đang hiệu lực.
2. Nếu đang ở BASELINE tới WAIT_FINISH, gửi ABORT; MCU chuyển ABORTED/WAIT_NAME, van OFF/A khí lọc và bơm vẫn 80% theo phiên.
3. Đặt tên tự động nếu cần, NEXT theo barrier, chốt export; DB đánh dấu CANCELLED cho workflow và ABORTED cho trial.
4. NEXT đưa về MONITOR/đầu lấy mẫu. Không tự thêm recovery 60 giây hay tự nhận dữ liệu đã sạch; nếu cảnh báo tồn dư thì hướng dẫn làm sạch qua thao tác bảo trì được phép.
5. Không tạo reference, không tự chạy AI và không tiếp tục lượt cũ. Đo lại là Start mới với UUID mới.

Nếu Hủy tới lúc START chưa ACK, chờ đối chiếu trạng thái rồi abort trial thực sự đã được tạo; không giả định chưa đo chỉ vì HTTP chưa phản hồi. Hủy trong FINALIZING/đã COMPLETED không được biến một mẫu hoàn chỉnh thành ABORTED; thông báo đã chốt và cho thu hồi reference theo nghiệp vụ nếu cần. Ranh giới trạng thái và khóa lệnh cần test race.

**Hủy lượt không đồng nghĩa tắt nguồn/bơm.** Đây là lựa chọn phù hợp hợp đồng bơm chạy liên tục giữa các lượt. Khi thoát chương trình hoặc có lỗi kỹ thuật cần dừng, core vẫn gửi OFF/FAULT, giữ fault latch và không auto-resume. Bỏ nút Dừng không đồng nghĩa bỏ nhánh OFF, watchdog hoặc kiểm ACK. Manual PWM/van chỉ là công cụ dev/bảo trì được phân quyền, không đưa lên luồng sản phẩm để thay Hủy.

## 7. Kiến trúc và DB giữ ở mức đơn giản

Giữ React/TypeScript + FastAPI modular monolith + SQLite + polling khoảng 1 giây. Một API worker, tắt reload khi thu thật, gateway background duy nhất và OS/device lock. Không tạo microservice, service token nội bộ, hàng đợi người dùng, Redis hay DB vector chỉ để triển khai MVP này.

AI chạy worker nền có queue hữu hạn; file/DB/AI không giữ control loop. Backend request không đọc I²C/COM trực tiếp. Core không phụ thuộc browser polling để duy trì heartbeat. Polling phải kiểm quyền, trả snapshot giới hạn, không đọc toàn raw mỗi giây.

Schema V2 cơ bản đủ, với các điểm cần bổ sung/định nghĩa:

| Đối tượng | Điều chỉnh tối thiểu |
| --- | --- |
| `users` + `auth_sessions` | Chọn cookie session server-side, session có hạn/revoke; chấp nhận tổng khoảng 10 bảng thay vì ép đúng 9 |
| `persons` | Thông tin đăng ký trước Start; owner/consent; tên hiển thị không unique |
| `measurements` | UUID nghiệp vụ tạo trước START, trial_uuid nullable tới khi biết; purpose, person_id, trạng thái, idempotency key |
| `odor_samples` | display_name, số thứ tự/ngày, trial UUID, paths/hash/finalized/QC; reference_status riêng readiness AI |
| `settings` | Counter ngày và config vận hành có snapshot; cập nhật ngắn trong transaction |
| `inference_results` | Trạng thái job và decision tách biệt; snapshot reference/model, không ghi đè kết quả cũ |
| `embeddings` | Giữ là tùy chọn; có thể đổi thành `sample_features` tổng quát khi chốt contract với người phụ trách AI |
| `system_logs` | Audit gắn actor/request, lỗi kỹ thuật và việc thu hồi; không log password/token |

Một khóa trạm trong bộ điều phối + transaction ngắn để đặt active measurement đủ cho một process. Phải có idempotency và khóa thiết bị để double-click/hai request không tạo hai trial; không cần xây hệ lease nhiều trạm. Khi restart, đối chiếu file/DB, đánh dấu lượt đang thu bị gián đoạn; không tự gửi START/BEGIN để phục hồi.

SQLite local phù hợp phạm vi một trạm nếu kiểm thử tải thực tế. Foreign keys, transaction ngắn, busy timeout; WAL khi môi trường hỗ trợ. Theo [tài liệu SQLite WAL](https://sqlite.org/wal.html), WAL không dùng được trên network filesystem và vẫn có giới hạn cạnh tranh ghi; không xem WAL là thay thế cho khóa nghiệp vụ. Backup dùng [SQLite Backup API](https://www.sqlite.org/backup.html) hoặc cơ chế snapshot nhất quán, kèm raw; không copy mỗi file DB đang ghi rồi hứa backup đầy đủ.

Để khôi phục quan hệ person trước START với trial sau ACK khi backend crash, Stage 0 cần chốt một manifest nghiệp vụ nhỏ hoặc ánh xạ command/request/trial ghi bền. Đây là hồ sơ mới bên cạnh dữ liệu, không sửa file raw cũ; không cần outbox/spool nhiều tầng. Quy trình reconcile phải idempotent, báo missing/hash conflict.

## 8. API và màn hình cần sửa so với V2

- `POST /persons` là endpoint cần có cho đăng ký hồ sơ; không để “có thể thêm” nếu form tạo hồ sơ là chức năng chính.
- `POST /measurements`: purpose, person_id bắt buộc khi đăng ký, tên mẫu tùy chọn cho query, idempotency key; xác thực owner và form trước START.
- Thêm endpoint nhỏ cập nhật tên nháp của measurement trong lúc thu; trả tên server đã nhận. Sau COMPLETED sửa display_name của sample qua PATCH riêng.
- `POST /measurements/{id}/cancel`: chỉ Hủy, không gọi là Hủy/Dừng; có trạng thái pending cho tới khi gateway xác nhận/chốt.
- V2 `/admin/device/actions` chỉ giữ whitelist theo lifecycle/bảo trì; bỏ nút dừng/pause/resume ở giao diện sản phẩm. Không cho frontend truyền raw serial hoặc PWM tùy ý.
- Trang đăng ký có form danh tính ở trước Start; trang query có ô tên tùy chọn và thông báo “để trống sẽ tự đặt tên”.
- Hết RECOVERY chỉ hiện FINALIZING, không hiện form WAIT_NAME chặn luồng.
- Hết lưu có nút Xác minh, Nhận diện hoặc Kiểm tra cà phê theo trang; không có bước Save bắt buộc.
- User không duyệt hồ sơ người khác hoặc raw qua endpoint chỉ bằng biết UUID; chọn đích xác minh theo quyền cấp thật ở server.

## 9. Phạm vi AI và nhận diện

Giữ V2: người phụ trách AI quyết định model, preprocessing, kích thước đặc trưng, metric/ngưỡng và cách gộp nhiều mẫu. Interface cần version, hash raw, metadata, config/protocol, danh sách reference thực tế và trạng thái hỗ trợ từng task. Source ResCNN64/coffee đang có chỉ là adapter có thể tái sử dụng khi được chọn; không tự thay artifact hoặc mặc định đã đáp ứng quy trình mới.

Mẫu đăng ký lưu bền được ngay khi chưa có AI; UI phân biệt REGISTERED/PENDING_MODEL/READY/REVOKED. Không bắt user đo lại chỉ vì AI chưa tích hợp; khi model sẵn sàng, xử lý lại mẫu finalized nếu input phù hợp.

Xác minh 1:1 là so với một hồ sơ đích; tìm 1:N là tìm trong tập được phép. Có thể gộp hai tab trong một trang Danh tính để tránh nhiều màn hình. Không đổi “người giống nhất” thành VERIFIED/MATCHED khi adapter chỉ hỗ trợ ranking/similarity. Coffee độc lập identity, mẫu/query và kết quả có quyền truy cập riêng.

## 10. Các điểm cần ghi lại là thay đổi yêu cầu

| Hợp đồng cũ trong repo | Yêu cầu sản phẩm mới | Cách triển khai dự kiến |
| --- | --- | --- |
| WAIT_EXPOSURE/RECOVERY/FINISH chờ lệnh terminal thủ công | Backend tự chuyển sau lịch và MCU event | Scheduler adapter phát đúng lệnh hiện có, không lấy browser làm phase owner |
| Name được nhập sau finish | Registration nhập person trước đo; query tên tùy chọn, trống auto | Lưu draft nghiệp vụ trước, chuyển name qua core ở WAIT_NAME nội bộ |
| Tên folder layout v2 | User muốn sampleN_ngày gọn | Display name và storage path riêng; giữ UUID/layout |
| UI có pause/resume/quit | Sản phẩm chỉ có Hủy lượt | Ẩn/không expose điều khiển không thuộc sản phẩm; lifecycle lỗi/thoát vẫn OFF |
| 90 s chưa tồn tại trong preset core | Thêm thời gian WAIT chủ động | Hai mốc hướng dẫn trong WAIT_EXPOSURE; raw vẫn đúng phase |

Yêu cầu mới của người dùng được ưu tiên trong phạm vi thiết kế này. Trước khi thực sự code phần tự động hóa, cần cập nhật tài liệu vận hành/AGENTS và config đích để không để cùng một hệ vừa bị yêu cầu chuyển thủ công vừa tự động. Lần rà soát này chưa sửa các file đó và chưa coi firmware đã hỗ trợ scheduler mới.

## 11. Stage triển khai sau khi phạm vi được chốt

Giữ Stage 0–7 của V2, cập nhật đầu ra/gate:

| Stage | Phần cần chốt thêm |
| --- | --- |
| 0 — Đặc tả | Timeline/route bảng mục 3; cancellation; display name/storage; file–DB reconcile; thay đổi với AGENTS; chưa code |
| 1 — Nền tảng | Auth, owner, person form trước Start, SQLite migration, mock UI |
| 2 — Gateway | Một owner, preflight/health/ACK, polling, Hủy và hành vi fault; chưa tự bỏ bảo vệ core |
| 3 — Tự thu | 60+90+120+60, scheduler ngoài browser, WAIT_NAME nội bộ, tên tự động, finalize/DB; không có Save bắt buộc |
| 4 — Hồ sơ/mẫu | Person nhiều mẫu, enrollment/query, tên nháp và sửa display name, lịch sử/revoke |
| 5 — AI adapter | Verify/identify/coffee độc lập, mẫu cũ, không model/mock/thật phân biệt, protocol mới được bàn giao |
| 6 — UI/admin | Không còn nút Dừng, no WAIT_NAME form bắt buộc, logs/backup/ownership, hướng dẫn đúng cảnh báo |
| 7 — Kiểm thử/bàn giao | E2E, race Hủy, lỗi, hardware có bằng chứng và không auto-resume; AI thật/Pi vẫn phạm vi riêng |

Không dùng prompt Stage 0 trong file gửi kèm để tự bắt đầu công việc triển khai ở lần rà soát này.

## 12. Checklist cần thêm/thay trong V2

- [ ] 90 s vẫn có raw trong session và trial; tất cả dòng mang WAIT_EXPOSURE, van ON/B, PWM80 khi phiên khỏe.
- [ ] Hai đoạn 30+60 s chỉ khác hướng dẫn; không reset sensor, không giả định khí chưa tới cảm biến.
- [ ] Backend tự chuyển exposure/recovery/finish sau điều kiện phase/ACK; delay và deadline được ghi thực tế.
- [ ] Registration thiếu thông tin danh tính không phát START; retry không tạo người/trial trùng.
- [ ] Query tên trống tự lưu; tên đã nhập được sử dụng; chậm request tên ở FINALIZING phản hồi rõ.
- [ ] Không có màn hình WAIT_NAME chờ người dùng ở cả registration/query; protocol vẫn chốt name/next đúng thứ tự.
- [ ] sampleN không trùng do hai request/hai tab; ngày qua nửa đêm và restart đúng quy tắc.
- [ ] Không có nút Dừng/Pause/Resume hoặc Save bắt buộc trong luồng sản phẩm.
- [ ] Hủy trước ACK START, trong WAIT90, exposure, recovery, finalizing không làm nhảy nhầm pha hoặc khởi động lại.
- [ ] Hủy giữ raw, ABORTED/CANCELLED và không reference/AI; UI không nói bơm tắt khi chỉ ABORT.
- [ ] Thoát hoặc lỗi cần dừng vẫn OFF/fault theo core và thông báo ACK thực tế.
- [ ] COMPLETE, finalized, committed, QC và readiness AI là các trạng thái riêng, không gộp thành một chữ thành công.
- [ ] Dữ liệu collection protocol mới phân biệt dữ liệu manual/train cũ; người phụ trách AI đã nhận đủ contract trước test thật.
- [ ] Chọn mẫu cũ chạy AI không chiếm trạm hoặc mở Serial; nhiều lần chạy lưu kết quả độc lập.

## 13. Phạm vi thực hiện của lần rà soát

Đã đọc bản V2 và đối chiếu các điểm liên quan với `AGENTS.md`, `trial_engine.cpp`, `hardware.py`, `recorder.py`, `storage_layout.py` và preprocessing hiện có. Các phát hiện trong tài liệu là kết quả đọc code; chưa phải test scheduler/DB/UI mới, chưa mở serial hoặc kiểm tải. Chỉ bổ sung file Markdown rà soát này trong workspace.
