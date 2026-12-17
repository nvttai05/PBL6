# Kế hoạch chọn mọi mẫu và xóa hồ sơ trên Product

Ngày 16/12/2026, Asia/Saigon. Trạng thái: **đã triển khai phần mềm và kiểm thử tách biệt theo yêu cầu tiếp theo của người dùng**. Xem [báo cáo triển khai](PRODUCT_LISTS_PROFILES_IMPLEMENTATION_REPORT.md) và [hướng dẫn chạy](PRODUCT_LISTS_PROFILES_RUN.md). Không thử xóa database vận hành hoặc mở COM trong đợt triển khai.

## 1. Phạm vi chốt

Thực hiện hai thay đổi nghiệp vụ và bổ sung cách trình bày danh sách theo yêu cầu mới:

1. Cho chọn mọi mẫu đã thu hoàn chỉnh, được phép truy cập và cùng chế độ để chạy nhận diện từ mẫu đã lưu.
2. Thêm xóa hồ sơ; phần hồ sơ chỉ có **Thêm hồ sơ — Đổi mẫu mùi đăng ký — Xóa hồ sơ**.
3. Thư viện/quản lý mẫu và các trang thống kê, quản lý danh sách tương tự phải **hiện danh sách ngay khi mở trang**. Tìm kiếm, bộ lọc và nút thao tác nằm trên; danh sách nằm dưới và cập nhật trực tiếp theo điều kiện. Không phải bấm Chọn mẫu hoặc mở một cửa sổ/dropdown mới nhìn thấy danh sách.

“Xác minh” trong yêu cầu lần này được hiểu là chức năng **Nhận diện danh tính** hiện tại. Không khôi phục xác minh1:1, không chọn người đích.

Không thêm khóa/mở khóa, ngừng sử dụng/khôi phục, màn hình thùng rác, chỉnh sửa thông tin danh tính hoặc các nghiệp vụ quản lý hồ sơ khác. Bỏ nút Thu hồi đồng ý khỏi trang hồ sơ; không thêm nút thay thế với cùng nghiệp vụ. Việc đồng ý lưu mẫu khi tạo hồ sơ vẫn được giữ.

Không đổi Gallery Z+BME, trọng số, preprocessing, rule BME, firmware, pha thu hoặc web dataset. Chỉ desktop.

## 2. Hiện trạng đã đối chiếu source

- `simple-workflows.tsx` gọi `/samples?status=QUERY`, nên mẫu REGISTERED và REVOKED bị loại trước khi hiển thị.
- Frontend lọc thêm finalized, COMPLETE và mode. API `/samples` hiện giới hạn100 bản ghi mỗi trang; chỉ bỏ QUERY chưa đủ bảo đảm chọn được mẫu cũ ngoài100 bản ghi đầu.
- Thư viện cũng chỉ đặt nút nhận diện/cà phê cho QUERY, cần đồng bộ với bộ chọn mới.
- Chưa có API DELETE hồ sơ. Trang People hiện có tạo hồ sơ, chọn mẫu đăng ký và Thu hồi đồng ý.
- Hồ sơ được liên kết bằng khóa ngoại từ Measurement/OdorSample. AI và lịch sử còn tham chiếu person_id; xóa cứng bản ghi ngay sẽ phá liên kết hoặc mất ý nghĩa lịch sử.
- Backend nhận diện đã loại chính query và reference có cùng raw hash; gallery chỉ dùng reference REGISTERED của hồ sơ ACTIVE, có consent, đúng owner/mode và tương thích pipeline.

## 3. Chọn mọi mẫu đã lưu

### 3.1 Điều kiện hiển thị

| Điều kiện mẫu | Được chọn? |
| --- | --- |
| QUERY, COMPLETE, finalized | Có |
| REGISTERED, COMPLETE, finalized | Có |
| REVOKED, COMPLETE, finalized | Có |
| Mẫu còn lại sau khi xóa hồ sơ, COMPLETE, finalized | Có, trong quyền truy cập |
| ABORTED, ERROR hoặc chưa finalized | Không |
| Khác chế độ hardware/simulation/emulation đang dùng | Không |
| Ngoài quyền truy cập | Không |

Thu hồi tham chiếu chỉ có nghĩa mẫu không còn được dùng làm reference; không đồng nghĩa mẫu đo không thể làm query. Việc chọn một mẫu làm query không tự gán lại hồ sơ hoặc phục hồi tư cách reference.

Đổi mục đích query không làm mất kiểm tra hash/schema/protocol/input của AI. Mẫu đã chốt nhưng hỏng file vẫn phải trả lỗi thật khi chạy, không tạo điểm giả hoặc sửa raw.

### 3.2 API và giao diện

- Bổ sung bộ lọc tùy chọn vào GET `/samples`, ví dụ `eligible_for_inference=true`, áp dụng COMPLETE/finalized/current mode **trước phân trang**, giữ nguyên kiểm tra quyền. Khi không truyền cờ, thư viện quản lý vẫn xem được các trạng thái cũ.
- Trang Nhận diện và Cà phê dùng cùng bộ chọn mẫu đủ điều kiện, không lọc reference_status.
- Giữ giao diện đơn giản: ô tìm tên và nút thao tác ở trên, các dòng mẫu luôn hiện sẵn bên dưới, phân trang khi cần; không thêm selector trạng thái/mục đích/model vào luồng nhận diện. Không dùng dropdown để giấu toàn bộ danh sách mẫu.
- Mẫu đang chọn được giữ khi tìm kiếm/chuyển trang; mẫu mở qua URL từ thư viện được tải riêng theo ID và kiểm điều kiện, không phụ thuộc nó có nằm trong100 mẫu đang tải hay không.
- Khi lựa chọn không còn hợp lệ hoặc không được phép, báo rõ và không gửi chạy AI trên một ID ẩn còn sót.
- Đồng bộ nút nhận diện/cà phê trong chi tiết thư viện: mọi mẫu hoàn chỉnh đủ điều kiện đều mở được trang tương ứng, gồm REGISTERED/REVOKED.
- Không yêu cầu phần cứng đang bật để phân tích mẫu đã lưu. Mode lấy từ cấu hình hệ thống; lỗi polling thiết bị không được khiến bộ chọn trộn mode.

### 3.3 Khi query đồng thời là reference

Giữ loại self và raw trùng khỏi gallery **trước chuẩn hóa điểm**. Không cho mẫu tự so với chính nó rồi nhận điểm cao giả.

Nếu không còn reference khác phù hợp: báo chưa có mẫu tham chiếu khác để nhận diện. Không fallback sang self-match. Thông báo ngắn khi chọn mẫu reference: “Mẫu đang chọn sẽ không được dùng làm tham chiếu cho chính lượt nhận diện này.”

Không ép hai web ra cùng kết quả nếu gallery khác. Gallery Z phụ thuộc tập reference hiện hành; đây là hành vi hiện hữu, không thay trong phạm vi này.

### 3.4 Hiển thị danh sách trực tiếp trên toàn bộ các màn hình tương tự

**Bố cục thống nhất:**

```text
TÊN TRANG / SỐ LƯỢNG

[Tìm kiếm…]  [Bộ lọc phù hợp]  [Thao tác chính nếu có]

Tên mẫu / hồ sơ        Thời gian        Trạng thái       Thao tác
────────────────────────────────────────────────────────────────
Mẫu A                 …                …                Xem
Mẫu B                 …                …                Xem
Mẫu C                 …                …                Xem

Hiển thị 1–20 / 135 kết quả                     [Trước] [Sau]
```

Ngay khi vào mục quản lý, hệ thống tự tải và hiển thị danh sách; mặc định không tìm kiếm và không lọc thêm ngoài quyền/chế độ/điều kiện của chức năng. Không có bước Bấm Chọn mẫu để mới thấy các bản ghi.

| Màn hình | Cách trình bày sau sửa |
| --- | --- |
| Thư viện mẫu User / Quản lý mẫu Admin | Bảng mẫu hiện ngay, tìm tên và bộ lọc loại mẫu phía trên; bấm một dòng hoặc Xem để mở chi tiết |
| Nhận diện / Cà phê → Dùng mẫu đã lưu | Danh sách mẫu đủ điều kiện hiện ngay, tìm kiếm phía trên; chọn một dòng rồi bấm nút nhận diện/cà phê, không mở dropdown mẫu |
| Hồ sơ → Đổi mẫu đăng ký | Khi mở phần đổi mẫu, thấy ngay mẫu hiện hành và danh sách ứng viên bên dưới; tìm kiếm áp dụng thẳng vào danh sách, chọn dòng rồi Đặt làm mẫu đăng ký |
| Hồ sơ danh tính User/Admin | Các hồ sơ hiện ngay; tìm tên ở trên, thao tác Đổi mẫu đăng ký/Xóa trên từng dòng; không thêm nghiệp vụ quản lý hồ sơ ngoài phạm vi đã chốt |
| Lịch sử lượt đo, danh sách tài khoản, nhật ký và các màn hình thống kê có danh sách tương tự | Hiện các dòng dữ liệu ngay; tìm kiếm/lọc phù hợp đặt phía trên và áp dụng vào danh sách bên dưới, không phải mở một bộ chọn để xem dữ liệu |

Các trang đã hiển thị bảng/danh sách trực tiếp sẽ được giữ cách đó và đồng bộ vị trí thanh công cụ, trạng thái tải/rỗng, phân trang khi cần. Không biến dashboard tổng quan thành trang chứa tất cả danh sách; các khối Hoạt động gần đây vẫn có thể giữ bản rút gọn và liên kết Xem tất cả. Không tạo thêm báo cáo, biểu đồ hoặc nghiệp vụ thống kê mới.

**Hành vi tìm kiếm và lọc:**

- Gõ tìm kiếm tự cập nhật danh sách sau khoảng250–300ms; thay bộ lọc áp dụng ngay, không cần nút Áp dụng hoặc bấm Chọn mẫu thêm lần nữa.
- Tìm kiếm và bộ lọc kết hợp với nhau. Khi điều kiện đổi, trở về trang đầu; xóa từ khóa/bỏ lọc trả về toàn bộ danh sách trong phạm vi được phép.
- Thực hiện tìm/lọc trên toàn bộ tập dữ liệu được phép **trước phân trang**, không chỉ lọc những dòng đã tải trên trang hiện tại. Phản hồi cũ đến chậm không được ghi đè kết quả tìm kiếm mới.
- Hiển thị số kết quả khớp và khoảng bản ghi đang xem. Nếu có số tổng toàn hệ thống hoặc toàn tài khoản, ghi nhãn rõ để không nhầm với số kết quả đã lọc. Thống kê mô tả chính danh sách đang xem phải dùng cùng bộ lọc, không tính từ riêng một trang dữ liệu.
- “Hiện full list” là danh sách có sẵn để xem và duyệt hết, **không phải tải hàng nghìn dòng vào một trang**. Dùng phân trang rõ ràng khi dữ liệu nhiều; không âm thầm dừng ở100 bản ghi.
- Bấm dòng mẫu để mở chi tiết không làm mất từ khóa, bộ lọc và trang đang xem khi quay lại. Trong bộ chọn, dòng đang chọn có dấu/viền rõ; tìm kiếm không tự chuyển lựa chọn sang một mẫu khác hoặc tự chạy AI.
- Có trạng thái Đang tải, Chưa có dữ liệu, Không tìm thấy kết quả và Lỗi tải với Thử lại phù hợp. Không dùng thêm popup để hiển thị danh sách; xác nhận xóa hồ sơ vẫn chỉ có một bước như mục4.3.
- UUID/hash/thông số kỹ thuật nằm ở chi tiết, không nhồi thêm vào mỗi dòng mặc định. Bảng desktop có tên, thời gian, trạng thái và thao tác đủ đọc; không thêm cột không phục vụ chọn/quản lý.

Quy tắc này áp dụng cho **danh sách dữ liệu**; các dropdown bộ lọc ngắn như Loại mẫu/Trạng thái vẫn có thể giữ. Không thay toàn bộ input lựa chọn đơn giản thành bảng nếu không phải màn hình duyệt danh sách.

## 4. Hồ sơ chỉ gồm ba thao tác

### 4.1 Thêm hồ sơ

Giữ form tên và đồng ý lưu mẫu, mã kỹ thuật tự sinh. Hồ sơ vừa tạo từ trang đăng ký tự được chọn như hiện tại. Không mở rộng trường thông tin hoặc tạo thêm bước.

### 4.2 Đổi mẫu mùi đăng ký

Giữ chức năng hiện có, đổi cách hiển thị theo mục3.4: mở hồ sơ → thấy mẫu hiện hành và danh sách mẫu phù hợp đã hiển thị sẵn → chọn một dòng → Đặt làm mẫu đăng ký. Không cần mở dropdown Chọn mẫu để mới xem được các mẫu.

- Chỉ thay reference của đúng người/cùng mode, giữ raw và lịch sử mẫu cũ.
- Không cho gán mẫu đang liên kết với người khác để tránh đổi nhãn danh tính âm thầm.
- Tự chuẩn bị AI sau khi thay; trạng thái chuẩn bị hiển thị ngắn. Đưa thao tác thử lại AI vào phần chi tiết khi có lỗi, không thêm thành một chức năng quản lý hồ sơ chính.
- Đăng ký bằng thu mới vẫn tự liên kết/thay mẫu như hiện hành, không bắt vào đây để chọn lại.

### 4.3 Xóa hồ sơ

Mỗi dòng hồ sơ có **Đổi mẫu đăng ký** và **Xóa hồ sơ**. Nút thêm nằm ở đầu trang. Không còn nút Thu hồi đồng ý hoặc Khôi phục.

Luồng: bấm Xóa → một xác nhận có tên người → xóa thành công thì hồ sơ biến mất khỏi danh sách, dropdown đăng ký và gallery của các lần nhận diện mới.

Nội dung xác nhận: **“Xóa hồ sơ [Tên]? Hồ sơ sẽ không còn dùng để nhận diện. Các mẫu đo và lịch sử vẫn được giữ.”**

Hồ sơ đã thu hồi từ phiên bản cũ cũng được xóa bằng cùng thao tác; không tự kích hoạt lại, không thêm màn hình phục hồi. Việc xóa hồ sơ này không tự đổi các mẫu cũ thành REGISTERED.

### 4.4 Cách lưu dữ liệu khi xóa

Thực hiện xóa khỏi hoạt động bằng trạng thái `DELETED`, không xóa cứng hàng Person đang có liên kết. Đây là chi tiết bảo toàn dữ liệu, không có chức năng lưu trữ/khôi phục mới trên giao diện.

Trong một transaction:

1. Kiểm tra login/CSRF và quyền owner hoặc Admin.
2. Nếu hồ sơ đang có lượt đăng ký ở CREATED/CAPTURING/FINALIZING/PENDING_SYNC: trả409, yêu cầu hoàn tất hoặc hủy lượt trước. Không tự hủy lượt hay điều khiển phần cứng.
3. Đặt Person.status=DELETED, consent=false.
4. Ngừng dùng các reference REGISTERED liên kết hồ sơ ở mọi mode, đặt REVOKED và ai_ready=false. Giữ reference_person_id để đọc lịch sử; không xóa raw, folder hoặc artifact.
5. Ghi audit PERSON_DELETED và commit. Nếu lỗi thì rollback toàn bộ.

Sau xóa:

- GET danh sách hồ sơ mặc định loại DELETED ở cả User/Admin; không thêm bộ lọc Xem hồ sơ đã xóa.
- Các đường đổi mẫu, PATCH hồ sơ hoặc đăng ký mới không được phục hồi DELETED qua API cũ.
- AI đang xếp hàng/chạy phải kiểm lại trạng thái trước dùng gallery và trước commit; kết quả có reference vừa xóa trong lúc chạy trả trạng thái không còn khả dụng, không công bố thành kết quả mới hợp lệ.
- Kết quả cũ và tên người trong lịch sử vẫn đọc được theo quyền. Không sửa hồi tố điểm hoặc giả rằng kết quả cũ chạy với gallery mới.
- Mẫu đo của hồ sơ vẫn có thể chọn làm query theo mục3; nó không tự trở thành reference của danh tính đã xóa.

Endpoint đề xuất: `DELETE /persons/{id}`, trả200 JSON phù hợp helper API hiện có. Yêu cầu lặp lại trên hồ sơ đã xóa cùng quyền trả thành công mà không tạo tác dụng phụ mới; ngoài quyền trả404. Không thêm endpoint restore hoặc purge.

Status là chuỗi trong schema hiện tại, nên có thể dùng DELETED mà không đổi cấu trúc bảng. Khi triển khai phải kiểm schema thực tế trước khi kết luận có cần migration; không reset DB hoặc tự sửa hồ sơ hiện có.

## 5. Thứ tự triển khai

1. Backend: lọc mẫu đủ điều kiện trước pagination; DELETE hồ sơ và chặn tái kích hoạt/đổi mẫu của DELETED; kiểm lại AI đang chạy. Bổ sung tìm kiếm/lọc/phân trang và số kết quả cho các API danh sách tương ứng khi còn thiếu, không phá hợp đồng các nơi đang gọi.
2. Frontend: danh sách mẫu hiển thị trực tiếp và liên kết từ thư viện; People giữ đúng ba thao tác, xác nhận xóa và cập nhật các nơi chọn hồ sơ. Đồng bộ thanh tìm kiếm/bộ lọc phía trên và danh sách phía dưới cho các màn hình ở mục3.4.
3. Kiểm thử bằng DB/data tạm, simulation/mock và fixture AI khi cần. Không dùng hồ sơ thật để thử xóa, không mở COM hoặc restart phiên hardware đang chạy.
4. Build production, cập nhật hướng dẫn/báo cáo và ảnh desktop. Chuyển bản backend đang chạy sau khi người dùng kết thúc phiên an toàn.

File chính dự kiến: `product/backend/api/workflows.py`, `product/backend/services/ai.py` nếu cần bổ sung kiểm commit, `product/frontend/src/simple-workflows.tsx`, `workflows.tsx`, `person-reference.tsx`, `App.tsx` cho các trang quản lý tài khoản/nhật ký, `experience.tsx` nếu cần đồng bộ liên kết thống kê và các test Product tương ứng. API hiện nằm trong `product/backend/main.py` chỉ được điều chỉnh tìm/lọc/phân trang nếu màn hình liên quan cần. Không thay model runtime hoặc manifest pipeline cho các thay đổi này.

## 6. Nghiệm thu

- `sample1_2026-12-15` REGISTERED và `Tai_xacminh_02` REVOKED xuất hiện trong bộ chọn nếu vẫn COMPLETE/finalized/cùng mode/đúng quyền; kiểm bằng fixture tương đương, chỉ đọc đối chiếu dữ liệu thật.
- Tìm/chọn được mẫu ngoài100 bản ghi đầu; mở ID từ URL không bị mất lựa chọn. ABORTED/khác mode/khác tài khoản không lọt vào danh sách hợp lệ.
- Mở Thư viện mẫu/Quản lý mẫu là thấy ngay các dòng mẫu, không cần bấm Chọn mẫu hoặc mở cửa sổ danh sách. Các bộ chọn mẫu nhận diện/cà phê/đổi mẫu đăng ký cũng hiển thị danh sách sẵn khi vào đúng chức năng.
- Tìm kiếm/lọc áp dụng trực tiếp vào danh sách; kết hợp điều kiện đúng, tự về trang đầu, không dùng phản hồi cũ ghi đè tìm kiếm mới. Có thể duyệt hết dữ liệu được phép, số kết quả và phân trang đúng; quay từ chi tiết về không mất điều kiện đang xem.
- Các trang quản lý/lịch sử/thống kê danh sách tương tự dùng cùng nguyên tắc ở mục3.4. Không nhồi toàn bộ danh sách vào dashboard tổng quan, không bổ sung nghiệp vụ hồ sơ hoặc báo cáo mới.
- Mẫu REGISTERED làm query không tự match; REVOKED làm query không bị kích hoạt lại. Không còn reference khác phải báo đúng trạng thái.
- Thêm hồ sơ, đổi mùi đăng ký, xóa hồ sơ chạy được. Giao diện không có thêm khóa/mở khóa/thu hồi/khôi phục/sửa thông tin.
- Hủy xác nhận xóa không thay dữ liệu. Xóa hồ sơ có mẫu làm hồ sơ biến mất và loại khỏi gallery; raw/hash/history và hồ sơ khác không đổi.
- Xóa khi đang thu đăng ký bị chặn; gọi lặp, truy cập ngoài quyền, API sửa/đổi mẫu sau xóa đều được xử lý đúng.
- Xóa giữa lúc AI đang chạy không cho commit một kết quả mới còn dùng danh tính đã xóa. Lịch sử cũ vẫn đọc được và được phân biệt với kết quả sau xóa.
- Frontend tests, TypeScript, production build và E2E desktop liên quan đạt. Không kiểm thử bằng xóa dữ liệu vận hành, không sửa firmware hoặc nghiệm thu mobile.
