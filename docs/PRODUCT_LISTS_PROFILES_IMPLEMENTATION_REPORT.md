# Báo cáo triển khai danh sách mẫu và xóa hồ sơ Product

Ngày16/12/2026, Asia/Saigon. Căn cứ kế hoạch đã duyệt [KE_HOACH_CHON_MOI_MAU_VA_XOA_HO_SO_PRODUCT_20261216.md](KE_HOACH_CHON_MOI_MAU_VA_XOA_HO_SO_PRODUCT_20261216.md), gồm bổ sung hiển thị danh sách trực tiếp. Hướng dẫn chạy/thao tác: [PRODUCT_LISTS_PROFILES_RUN.md](PRODUCT_LISTS_PROFILES_RUN.md).

## Hành vi sau triển khai

1. Thư viện mẫu User và quản lý mẫu Admin hiện bảng ngay khi mở trang. Thanh tìm tên/loại mẫu phía trên, phân trang và số kết quả phía dưới. Không cần mở dropdown Chọn mẫu.
2. Nhận diện/Cà phê dùng danh sách tương tự, cho chọn mọi mẫu COMPLETE/finalized đúng quyền và cùng mode hệ thống, gồm QUERY, REGISTERED và REVOKED. Không còn bộ lọc cứng QUERY. Mẫu đã thay/thu hồi tham chiếu không bị hiểu nhầm là dữ liệu đo không thể phân tích.
3. Hồ sơ chỉ còn thêm, đổi mẫu đăng ký và xóa. Đổi mẫu hiển thị sẵn mẫu hiện hành và bảng mẫu phù hợp; tạo hồ sơ vẫn có xác nhận đồng ý lưu mẫu. Không có thêm khóa/mở khóa/khôi phục; bỏ nút Thu hồi đồng ý khỏi trang hồ sơ.
4. Xóa có đúng một xác nhận ghi tên người, hỗ trợ Không xóa/Escape trước khi gửi. Hồ sơ biến mất khỏi danh sách và gallery mới, raw/lịch sử vẫn giữ. Lỗi được hiển thị trong hộp xác nhận, không xóa giao diện trước khi server commit.
5. Danh sách hồ sơ, lịch sử lượt đo, tài khoản Admin và nhật ký được đồng bộ tìm kiếm/phân trang và hiển thị trực tiếp. Tổng quan vẫn là tóm tắt, không đưa tất cả danh sách vào dashboard.

Danh sách20 dòng/trang, tìm kiếm khoảng275ms, lọc áp dụng ngay trên server trước pagination. Số tổng trước lọc và số kết quả khớp được phân biệt. Từ khóa/điều kiện/trang giữ trên URL khi xem chi tiết rồi quay lại. Mẫu chọn từ URL được tải/kiểm riêng, không cần nằm trong20 hoặc100 bản ghi đầu. Chuyển trang/tìm kiếm không tự đổi mẫu đã chọn hoặc chạy AI.

Danh sách cập nhật nền khoảng5 giây, không bật lại spinner/khóa bảng ở mỗi lần làm mới nền. Phản hồi tìm kiếm cũ bị bỏ nếu đã có yêu cầu mới. Có trạng thái tải/rỗng/lỗi và Thử lại. Backend cũ chưa hỗ trợ paged sẽ hiện thông báo khởi động lại, không làm giao diện crash vì nhận array thay object.

## Backend và toàn vẹn dữ liệu

- `product/backend/lists.py` dùng response paged tùy chọn: `items,total,offset,limit,has_more`. Các endpoint cũ vẫn trả array khi không truyền `paged=true` để không phá các caller hiện hữu.
- `/samples?eligible_for_inference=true` lọc COMPLETE/finalized/current mode nhưng không loại reference_status. `/samples/{id}/eligibility` kiểm mẫu chọn trực tiếp từ URL. POST nhận diện/cà phê cũng chặn query khác mode. Quyền owner/Admin vẫn được áp dụng ở server.
- GET persons, measurements, admin/users, admin/logs hỗ trợ tìm kiếm/phân trang; các bộ lọc tương ứng kết hợp trước khi đếm/trả trang. UserView công khai tiếp tục được dùng cho tài khoản, không xuất password hash khi bỏ response_model array cố định.
- `DELETE /persons/{id}` yêu cầu login/CSRF, owner hoặc Admin. Cùng station lock và transaction `BEGIN IMMEDIATE` để không đua với tạo lượt đăng ký. Chặn CREATED/CAPTURING/FINALIZING/PENDING_SYNC của hồ sơ; không tự hủy lượt hoặc điều khiển thiết bị.
- Xóa đặt Person.status=DELETED/consent=false, chuyển reference REGISTERED liên kết thành REVOKED ở mọi mode và ai_ready=false. Giữ Person, reference_person_id, Measurement, artifact, inference và file đo để bảo toàn khóa ngoại/lịch sử. Audit PERSON_DELETED chỉ ghi một lần; yêu cầu lặp cùng quyền trả thành công.
- Danh sách/thống kê hồ sơ không đếm DELETED. PATCH cũ không được phục hồi hồ sơ đã xóa; đổi reference/đăng ký mới/chuẩn bị AI cũng không kích hoạt lại nó. Hồ sơ đã thu hồi từ bản cũ có thể xóa, không tự ACTIVE trở lại.
- AI commit dùng `BEGIN IMMEDIATE` và kiểm lại reference/person/consent/status. Nếu tham chiếu bị xóa trong lúc job chạy, kết quả mới thành UNAVAILABLE, không công bố tên người từ gallery đã hết hiệu lực. Kết quả lịch sử giữ nguyên snapshot, không sửa hồi tố điểm.
- Query trùng chính reference hoặc raw hash vẫn được loại khỏi gallery trước fusion. Không có reference khác thì NO_REFERENCE, không tự match. Chọn mẫu REVOKED làm query không biến nó thành REGISTERED.

Schema Person.status hiện là chuỗi, không có CHECK enum cần thay đổi; không cần migration cấu trúc hoặc reset DB. Chưa xóa/thay dữ liệu trong database vận hành để thử chức năng. Việc xóa chỉ được thực hiện trong các DB test riêng.

## File chính

- Backend: `product/backend/lists.py`, `api/workflows.py`, `main.py`, `services/ai.py`.
- Frontend: `lists.tsx`, `sample-picker.tsx`, `people.tsx`, `person-reference.tsx`, wiring trong `simple-workflows.tsx`, `workflows.tsx`, `App.tsx` và styles.
- Kiểm thử: `tests/product/test_lists_delete.py`, `lists.test.tsx`, `lists-profiles.spec.ts`; cập nhật selector E2E hiện hữu theo bảng thay dropdown. Runner `scripts/product_simple_e2e.py --lists` bổ sung dữ liệu riêng cho kiểm thử này.

Không sửa Settings/config phần cứng, firmware, môi trường dev, source web dataset, trọng số, bundle, công thức hoặc manifest pipeline AI. Đã kiểm hash tất cả file được pin trong manifest Gallery: **không có file thay đổi**. Không train/tune hoặc sửa preprocessing.

## Nghiệm thu phần mềm

| Kiểm tra thực chạy | Kết quả |
| --- | --- |
| `.venv-product python -m pytest tests/product -q` | **83 passed, 2 skipped**,179.44s |
| Frontend Vitest | **24 passed**,5 file |
| TypeScript `--noEmit` | Đạt |
| Vite production build | Đạt,53 modules; xuất `product/frontend/dist` |
| E2E User/Admin + đổi reference + điều khiển phiên | **23 passed**, desktop simulation/MOCK |
| E2E danh sách125 mẫu/25 hồ sơ + đổi mẫu/xóa/giữ raw | **1 passed**, desktop simulation/MOCK |
| E2E Gallery thật với bảng mẫu mới | **1 passed**, trọng số thật trên tín hiệu tổng hợp |
| `.venv-product python -m pip check` | `No broken requirements found` |
| `git diff --check` | Không có lỗi whitespace |

Hai test330s opt-in được skip trong suite mặc định; không chạy lại vì lần này không thay pha thu/model. Không tính chúng là passed của đợt này. Có cảnh báo Starlette về TestClient/httpx hiện hữu; không đổi môi trường chỉ để loại warning. Các lần chạy test lỗi do sandbox subprocess hoặc kỳ vọng selector cũ đã được sửa/chạy lại; bảng trên ghi các lượt thành công cuối.

Kiểm tra mới bao gồm: QUERY/REGISTERED/REVOKED đều hiện, chặn ABORTED/chưa chốt/khác mode/ngoài quyền, tìm xuyên125 mẫu, pagination/count đúng, giữ điều kiện khi quay từ chi tiết, chặn phản hồi tìm kiếm cũ, giữ lựa chọn khi tìm, xác nhận/hủy xóa, chống thiếu CSRF, quyền Admin/owner, không xuất password hash, chặn xóa lúc đang đăng ký, không phục hồi bằng PATCH, giữ raw hash/history/FK và chặn kết quả AI đang chạy dùng người vừa xóa.

Artifacts đầy đủ:

- Hồi quy23 E2E: `runtime/product/e2e/4a9b776f72`.
- Danh sách/xóa bản cuối: `runtime/product/simple_user_e2e/fcfea01705`.
- Gallery thật: `runtime/product/simple_user_e2e/aecd7a9a07`.

Các screenshot là dữ liệu giả lập;125 mẫu danh sách dùng fixture DB để kiểm tìm/lọc/phân trang, còn lượt đổi mẫu/xóa dùng file thu simulation qua core để kiểm raw thật của lượt thử. Không phải mẫu hardware hoặc bằng chứng accuracy.

## Ảnh giao diện desktop

- [Thư viện hiển thị sẵn](assets/product_lists_profiles_20261216/sample-library-visible.png).
- [Chọn mẫu gồm các trạng thái tham chiếu](assets/product_lists_profiles_20261216/saved-query-all-statuses.png).
- [Đổi mẫu đăng ký bằng danh sách trực tiếp](assets/product_lists_profiles_20261216/person-reference-visible-list.png).
- [Một bước xác nhận xóa hồ sơ](assets/product_lists_profiles_20261216/delete-profile-confirmation.png).
- [Nhật ký có tìm kiếm trực tiếp](assets/product_lists_profiles_20261216/filtered-system-log.png).

## Cài đặt và vận hành

Môi trường đã đủ dependency, không phát sinh package mới. Frontend đã build. Backend đang chạy chưa được tự restart và không mở COM trong đợt triển khai; cần người vận hành kết thúc phiên an toàn rồi chạy lại đúng config để nạp API mới. Hướng dẫn cụ thể ở [PRODUCT_LISTS_PROFILES_RUN.md](PRODUCT_LISTS_PROFILES_RUN.md).

Không nghiệm thu mobile hoặc phần cứng thật. Không thử xóa hồ sơ thật. Xóa/thay reference làm gallery thay đổi và có thể đổi điểm/thứ hạng Gallery Z+BME, đúng tính chất pipeline hiện hành; không phải điểm xác suất cố định. Không âm thầm chuyển model để giữ kết quả cũ.
