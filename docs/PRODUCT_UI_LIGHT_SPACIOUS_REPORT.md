# RoboNose — giao diện sáng và giảm mật độ nội dung

Ngày **03/12/2026**. Đã thực hiện hai kế hoạch người dùng chốt: chia lại nội dung theo mục đích từng trang và dùng vùng làm việc sáng với sidebar navy. Chỉ thay frontend và kiểm thử frontend; **không thay backend, API, database nghiệp vụ, core thu, firmware, model hoặc dữ liệu đo cũ**.

## Các thay đổi chính

| Khu vực | Kết quả |
| --- | --- |
| Tổng quan User | Còn trạng thái sẵn sàng, bốn chức năng lớn và tối đa3hoạt động gần đây. Bỏ hero lớn, thống kê dàn hàng, cảm biến chi tiết, AI chi tiết và biểu đồ khỏi dashboard. |
| Thẻ chức năng | Hai cột trên desktop, một cột trên mobile. Tên chức năng từ21px, mô tả17px, không ép bốn thẻ vào cùng hàng. |
| Theo dõi lượt đo | Trang riêng `/app/measurements/:identifier`. Start được chấp nhận thì mở trang này. Countdown lớn, instruction, tiến trình, Hủy, tự lưu và biểu đồ tập trung ở đây. |
| Chuyển trang khi đang thu | Chỉ hiện thanh trạng thái gọn và nút quay lại lượt đo; không chèn toàn bộ tracker lên mọi trang. Rời trang/refresh/đóng tab không điều khiển timer hay acquisition. |
| Giám sát cảm biến | Trang readonly `/app/monitor`. Tách cảm biến/tín hiệu và AI Engine; trong tín hiệu tách nhóm mùi5kênh và môi trường3đại lượng. |
| Biểu đồ | Tối đa hai cột desktop, một cột mobile; vùng đồ thị cao220px, số đo khoảng36px. Giữ nguyên null gap, không thay dữ liệu hay scale thành kết quả khác. |
| Đăng ký mẫu | Form thu là nội dung chính. Thêm hồ sơ và quy trình chi tiết mở theo nhu cầu; không nhúng thư viện và toàn bộ danh sách hồ sơ cùng lúc. |
| Hồ sơ | Có trang User `/app/persons` tái sử dụng API/handler hiện có. |
| Thư viện | Danh sách mẫu, chi tiết mẫu và lịch sử lượt đo được tách thành các chế độ xem. Khi mở mẫu thì ẩn phần tìm/chọn danh sách; có nút Chọn mẫu khác. Thống kê chuyển từ dashboard về đây. |
| Admin overview | Trạng thái vận hành, ba thống kê ngắn, lối vào quản trị và sự cố nếu có. Không chứa các biểu đồ/AI/config đầy đủ. |
| Trang thiết bị Admin | Bốn khu vực chọn riêng: Phiên thiết bị, Tín hiệu cảm biến, Thời gian đo, AI Engine. |

Các đường frontend mới chỉ trình bày dữ liệu/API có sẵn. Quyền User/Admin, một owner Serial, Start/Hủy, timing330giây, WAIT90/PWM80/route, finalized/DB commit và AI adapter giữ nguyên.

## Màu sắc và typography

- Nền làm việc `#F3F6FB`; thẻ/form/biểu đồ trắng.
- Sidebar navy `#142238`; chữ chính `#15243B`, chữ phụ `#52647A`.
- Primary cyan đậm `#0E7490`; AI indigo `#4F46E5`.
- Trạng thái dùng nền nhạt và chữ đậm; Simulation/Emulation/Hardware thật và MOCK vẫn rõ.
- Font Inter local giữ nguyên; body17px, nhãn/nút16px, metadata14px ở phần dữ liệu cần đọc.
- Countdown có khối navy riêng và số khoảng90px desktop/80px mobile để tập trung quan sát; phần còn lại của trang sáng.

Không thêm theme toggle, thuật toán hoặc nghiệp vụ. Minh họa công nghệ còn ở đăng nhập; không chiếm dashboard. Khi không đủ rộng, thành phần xuống hàng hoặc chuyển về trang chi tiết, không tiếp tục giảm chữ để nhồi nội dung.

## Source

Chỉnh sửa trong `product/frontend/`:

- `src/experience.tsx`: dashboard gọn, readiness, monitoring/device pages và nhóm biểu đồ.
- `src/workflows.tsx`: tracker đầy đủ/thanh gọn, trang đo riêng, chuyển trang sau Start, form đăng ký và các chế độ xem thư viện.
- `src/App.tsx`: route và điều hướng; chỉ gắn tracker gọn ở layout chung.
- `src/styles.css`: palette sáng, sidebar navy, typography và layout rộng.
- `src/components.tsx`: màu đường tín hiệu phù hợp nền trắng, khung SVG lớn hơn; giữ dữ liệu/null.
- `index.html`: theme-color sáng.
- `src/experience.test.tsx`, `e2e/product.spec.ts`, `e2e/visual.spec.ts`: kiểm thử bố cục và luồng mới.

Không thêm dependencies hoặc sửa môi trường backend. Không commit/push.

## Kiểm thử

| Kiểm tra | Kết quả |
| --- | --- |
| Frontend component tests | **10 passed** |
| TypeScript / production build | **PASS**, `tsc --noEmit && vite build`,46modules |
| E2E nghiệp vụ | **22 passed** =21ca User/Admin +1restart backend test |
| Browser review | **PASS**,55ảnh: desktop1440×1000, mobile390×844 và một ảnh laptop1366×768 |
| Kiểm mật độ | Dashboard không có hero/biểu đồ/AI chi tiết/thống kê; bốn chức năng2cột desktop/1cột mobile. |
| Kiểm biểu đồ | Nhóm mùi5chart, môi trường3chart;2cột/1cột, cao ít nhất220px. |
| Kiểm điều hướng | Start mở trang đo; về dashboard thấy thanh gọn, quay lại/refresh vẫn theo dõi; đóng tab không reset thu. |
| JS/layout | Không pageerror, không body overflow trong matrix; kiểm font nút/label/paragraph tối thiểu14px và tiêu đề chức năng ít nhất20px. |
| Bảo toàn | SHA256 **1.224 file** backend/core/firmware/models/data có trước tác vụ: **0 thay đổi/mất**. |

Các test trước về auth/quyền, hai reference cùng person, auto/custom name, reuse mẫu, verify/identify/coffee MOCK, rename giữ hash, hủy, hai user tranh trạm, fault/OFF, backup/restore vẫn qua. Backend/dev unit suite không chạy lại vì không sửa các phần này; không lấy kết quả cũ làm PASS mới.

Bằng chứng: `runtime/product/redesign/after_5c5cd1cb/results.json`, `screens/checks.json`; E2E ở `runtime/product/e2e/4fe9bdf612`; hash ở `runtime/product/ui_light_20261203/protected-after.json`. Đây là backend thật ở simulation với dữ liệu test cô lập và MOCK AI, không phải nghiệm thu phần cứng/model thật. Các server test được dừng sau khi kiểm tra.

## Ảnh giao diện

55ảnh đã lưu trong `docs/assets/product_light_20261203/`. Dữ liệu và timing16giây trong ảnh thuộc profile test rút ngắn; mặc định330giây của chương trình không đổi.

Dashboard User mới:

![Dashboard User nền sáng, bốn chức năng lớn](assets/product_light_20261203/user-dashboard-desktop.png)

Đối chiếu với [dashboard dark trước đó](assets/product_redesign_20261202/after/user-dashboard-desktop.png).

| Màn hình | Desktop | Mobile |
| --- | --- | --- |
| Tổng quan User | [Ảnh](assets/product_light_20261203/user-dashboard-desktop.png) | [Ảnh](assets/product_light_20261203/user-dashboard-mobile.png) |
| Đăng ký mẫu | [Ảnh](assets/product_light_20261203/enrollment-desktop.png) | [Ảnh](assets/product_light_20261203/enrollment-mobile.png) |
| Xác minh | [Ảnh](assets/product_light_20261203/verification-desktop.png) | [Ảnh](assets/product_light_20261203/verification-mobile.png) |
| Nhận diện | [Ảnh](assets/product_light_20261203/identification-desktop.png) | [Ảnh](assets/product_light_20261203/identification-mobile.png) |
| Cà phê | [Ảnh](assets/product_light_20261203/coffee-desktop.png) | [Ảnh](assets/product_light_20261203/coffee-mobile.png) |
| Trang theo dõi lượt đo | [Ảnh](assets/product_light_20261203/measurement-desktop.png) | [Ảnh](assets/product_light_20261203/measurement-mobile.png) |
| Giám sát | [Ảnh](assets/product_light_20261203/monitoring-desktop.png) | [Ảnh](assets/product_light_20261203/monitoring-mobile.png) |
| Hồ sơ User | [Ảnh](assets/product_light_20261203/user-persons-desktop.png) | [Ảnh](assets/product_light_20261203/user-persons-mobile.png) |
| Thư viện | [Ảnh](assets/product_light_20261203/library-desktop.png) | [Ảnh](assets/product_light_20261203/library-mobile.png) |
| Chi tiết và kết quả AI | [Ảnh](assets/product_light_20261203/ai-result-desktop.png) | [Ảnh](assets/product_light_20261203/ai-result-mobile.png) |
| Lịch sử lượt đo | [Ảnh](assets/product_light_20261203/measurement-history-desktop.png) | [Ảnh](assets/product_light_20261203/measurement-history-mobile.png) |
| Tổng quan Admin | [Ảnh](assets/product_light_20261203/admin-dashboard-desktop.png) | [Ảnh](assets/product_light_20261203/admin-dashboard-mobile.png) |
| Phiên thiết bị | [Ảnh](assets/product_light_20261203/admin-device-desktop.png) | [Ảnh](assets/product_light_20261203/admin-device-mobile.png) |
| Tín hiệu Admin | [Ảnh](assets/product_light_20261203/admin-signals-desktop.png) | [Ảnh](assets/product_light_20261203/admin-signals-mobile.png) |
| Timing Admin | [Ảnh](assets/product_light_20261203/admin-timing-desktop.png) | [Ảnh](assets/product_light_20261203/admin-timing-mobile.png) |
| AI Engine Admin | [Ảnh](assets/product_light_20261203/admin-ai-desktop.png) | [Ảnh](assets/product_light_20261203/admin-ai-mobile.png) |

Các ảnh login/register, tài khoản, hướng dẫn, quản lý user/person/sample, backup và nhật ký cũng nằm trong cùng thư mục; các chức năng được giữ và áp dụng palette/typography mới.

## Chạy

```powershell
.\scripts\product.ps1 -Action start -Simulation
```

Mở `http://127.0.0.1:8001`. Nếu server đang chạy, tải lại trình duyệt sau khi build. Không xóa database/cache tài khoản. Backend, model và dữ liệu hiện tại giữ nguyên. Chưa mở COM hoặc bật tải trong tác vụ này.
