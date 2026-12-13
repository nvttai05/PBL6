# Báo cáo đơn giản hóa Product User và tích hợp Gallery Z+BME

Ngày 13/12/2026, Asia/Saigon. Căn cứ hai kế hoạch `KE_HOACH_DON_GIAN_HOA_WEB_USER_20261213.md` và `KE_HOACH_GALLERY_Z_BME_PRODUCT_20261213.md`, người dùng đã yêu cầu triển khai. Hướng dẫn thao tác và khởi động: [PRODUCT_SIMPLE_USER_RUN.md](PRODUCT_SIMPLE_USER_RUN.md).

## Kết quả triển khai

- Ba trang cố định `/app/enroll`, `/app/identify`, `/app/coffee`. Bỏ chức năng mới xác minh 1:1 khỏi menu, dashboard và API tạo lượt/tác vụ. Link cũ chuyển về trang phù hợp, có thông báo nếu đi từ VERIFICATION. Dữ liệu, purpose và kết quả lịch sử giữ nguyên.
- Đăng ký chỉ chọn/tạo hồ sơ rồi thu. Hồ sơ mới tự được chọn; không yêu cầu tên mẫu hay chọn mục đích. Hồ sơ đã có reference chỉ cảnh báo một dòng.
- Sau export finalized, kiểm summary/hash, đầu vào và consent, tạo mẫu mới và thay reference cũ cùng person/mode trong một transaction SQLite `BEGIN IMMEDIATE`. Ghi audit gồm các sample ID được thay. Không xóa raw, artifact, inference hoặc reference ở mode khác. Hủy/lỗi/input không hợp lệ không thay reference cũ.
- Backend tự chuẩn bị REFERENCE; query mới tự chạy IDENTIFICATION/COFFEE sau khi lưu. Không phụ thuộc tab trình duyệt. Job dùng idempotency key riêng `auto:` có lưu DB; client không được dùng prefix này. Khi backend khởi động lại, chỉ tác vụ AI tự động được đưa về hàng đợi, không tự mở Serial/tiếp tục đo.
- Nhận diện không chọn người đích. Có Thu mẫu mới và Dùng mẫu đã lưu. Kết quả chính in lớn tên gần nhất. Chi tiết mới hiển thị Top 3 người khác nhau, điểm và provenance. Nếu hòa Top1 thì không tự chọn danh tính. Không có xác suất hoặc ngưỡng xác nhận giả.
- Mọi trang thu mới và lượt đang thu đều có tám biểu đồ. Tổng quan giữ đồ thị chung năm đường và bật/tắt phiên. Giữ countdown, hướng dẫn pha, Hủy lượt và trạng thái lưu.
- Thư viện giữ quản lý mẫu/lịch sử, bỏ chọn task/target; query dẫn đến đúng trang nhận diện hoặc cà phê. Còn tính năng chọn lại mẫu đăng ký trong hồ sơ theo yêu cầu trước đó.
- Chỉ thay kiểu trình bày desktop; không triển khai hay nghiệm thu mobile trong lần này.

## Pipeline AI

Plugin mới: `product/ai_extensions/gallery_z_bme:GalleryZBMEAI`, worker riêng thuộc Product. Constructor nhận Settings thật. Dùng bundle và trọng số có sẵn, không gọi HTTP hoặc registry web dev, không sở hữu thiết bị.

| Nhánh | Representation/điểm |
| --- | --- |
| V3 | 64 chiều, cosine |
| V4 **không lọc** | 192 chiều, cosine theo fusion checkpoint |
| Features36 | 36 chiều, negative Euclidean |
| Near CNN | 64 chiều khi baseline sát exposure đủ điều kiện; dùng cho rule BME |

Gallery hợp lệ chung → population Gallery Z-score → `0.15×Z_V3 + 0.57×Z_V4 + 0.28×Z_F36` → rule BME đã duyệt → gộp theo person bằng mẫu có điểm cuối cao nhất. Rule dùng `robonose_s3.handoff_bme.combine` và tie policy dùng chung; không nhân bản một công thức khác. Trọng số E1/E2/E3 và V4 MA3 của web dev không bị thay.

Manifest pin byte hash của bundle, front, công thức chung và runtime Product; fingerprint nằm trong model version và từng artifact. `.gitattributes` bảo toàn byte của ba source được pin để Git trên Windows không tự đổi line ending. Cache representation tối đa256 mục, key raw hash + metadata hash + fingerprint; worker được nạp một lần. Payload IPC không gửi lại tất cả artifact cũ trong qc.

Reference cũ hợp lệ được chuẩn bị lại tự động từ raw, không dùng vector64 chiều legacy làm vector Gallery. Artifact mới lưu theo model version trong `qc.pipeline_artifacts`, giữ `qc.feature_artifact` cũ cho rollback. AI chỉ dùng reference đúng phiên bản, đúng owner/mode/consent, bỏ self/raw trùng và reference không tương thích. Hash raw/metadata được kiểm lại khi chạy, quyền/consent/reference được kiểm lại trước commit kết quả.

**Đây vẫn là bản tái dựng được duyệt**, `USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY`, `original_runtime_parity=false`, `calibrated=false`, `protocol_validated=false`. Chạy được không đồng nghĩa khớp runtime gốc hoặc benchmark mùi thật. Nhánh COFFEE giữ model/preprocessing cũ, status độc lập; không fallback sang legacy nếu Gallery lỗi.

## Cấu hình và môi trường

Đã cập nhật adapter và timeout120s trong `configs/product.local.json`, `configs/product.hardware.local.json` và `configs/product.ai.example.json`. File hardware giữ COM8, mode hardware và toàn bộ đường dẫn/timing/cổng hiện có. File local giữ simulation. Hai file local là cấu hình riêng của máy, bị Git ignore theo thiết kế. Manifest nằm trong package plugin, không thêm field Settings hoặc migration DB không cần thiết. Product example nền vẫn unconfigured.

`.venv-product` đã có đủ dependency; `pip check`: `No broken requirements found`. Không cài lại dependency, không thay `.venv` dev. Frontend production đã build vào `product/frontend/dist`.

**Không restart backend vận hành hoặc mở phiên thiết bị trong lúc triển khai.** Adapter mới có hiệu lực khi người dùng kết thúc phiên an toàn và khởi động lại backend bằng đúng config. Không coi việc sửa JSON là đã chuyển worker đang chạy.

## Kiểm thử và bằng chứng

- Bộ backend Product: **77 passed, 2 skipped**. Hai test330s là opt-in trong suite mặc định. Có kiểm replacement/cancel/consent/scope/hash, runtime thật trên fixture tổng hợp, chuẩn bị lại reference cũ, auto query, idempotency và recovery cùng job ID.
- Đã chạy riêng test Gallery330s opt-in: **1 passed trong333.84s**. Emulation đủ BASELINE60 → WAIT90 → EXPOSURE120 → RECOVERY60, tự lưu/link/REFERENCE thật rồi nhận diện query tổng hợp bằng reference vừa thu. Đây là emulator, không phải phần cứng hoặc nghiệm thu accuracy.
- Frontend: **20 tests passed**, TypeScript `--noEmit` và production build đạt.
- Edge desktop E2E mới: **1 passed** cho simulation/MOCK capture/replacement/automatic inference/cancel và **1 passed** cho Gallery thật trên ba hồ sơ tín hiệu tổng hợp, Top3/chi tiết/reload. Không mở Serial; DB và data tách trong runtime.
- Preflight plugin mới: REFERENCE, IDENTIFICATION, COFFEE đều READY, synthetic=false. Identity version `gallery_z_bme.product.reconstructed.v1:b7c456f73179a19e`; coffee `logistic_regression_v1:4a32c9e3f3ac4e98`.
- Các E2E cũ được cập nhật selector/expectation theo việc bỏ1:1, thay một reference và thêm tác vụ tự động; không dùng kỳ vọng cũ để ép Product quay về luồng cũ. Kết quả bổ sung bên dưới.
- E2E desktop User/Admin: **21 passed** trong `runtime/product/e2e/89c4968f37`; gồm đăng ký, thay mẫu, query tự đặt tên, chạy lại AI, hủy, scope nhiều tài khoản, reload/đóng tab, quản trị, fault/OFF, backup/restore. Hai test riêng đổi reference và điều khiển phiên User cũng đã passed trong `runtime/product/e2e/0c45dc652e`; lượt đó còn lỗi kỳ vọng số job cũ của test chính, đã sửa và chạy lại toàn bộ21 test. Không có lỗi E2E chưa xử lý trong các nhóm đã chạy.
- Sau tối giản IPC, chạy lại riêng Gallery: **5 passed, 1 skipped** (test330s đã chạy riêng trước đó). Không cộng các lượt chạy lại vào số lượng test độc lập.

Các lần test đầu bị sandbox chặn AI subprocess/esbuild hoặc còn kỳ vọng UI cũ được chạy lại sau khi khắc phục. Không coi các lượt lỗi đó là passed. Một hồi quy thật đã sửa: kiểm tra intent không được chặn MAINTENANCE nội bộ của Admin; public API vẫn không cho User tạo intent này.

Ảnh desktop, không phải kết quả đo mùi thật:

- [Đăng ký](assets/product_simple_user_20261213/enrollment.png)
- [Thu mẫu, tám biểu đồ](assets/product_simple_user_20261213/capture-eight-signals.png)
- [Đăng ký tự hoàn tất](assets/product_simple_user_20261213/enrollment-completed.png)
- [Tên gần nhất, model thật trên dữ liệu tổng hợp](assets/product_simple_user_20261213/identity-winner.png)
- [Chi tiết Top3](assets/product_simple_user_20261213/identity-top3.png)

Log và JSON runner đầy đủ nằm ở `runtime/product/simple_user_e2e/d8f131c9d2` (MOCK) và `runtime/product/simple_user_e2e/ff050415fe` (real weights/generated signals). Snapshot kiểm hash ở `runtime/product_simple_20261213/`.

## Phạm vi giữ nguyên và giới hạn

Không sửa firmware, weights/source bundle, source web dataset, dữ liệu đo cũ hoặc legacy AI source. Đối chiếu1425 file snapshot:1421 file không đổi;4 file session hiện đang ghi ở `data/hardware/2026-12-13/Phien_151441_2026-12-13_e8c717a645ab/session/` tiếp tục thay đổi trong lúc chương trình thu sẵn có chạy. `.writer.lock` đang bị giữ nên không đọc hash được. Vì vậy không khẳng định hash bất biến cho log/raw **đang ghi**; không có lệnh triển khai nào ghi vào session hardware này.

Chưa test vật lý, chưa hiệu chuẩn threshold, chưa xác nhận parity runtime gốc, không train/tune. Gallery Z phụ thuộc gallery nên thêm/thay/thu hồi người làm điểm thay đổi. Dữ liệu cũ thiếu/hỏng vẫn cần xử lý theo trạng thái lỗi, không được tự sửa raw. Các phiếu AI tự động bị lỗi có thể retry thủ công; không tự chạy lại vô hạn hoặc mở lại thiết bị.
