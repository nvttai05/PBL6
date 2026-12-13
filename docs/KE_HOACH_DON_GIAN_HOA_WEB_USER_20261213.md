# Kế hoạch sửa luồng và đơn giản hóa RoboNose Web User

Ngày: **13/12/2026**, Asia/Saigon. Trạng thái: **kế hoạch, chưa sửa code hoặc dữ liệu**.

Phạm vi: Product User trong `product/`. Không áp dụng cho web thu dataset `robonose_s3/web`, không đưa các selector nhiều pipeline của web dev sang User. Chỉ tối ưu và nghiệm thu desktop theo yêu cầu gần nhất; không mở thêm công việc mobile.

**Bổ sung theo yêu cầu tiếp theo cùng ngày:** pipeline mặc định REFERENCE/IDENTIFICATION dự kiến đổi sang **Gallery Z+BME tái dựng 15/57/28**, thay đường identity legacy đơn. Kế hoạch kỹ thuật tại [Gallery Z+BME cho Product](KE_HOACH_GALLERY_Z_BME_PRODUCT_20261213.md). Model cà phê giữ riêng; User không chọn model. Chưa chuyển config hoặc triển khai.

## 1. Phạm vi mới theo yêu cầu người dùng

1. Bỏ chức năng **Xác minh 1:1** khỏi sản phẩm đang cung cấp cho User; giữ **Nhận diện danh tính** để tìm người gần nhất trong tập tham chiếu được phép.
2. Bỏ các ô chọn **Mục đích**, **Tác vụ AI**, **Danh tính đối sánh** khỏi luồng User. Trang nào thực hiện đúng chức năng của trang đó.
3. Đăng ký chỉ cần chọn hồ sơ và thu. Mẫu hoàn tất tự liên kết với hồ sơ đã chọn, tự thực hiện phần chuẩn bị AI nếu model sẵn sàng.
4. Nếu hồ sơ đã đăng ký, chỉ hiển thị: **“Hồ sơ này đã đăng ký. Thu mẫu mới sẽ thay thế mẫu đăng ký hiện tại.”** Không thêm một popup bắt xác nhận lần nữa.
5. Nhận diện: chọn thu mới hoặc mẫu đã lưu. Thu mới chỉ có tên mẫu tùy chọn và nút bắt đầu; thu xong tự nhận diện, không bắt vào thư viện chạy lại tác vụ.
6. Kết quả chính chỉ nổi bật **tên danh tính gần nhất**. Điểm số, Top1/2/3 và thông tin khác chỉ mở khi bấm **Chi tiết kết quả**.
7. Mọi vị trí có thu mẫu mới đều hiển thị biểu đồ cảm biến để quan sát, không bắt chuyển sang trang giám sát.

Đây là thay đổi đối với quy định V2 cũ “thu xong chọn tác vụ AI riêng” và “một người có nhiều mẫu đăng ký đang dùng”. Trong phạm vi mới, tác vụ đã được quyết định từ đầu và thực hiện tự động; mỗi hồ sơ có một mẫu đăng ký hiện hành trong từng chế độ dữ liệu sau khi đăng ký lại thành công.

## 2. Những gì source hiện tại thực sự đã làm

Đã đối chiếu `App.tsx`, `workflows.tsx`, `experience.tsx`, `live.tsx`, `person-reference.tsx`, API workflows, StationService, AIService và adapter legacy Product.

| Hiện trạng | Tác động | Điều cần sửa |
| --- | --- | --- |
| Sidebar, workflow-nav và select mục đích cùng điều khiển một Capture | Trùng thao tác, dễ đổi sai chức năng | Route/intent cố định, bỏ selector và nav lặp |
| Capture.start gửi person_id khi ENROLLMENT | Đã có hồ sơ gắn từ đầu | Giữ person_id snapshot xuyên lượt, không hỏi lại |
| StationService._finalize tự tạo sample REGISTERED và reference_person_id | Backend **đã tự liên kết** khi thu đăng ký thành công | Không viết lại cơ chế này như một tính năng hoàn toàn mới |
| _finalize không thu hồi các reference cũ khi đăng ký lại | Có thể tích lũy nhiều mẫu REGISTERED | Thay mẫu hiện hành trong transaction an toàn |
| _finalize đặt ai_ready=false; chưa tự lên lịch REFERENCE | User phải chọn tác vụ/target ở chi tiết mẫu | Tự chuẩn bị REFERENCE theo hồ sơ đã chốt |
| Nhận diện thu mới điều hướng sang lượt đo, sau đó dẫn tới thư viện | Mất mạch công việc | Tự chuyển lưu→AI→kết quả trong cùng luồng |
| Library mặc định task=VERIFICATION | Mở mẫu xong thấy xác minh/target không liên quan | Bỏ bộ chọn tác vụ tổng quát ở User |
| DetailedSignals chỉ hiện ở đăng ký/ENROLLMENT | Nhận diện/cà phê thu mới thiếu cùng khả năng quan sát | Dùng chung biểu đồ ở mọi luồng thu mới |
| Adapter identify đã nhóm candidates theo person_id | Có thể trình bày Top3 **người** từ output hiện hữu | Giữ quy tắc nhóm/score, đổi cách hiển thị |

Không thể kết luận mẫu trong ảnh chưa gắn hồ sơ chỉ vì thấy select “Danh tính đối sánh”. Select đó thuộc tác vụ1:1 khác; đây chính là sự lẫn lộn giao diện cần loại bỏ. `UNCONFIGURED/ai_ready=false` cũng không đồng nghĩa chưa có liên kết mẫu–hồ sơ.

## 3. Điều hướng User sau sửa

Giữ các trang thực sự cần:

- Tổng quan.
- Đăng ký mẫu mùi.
- Nhận diện danh tính.
- Phát hiện cà phê.
- Hồ sơ danh tính.
- Thư viện mẫu.
- Hướng dẫn và tài khoản.

Trang giám sát cảm biến hiện có có thể giữ như công cụ phụ, nhưng không phải bước bắt buộc. Không thêm menu mới cho các bước kỹ thuật. Dashboard chỉ còn3 hành động chính: đăng ký, nhận diện, cà phê; bỏ thẻ/menu xác minh và số đếm tác vụ1:1.

Các chức năng dùng một khung thu dùng chung về code, nhưng nhận intent cố định từ route:

| Trang | Intent nội bộ | User được nhập/chọn |
| --- | --- | --- |
| Đăng ký | ENROLLMENT | Hồ sơ; tạo hồ sơ nếu chưa có |
| Nhận diện/thu mới | IDENTIFICATION | Tên mẫu tùy chọn |
| Nhận diện/mẫu đã lưu | IDENTIFICATION | Mẫu query đã lưu |
| Cà phê/thu mới | COFFEE | Tên mẫu tùy chọn |
| Cà phê/mẫu đã lưu | COFFEE | Mẫu cần kiểm tra |

Mã ENROLLMENT/IDENTIFICATION/COFFEE vẫn cần ở backend để điều phối, nhưng không phải lựa chọn cho User. Không đổi enum/phase firmware chỉ để bỏ một select frontend.

Route đề xuất: `/app/enroll`, `/app/identify`, `/app/coffee`. Các link cũ vẫn được xử lý: ENROLLMENT→đăng ký, IDENTIFICATION→nhận diện, VERIFICATION→nhận diện với thông báo ngắn rằng1:1 đã bỏ. Không sửa nhãn hay purpose của dữ liệu lịch sử để giả thành một tác vụ khác.

## 4. Luồng đăng ký: chọn người, thu, tự hoàn tất

### 4.1 Trước khi thu

Giao diện mặc định chỉ có:

```text
ĐĂNG KÝ MẪU MÙI

Hồ sơ: [Chọn hồ sơ danh tính]
[Tạo hồ sơ mới]   (hành động phụ khi cần)

Hồ sơ này đã đăng ký. Thu mẫu mới sẽ thay thế mẫu đăng ký hiện tại.
  (chỉ hiện nếu hồ sơ đã có mẫu)

[Bắt đầu thu]

Tín hiệu cảm biến: 8 biểu đồ
```

Không có mục đích/tác vụ AI/chọn target/tên mẫu bắt buộc. Đăng ký tự đặt tên mẫu theo cơ chế sẵn có; tên không dùng làm khóa liên kết. Hồ sơ mới tạo phải tự được chọn, không bắt tìm lại trong dropdown.

Nếu chưa có hồ sơ, thông báo “Chưa có hồ sơ. Tạo hồ sơ để bắt đầu.”, nút tạo mở biểu mẫu ngắn: tên và đồng ý lưu mẫu. Mã hồ sơ tự sinh như backend hiện hỗ trợ. Không trộn tài khoản đăng nhập với person_id của hồ sơ.

Đã có mẫu chỉ cần cảnh báo một dòng. “Bắt đầu thu” sau cảnh báo là hành động chủ động đăng ký lại; không thêm chuỗi popup hoặc thao tác chọn lại mẫu ở thư viện.

### 4.2 Khi đang thu

Khóa hồ sơ cho lượt đã bắt đầu, hiển thị tên người đang đăng ký. Giữ countdown lớn, hướng dẫn đúng pha, tiến trình ngắn, nút **Hủy lượt** và8 biểu đồ. Không có Pause/Resume/Dừng riêng hoặc chọn tác vụ khác giữa lượt.

Không dùng timer trình duyệt để điều khiển thiết bị. Rời trang/reload chỉ khôi phục theo dõi lượt backend đang quản lý, không tạo lượt mới hoặc đổi person_id.

### 4.3 Tự liên kết và thay mẫu

Backend cần thực hiện, không giao React làm các thao tác phụ thuộc việc tab còn mở:

1. Giữ person_id, owner_id, mode và intent đã chốt lúc Start.
2. Chờ lượt COMPLETE, export finalized, hash/raw và các kiểm tra đầu vào bắt buộc hợp lệ.
3. Kiểm lại quyền, trạng thái ACTIVE và sự đồng ý của hồ sơ.
4. Trong cùng transaction: tạo/link mẫu mới cho đúng person; thu hồi các reference hiện hành cũ của **cùng hồ sơ/cùng mode**; đánh dấu mẫu mới là reference hiện hành; ghi audit và commit.
5. Tự tạo tác vụ REFERENCE với target_person_id chính là person đã chốt, nếu chưa có tác vụ tương ứng. Không hỏi lại User.
6. Trả thông tin UI đã gắn với hồ sơ và tiến trình chuẩn bị AI. Khi hoàn tất, hiện **“Đã đăng ký mẫu mùi cho [Tên].”**

Một mode có một reference hiện hành sau lần thay mới. Không thay reference của HARDWARE bằng SIMULATED/EMULATED, không tác động hồ sơ khác. Không xóa raw, folder, lịch sử hoặc kết quả cũ. Với hồ sơ cũ có nhiều REGISTERED, giữ nguyên cho tới lần đăng ký lại; không tự chọn một bản cũ làm “đúng nhất” hoặc xóa hàng loạt lúc migration.

### 4.4 Chính sách lỗi và trạng thái AI

- Hủy/thu lỗi/chưa chốt/hash sai/không qua kiểm đầu vào bắt buộc/DB commit lỗi: **mẫu cũ vẫn hiện hành**, không thay sớm ngay lúc bấm Start.
- Model chưa cấu hình: mẫu hợp lệ vẫn được lưu và gắn đúng hồ sơ, báo một dòng **“Đã lưu mẫu đăng ký; AI chưa sẵn sàng.”** Không bắt chọn lại person.
- Chuẩn bị AI lỗi: giữ liên kết/raw; báo rõ phần AI chưa hoàn tất. Có nút thử chuẩn bị lại trên đúng mẫu, không bắt thu lại hoặc gán lại hồ sơ nếu dữ liệu không lỗi.
- Không đưa một reference chưa qua điều kiện AI bắt buộc vào tập nhận diện mà bỏ qua lỗi. Chuẩn bị AI và trạng thái đăng ký là hai việc riêng; gallery chỉ dùng mẫu đáp ứng hợp đồng adapter. Không tạo score từ một mẫu không hợp lệ.
- Cảnh báo drift/quality không tự biến thành ngưỡng mới hoặc kéo dài pha. Phân biệt cảnh báo với kiểm tra đầu vào bắt buộc đang có.
- Nếu consent bị thu hồi trong lượt, không kích hoạt reference hoặc trả tên người như đã đăng ký thành công; giữ mẫu/lịch sử theo chính sách hiện hữu và thông báo ngắn.

Chính sách trên chọn thời điểm thay ở **sau khi mẫu mới lưu hợp lệ**, không chờ User bấm xác nhận ở trang khác. Nếu chuẩn bị AI thất bại sau khi thay, mẫu cũ vẫn được giữ trong lịch sử; không âm thầm rollback sang một mẫu khác rồi báo mẫu mới đang được dùng. Trạng thái AI chưa sẵn sàng phải được phản ánh trung thực.

## 5. Luồng nhận diện danh tính: bỏ hoàn toàn bước chọn người

### 5.1 Hai nguồn mẫu

Đầu trang chỉ có **Thu mẫu mới / Dùng mẫu đã lưu**.

**Thu mẫu mới**:

```text
NHẬN DIỆN DANH TÍNH
[Thu mẫu mới] [Dùng mẫu đã lưu]

Tên mẫu (tùy chọn): [...]
[Bắt đầu thu]

Tín hiệu cảm biến: 8 biểu đồ
```

Trống tên tự sinh và lưu ngay. Không chọn người đích, hồ sơ, mục đích hoặc task. Khi thu xong: tự lưu→tự tạo IDENTIFICATION→hiện kết quả. Không yêu cầu vào chi tiết mẫu bấm chạy thêm lần nữa.

**Dùng mẫu đã lưu**:

```text
Mẫu: [Tìm/chọn mẫu đã lưu]
[Nhận diện]
```

Mẫu đủ điều kiện và thuộc quyền được phép; ưu tiên danh sách query và cùng mode với gallery hiện hành. Không thu lại, không chiếm COM. Dùng lại rule chống tự đối sánh/cùng raw. Mẫu cũ chưa hợp lệ hiển thị lý do đơn giản, không đẩy User sang bộ chọn tác vụ kỹ thuật.

### 5.2 Lưu→AI→kết quả là một luồng

Giữ người dùng tại màn hình chức năng hoặc khung theo dõi có cùng ngữ cảnh. Các trạng thái ngắn: **Đang thu → Đang lưu → Đang nhận diện → Kết quả**. “Đã lưu” không được hiểu nhầm là đã có kết quả nhận diện.

Backend gắn sample_id/inference_id với workflow để refresh/quay lại vẫn mở đúng kết quả. Không tự chạy lại AI mỗi lần render hoặc mở lịch sử. Mỗi lần bấm “Nhận diện lại” có job riêng và nhận diện rõ hành động đó.

### 5.3 Kết quả mặc định

```text
Danh tính gần nhất

        NGUYỄN VĂN A

[Chi tiết kết quả]
```

Không score, phần trăm, UUID, SHA256, model version, bảng tham chiếu, nhãn1:N hay thông báo kỹ thuật dài trên thẻ mặc định. Không đổi chữ thành “Đã xác minh bạn là A”: model hiện chỉ xếp hạng chưa có ngưỡng.

Thẻ chi tiết mở theo yêu cầu:

| Hạng | Danh tính | Điểm đối sánh Gallery Z+BME |
| --- | --- | --- |
| Top1 | Người A | score thực |
| Top2 | Người B | score thực |
| Top3 | Người C | score thực |

Các hàng là **ba người khác nhau**, không phải ba mẫu của cùng người. Theo pipeline bổ sung, Gallery Z+BME chấm mẫu trước, sau đó nhóm theo person lấy final score tốt nhất; không chuyển sang mean hoặc gộp trước normalization. Điểm cuối là fusion, không ghi nhãn cosine hoặc xác suất.

Nếu có hơn3 người, Top3 ở đầu; “Xem tất cả” trong phần chi tiết cho danh sách còn lại. Các thông tin kỹ thuật/QC/provenance tiếp tục nằm ở details riêng hoặc Admin. Không làm tròn score trước khi xếp hạng và không tạo phần trăm xác suất.

### 5.4 Trường hợp không có tên để trả

- Không có reference hợp lệ: “Chưa có hồ sơ mùi để nhận diện.” + nút đi đăng ký.
- Model chưa sẵn sàng: “Chưa thể nhận diện. Mẫu đã được lưu.” + thử lại khi sẵn sàng.
- Lỗi đầu vào: thông báo ngắn đúng lỗi, giữ raw, không tạo tên giả.
- Điểm Top1 bằng nhau trong dung sai số học được version: không chọn tùy tiện theo UUID để in một tên chắc chắn; hiển thị “Chưa có danh tính gần nhất duy nhất” và chi tiết đồng hạng. Đây không phải ngưỡng cùng người mới.
- MOCK/Simulation/Emulation vẫn có nhãn nhận biết đúng nguồn. Giản lược thông tin không đồng nghĩa giấu việc đây là kết quả kiểm thử.

## 6. Biểu đồ ở tất cả nơi có thu mới

Tái sử dụng DetailedSignals nhưng bỏ tên/aria-label chỉ dành cho đăng ký. Hiện sẵn khi chọn thu mới, cả trước Start và khi đang đo:

1. TGS2602 A0 — V.
2. MQ3 #1 A1 — V.
3. MQ135 #2 A2 — V.
4. MQ3 #2 A3 — V.
5. BME gas — kΩ để hiển thị.
6. Nhiệt độ — °C.
7. Độ ẩm — %RH.
8. Áp suất — hPa.

Áp dụng cho đăng ký, nhận diện và cà phê khi thu mới. Không hiện8 live charts trên màn hình chỉ chọn mẫu đã lưu hoặc xem kết quả, vì đó không phải dữ liệu của mẫu đang phân tích. Không giả sử history window live60 điểm là toàn bộ dữ liệu của một lượt đã lưu.

Desktop bố trí2 cột ×4 hàng hoặc4 cột ×2 hàng khi đủ chiều rộng; kích thước đủ đọc. Khu thao tác chính vẫn ở trên, biểu đồ ở dưới, không nhét8 biểu đồ vào thẻ form hoặc popup. Countdown/hủy dễ tiếp cận trong lúc theo dõi.

Giữ dữ liệu thiếu thành khoảng trống, đơn vị thật, màu/nhãn rõ và không thêm smoothing vào raw. Trên UI User chỉ để tên kênh/giá trị/đồ thị và cảnh báo ngắn cần xử lý; ghi chú calibration/heuristic/diagnostics dài đưa vào details hoặc Admin.

## 7. Quy tắc giảm thông tin trên các trang

| Trang | Giữ mặc định | Ẩn/bỏ khỏi mặc định |
| --- | --- | --- |
| Tổng quan | Bật/tắt phiên, sẵn sàng/bận/lỗi, đồ thị5 đường gọn,3 chức năng chính | Thẻ xác minh1:1, chi tiết engine/protocol/trace |
| Đăng ký | Hồ sơ, cảnh báo thay mẫu một dòng, bắt đầu/hủy, tiến trình,8 đồ thị | Mục đích, task, target lặp, chuẩn bị reference bằng tay |
| Nhận diện | Nguồn mẫu, tên tùy chọn hoặc mẫu đã lưu, hành động chính, kết quả tên | Chọn người đối sánh, task1:1, full score list mặc định |
| Hồ sơ | Tên và trạng thái đã/chưa đăng ký, nút Đăng ký/Đăng ký lại | Kỹ thuật gallery, trạng thái chuẩn bị theo từng checkpoint |
| Thư viện | Tên/ngày/trạng thái ngắn, mở mẫu, dùng để nhận diện/cà phê | Dropdown task và target tổng quát, UUID/hash mặc định |
| Chi tiết kết quả | Top3, điểm từng người, xem tất cả nếu cần | Không tự mở hoặc chèn dưới tên chính |

Không đổi theme toàn hệ thống. Không thêm các banner/lời giải thích dài để thay những banner vừa bỏ. Lỗi đang ngăn thao tác vẫn phải hiển thị rõ một nơi; thông tin an toàn cần thiết không được giấu dưới details.

Cà phê tiếp tục là chức năng riêng; có thể áp dụng cùng nguyên tắc thu→lưu→tự phân tích, nút fixed COFFEE, biểu đồ khi thu mới. Không thêm nghiệp vụ nhận diện loại cà phê hoặc model mới. Việc nhận diện danh tính không tự chạy cà phê kèm theo.

## 8. Backend tối thiểu nhưng phải xử lý đúng

### 8.1 Điều phối tự động cần ở server

Không triển khai bằng `useEffect` phía browser nhìn thấy COMPLETED rồi tự gửi REFERENCE/IDENTIFICATION: đóng tab, refresh hoặc nhiều tab sẽ gây thiếu/trùng tác vụ.

Đề xuất thêm bước điều phối hậu xử lý có bản ghi bền vững:

```text
ENROLLMENT hoàn tất -> finalize/link/replace transaction -> REFERENCE(person_id đã chốt)
IDENTIFICATION hoàn tất -> finalize/save -> IDENTIFICATION(sample_id)
COFFEE hoàn tất -> finalize/save -> COFFEE(sample_id)
```

Tận dụng Measurement/InferenceResult và idempotency hiện có, khóa suy ra từ measurement_id+task+version. Không gọi nặng model trong lock điều khiển trạm hoặc transaction chốt raw. Queue AI có giới hạn; commit xong phải còn biết tác vụ nào cần enqueue/retry khi server khởi động lại.

Tách trạng thái đo, lưu, chuẩn bị tham chiếu/nhận diện. Measurement COMPLETED chỉ nói lượt và lưu đã hoàn tất; UI workflow hiển thị công việc tiếp theo bằng job_id thay vì báo thành công AI sớm.

Nếu cần thêm workflow link/marker hoặc outbox để bảo đảm bền vững, dùng migration additive có backup và cập nhật kiểm tra revision ở startup; không xóa enum/cột/dữ liệu lịch sử để tránh migration. Không dùng một queue chỉ trong RAM làm bằng chứng đã thực hiện.

Sau restart chỉ khôi phục hậu xử lý trên dữ liệu finalized, không tự mở COM, bật bơm hoặc tiếp tục lượt thu dở.

### 8.2 Thay reference an toàn và race

Dùng transaction/locking tương đương endpoint đổi reference hiện có để serialize finalize, đăng ký lại, consent và kết quả REFERENCE. Mẫu cũ giữ raw nhưng không còn active sau thay mới. Job REFERENCE cũ hoàn tất muộn không được đặt mẫu cũ active/ai_ready trở lại hoặc ghi đè mẫu mới.

Trước khi trả kết quả nhận diện, tiếp tục kiểm consent/reference snapshot. Nếu reference vừa thay đổi khiến kết quả không còn hợp lệ, báo cần nhận diện lại; không trình bày kết quả lỗi thời như hiện tại.

Kiểm lại selection gallery trong AIService: hiện lọc REGISTERED/mode/quyền nhưng chưa có nhánh lọc ai_ready rõ ràng ở vòng lấy refs. Khi tự động hóa phải xác định điều kiện hợp lệ theo adapter và trạng thái chuẩn bị, không chỉ tin label REGISTERED. Không để một reference lỗi làm toàn bộ lượt nhận diện bị trộn dữ liệu không hợp lệ mà không có lý do.

### 8.3 Loại bỏ1:1 nhưng giữ lịch sử

- Bỏ menu/thẻ/tab/select/CTA/Help của VERIFICATION khỏi luồng Product mới.
- Ngừng chấp nhận yêu cầu mới task/purpose VERIFICATION trên API sản phẩm sau xác thực, trả thông báo chức năng đã bỏ; không chỉ giấu nút rồi để User tạo tác vụ qua API.
- Giữ khả năng đọc lịch sử VERIFICATION đã có. Không sửa nhãn lịch sử thành IDENTIFICATION.
- Có thể giữ method verify trong boundary/plugin để tương thích code cũ và đọc báo cáo, nhưng không còn được dùng như chức năng mới ở User. Không mở thêm màn1:1 ở Admin để lách phạm vi này.
- Không phá các lượt đang thu chỉ để áp dụng thay đổi UI. Khi triển khai thật phải kết thúc phiên hiện hữu an toàn theo hướng dẫn; lần triển khai phần mềm chỉ dùng simulation/emulation.

## 9. File dự kiến cần sửa khi được duyệt triển khai

| Khu vực | Thay đổi dự kiến |
| --- | --- |
| frontend/src/App.tsx |3 route cố định, bỏ navigation1:1, xử lý alias lịch sử |
| frontend/src/workflows.tsx | Tách Capture theo intent; tự handoff workflow, không task/target select; thẻ kết quả tên + details |
| frontend/src/experience.tsx | Dashboard3 tác vụ, readiness gọn |
| frontend/src/live.tsx |8 charts dùng chung cho mọi capture, tên/aria-label trung tính |
| frontend/src/person-reference.tsx | Quản lý nâng cao phụ; không là bước bắt buộc sau đăng ký; link đăng ký lại |
| frontend/src/styles.css | Desktop hierarchy/form ngắn/result name lớn/details, không redesign theme/mobile |
| backend/services/measurement.py | Finalize/link/replace an toàn, hậu xử lý một lần |
| backend/services/ai.py | Automation/idempotency/recovery, reference readiness, snapshot race |
| backend/api/workflows.py | Hợp đồng trạng thái workflow/reference; chặn tác vụ1:1 mới |
| backend/main.py/models/migration nếu cần | Wire coordinator và link bền vững; không reset DB |
| Product frontend/backend tests và E2E | Luồng ít thao tác, tự động hóa, lỗi/khôi phục, compatibility |

Không sửa web dev, checkpoints/preprocessing, firmware/protocol hoặc dữ liệu thu. Theo yêu cầu bổ sung, sẽ tích hợp **Gallery Z+BME** qua adapter Product riêng và phép toán tái dựng dùng chung; không gọi HTTP/registry web dev. Đây là kế hoạch bổ sung, chưa đổi model đang chạy.

## 10. Lộ trình thực hiện và nghiệm thu

### Bước1 — Hợp đồng luồng và state

Chốt fixed intent, thời điểm replace, trạng thái hậu xử lý và idempotency. Viết migration additive nếu cần. Kiểm bằng test backend mock/emulator, không mở COM.

### Bước2 — Đăng ký tự hoàn tất

Chọn/tạo hồ sơ→thu→lưu→thay reference→REFERENCE job; chỉ hiển thị cảnh báo một dòng khi đã đăng ký. Đóng tab/reload vẫn đúng hồ sơ, không cần chọn lại ở chi tiết mẫu.

### Bước3 — Nhận diện liền mạch

Thu mới→tự phân tích→tên lớn; chọn mẫu cũ→Nhận diện→tên lớn. Chi tiết Top3 ẩn mặc định, không task/person đích.

### Bước4 — Dọn giao diện liên quan và charts

Dashboard/menu3 tác vụ, bỏ1:1 và dropdown mục đích/tác vụ ở User, thư viện gọn,8 charts ở mọi nơi thu mới. Cập nhật Help/nhãn cũ để không hướng dẫn User làm lại thao tác đã tự động.

### Bước5 — Kiểm thử và bàn giao

Chạy Product backend tests, frontend tests, TypeScript check, production build, E2E các luồng mới và regression quyền/consent/hardware adapter bằng emulation. Chụp desktop trước/sau; không chạy test hardware hoặc nạp firmware. Không sửa layout hoặc nghiệm thu mobile trong scope này.

### Tiêu chí nghiệm thu cụ thể

1. Không còn nút/menu/select Xác minh1:1, Mục đích, Tác vụ AI hoặc Danh tính đối sánh trong các luồng User mới; API chặn tạo tác vụ1:1 mới.
2. Tạo hồ sơ ngay ở đăng ký xong tự chọn hồ sơ đó. Đăng ký chỉ cần chọn người và bấm bắt đầu.
3. Thu đăng ký thành công tự liên kết đúng person, không thao tác bổ sung ở thư viện. Hồ sơ đã đăng ký chỉ có cảnh báo thay một dòng.
4. Đăng ký lại thành công chỉ còn một reference active cho person/mode đó; raw/lịch sử cũ nguyên vẹn. Hủy/lỗi/commit fail không làm mất reference hiện hành trước đó.
5. Tác vụ REFERENCE tự chạy nếu model sẵn sàng; chưa có model hoặc prepare lỗi không bị diễn đạt thành chưa gán hồ sơ.
6. Nhận diện thu mới chỉ nhập tên tùy chọn và bấm thu; khi hoàn tất tự chạy IDENTIFICATION đúng một lần kể cả refresh/nhiều tab.
7. Dùng mẫu đã lưu không tạo lượt thu hoặc chiếm COM. Một lần bấm tạo một inference theo idempotency.
8. Kết quả thành công mặc định là tên lớn; điểm/Top3 chỉ sau bấm details, ba người khác nhau và score lấy từ backend. Không fake winner khi tie/no reference/model lỗi/MOCK.
9. Cả đăng ký, nhận diện và cà phê source=new đều hiện8 charts trước và trong khi đo; source=saved/result không chèn chart live không liên quan.
10. Consent bị thu hồi, reference thay giữa job, DB phục hồi, queue đầy, model timeout và chốt file chậm đều có trạng thái đúng, không chạy lặp hoặc gán sai người.
11. Timeline60/90/120/60, đường khí, PWM80, nút Hủy và quyền một owner thiết bị không đổi. Không đưa control phần cứng tùy ý vào User.
12. Không sửa raw/model/dev web, không gọi một identity score là xác minh đúng/sai hoặc phần trăm xác suất.

## 11. Căn cứ local

- [Frontend routes/menu](../product/frontend/src/App.tsx).
- [Capture/Measurement/Library/People/result hiện tại](../product/frontend/src/workflows.tsx).
- [Dashboard và readiness](../product/frontend/src/experience.tsx).
- [Biểu đồ và bật/tắt phiên](../product/frontend/src/live.tsx).
- [Đổi reference thủ công hiện tại](../product/frontend/src/person-reference.tsx).
- [Finalize và liên kết mẫu hiện tại](../product/backend/services/measurement.py).
- [Queue/gallery/REFERENCE hiện tại](../product/backend/services/ai.py).
- [API workflows và endpoint thay reference](../product/backend/api/workflows.py).
- [Adapter nhóm candidates theo person](../product/ai_extensions/legacy_models/runtime.py).
- [Rà soát phạm vi V2 cũ](RA_SOAT_PHAM_VI_ROBONOSE_WEB_V2.md): những mục về1:1, chọn tác vụ sau thu và nhiều reference đang dùng được thay bằng yêu cầu mới trong kế hoạch này.

Kế hoạch không phải báo cáo triển khai: chưa thay routes, backend, DB, UI, model hoặc dữ liệu; chưa chạy test/build để báo passed cho các thay đổi nêu trên.
