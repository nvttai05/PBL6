# RoboNose Product — báo cáo redesign UI/UX

Ngày **02/12/2026**, Asia/Saigon. Đã triển khai trực tiếp frontend, build và chạy trên Microsoft Edge với backend thật ở chế độ simulation/MOCK. **Không đổi backend, API, database nghiệp vụ, firmware, model hoặc dữ liệu đo cũ.**

## Kết quả

Giao diện chuyển sang **RoboNose — AI-powered Electronic Nose System**, dùng ngôn ngữ AI Biometric Identification, Intelligent Sensor Monitoring và IoT Operations. Thay bố cục, typography, điều hướng, cấu trúc dashboard và cách sử dụng các chức năng, không chỉ thay màu.

| Trước | Sau |
| --- | --- |
| Xanh lá/kem, tên chức năng trừu tượng | Navy/cyan/indigo; Đăng ký mẫu mùi, Xác minh danh tính, Nhận diện danh tính, Phát hiện cà phê |
| Hai thẻ chức năng lớn, nhiều thông tin nền tảng | Bốn lối vào trực tiếp, hero minh họa mảng cảm biến/dấu vân tay mùi bằng SVG |
| Cỡ chữ nhỏ, canvas có giới hạn chiều rộng | Body16px, nhãn/nút/trạng thái chính14px, metadata12–13px; canvas dùng chiều rộng còn lại sau sidebar |
| Một trang danh tính gộp nhiều việc | Mỗi mục đích có đường dẫn/query rõ, lựa chọn Thu mẫu mới / Sử dụng mẫu đã lưu |
| Theo dõi lượt bằng thông tin ngắn | Countdown lớn mm:ss, tiến trình5bước, hướng dẫn pha, PWM/van, quality, năm chart, tự lưu và kết quả |
| Admin thiên về tài khoản/dashboard chung | Operations Center: Serial/mode/PWM/van/phase/heartbeat, sensor signals, AI, số liệu DB và nhật ký |
| Menu ngang dài trên điện thoại | Drawer có nút mở/đóng, Escape, đóng sau điều hướng; sidebar desktop có vùng cuộn riêng |

Không thêm nghiệp vụ, không thay trình tự đo hoặc quyền điều khiển. Timer/countdown/progress chỉ trình bày snapshot và cấu hình của backend; browser không sở hữu timer hoặc tự chuyển pha. 90 giây WAIT vẫn ghi raw, van SAMPLE/PWM80. COMPLETE, finalized/DB committed, QC và AI readiness tiếp tục độc lập.

## Design system

| Thành phần | Thiết kế |
| --- | --- |
| Background | `#0B1120` |
| Surface | `#151F32`, sidebar navy đậm |
| Primary | `#06B6D4`, cyan cho thu mẫu/thiết bị |
| AI | `#6366F1`, indigo cho khu vực phân tích |
| Success / Warning / Error | `#10B981` / `#F59E0B` / `#EF4444` |
| Text | `#F8FAFC`, secondary theo dải slate gồm `#94A3B8` |
| Font | Inter Variable, tự host, có glyph tiếng Việt; font monospace cho số đo, countdown và thông số |
| Controls | Tối thiểu44px, input48px, Start54px, focus ring rõ; select có chevron |
| Motion | Chỉ nhấn nhẹ trạng thái thu; tôn trọng prefers-reduced-motion |

Font được thêm bằng `@fontsource-variable/inter@5.3.0`, lock npm cập nhật. WOFF2 được bundle vào assets, không gọi Google Fonts/CDN lúc chạy. Giữ giấy phép Inter trong `product/frontend/public/INTER_LICENSE.txt`. Không thay dependencies backend. Thiết kế mặc định dark; chưa bổ sung nút light mode vì đây là lựa chọn tùy chọn của brief.

## Các màn hình đã làm

- Login/register: nhận diện thương hiệu AI/IoT, SVG minh họa, form rõ; giữ auth/session/CSRF cũ.
- User dashboard: hero, bốn chức năng, readiness trạm, năm cảm biến, AI status theo task, thống kê, live charts và hoạt động gần đây.
- Đăng ký: hồ sơ/consent trước Start, chọn person, tên tùy chọn, timeline đọc từ cấu hình và tự lưu.
- Xác minh/nhận diện: thu mới hoặc chọn mẫu cũ; chọn danh tính cho1:1, tên nút đúng tác vụ. URL giữ purpose/sample khi chọn mẫu và refresh.
- Cà phê: cùng hệ thống thiết kế, amber làm điểm nhấn; không dùng hình ảnh/ẩn dụ website đồ uống.
- Lượt đo: countdown lớn, tiến trình dựa trên snapshot, instruction, pump/valve command, quality, năm chart và trạng thái lưu. Hủy đặt gần đầu để không cần cuộn qua biểu đồ trên điện thoại. Trạng thái CREATED chưa được vẽ100% khi backend còn ở MONITOR.
- Thư viện/kết quả: tìm/lọc/phân trang, chọn mẫu cũ, rename/revoke/export, các card kết quả; thông tin hash/JSON trong details.
- Admin: thống kê account/person/sample/lượt đo gần nhất, Serial connection, PWM/van/phase/warm-up/heartbeat, tám đại lượng từ năm cảm biến, AI, log và cấu hình.
- Người dùng/hồ sơ/mẫu/thiết bị/timing/backup/log/account/help đều dùng chung token/layout/components mới.

“Có dữ liệu” của cảm biến chỉ phản ánh giá trị mới nhất khác null từ API; không tự khẳng định phần cứng healthy/đã hiệu chuẩn. Số lượt trên admin ghi rõ là tối đa100 lượt theo API hiện hữu, không giả làm tổng toàn bộ database. Van là trạng thái được lệnh, không phải phản hồi cơ khí.

Simulation, Emulation và Hardware thật có nhãn riêng. Loading không được gắn nhãn Hardware. AI chưa có model hiển thị “Chưa tích hợp model”; MOCK có nhãn và cảnh báo rõ, không sinh score/xác suất/danh tính giả. SVG trên hero được ghi là minh họa, không phải dữ liệu phân tích.

## Source thay đổi

| File | Vai trò |
| --- | --- |
| `product/frontend/src/experience.tsx` | Dashboard User/Admin, SVG, SensorHealth, AIEngine, Telemetry |
| `src/App.tsx` | Auth branding, layout/sidebar/mobile nav, route vào trang mới; giữ account/admin actions |
| `src/workflows.tsx` | Bố cục thu/chọn nguồn mẫu/tracker/progress và tên nút tác vụ; giữ request và nghiệp vụ API |
| `src/styles.css` | Token dark mode, typography, responsive và style cho toàn bộ trang |
| `src/components.tsx` | Icon công nghệ, chart grid/tông màu phù hợp nền tối; giữ null gap |
| `src/types.ts` | Bổ sung type config có sẵn trong response, không thêm trường API |
| `src/main.tsx`, `index.html` | Font local, title/meta/theme-color phù hợp |
| `package.json`, `package-lock.json`, `public/INTER_LICENSE.txt` | Inter5.3.0 và giấy phép |
| `src/experience.test.tsx`, `e2e/product.spec.ts`, `e2e/visual.spec.ts` | Test state trung thực, selector mới, matrix ảnh/UX |
| `scripts/product_ui_review.py`, `scripts/product_e2e.py` | Review cô lập và phân tách suite ảnh khỏi suite nghiệp vụ/restart |

Tái sử dụng auth context/API helper, cookie/CSRF, account/person/library/admin handlers, polling hook, Trace/Empty, route bảo vệ và backend protocol. Không sao chép core, không thay trạng thái database hoặc firmware để phục vụ thiết kế.

## Kiểm thử thực tế

| Kiểm tra | Kết quả lần cuối |
| --- | --- |
| Frontend component tests | **9 passed**, gồm raw/null/empty chart, SVG minh họa, sensor offline, model unconfigured/MOCK, loading và bốn lối vào |
| TypeScript | **PASS**, `tsc --noEmit` trong build |
| Production build | **PASS**, Vite7.3.8, 46 modules, font tiếng Việt được bundle |
| E2E nghiệp vụ | **22 passed**:21ca User/Admin +1ca restart process test; không skip/flaky |
| Browser matrix trước | **PASS**, 42ảnh, desktop1440×1000 và mobile390×844 |
| Browser matrix sau | **PASS**, 43ảnh, cùng kích thước + admin laptop1366×768 |
| Runtime JS / overflow / font | Không pageerror; body không tràn ngang ở các trang matrix; nút/label/paragraph task không dưới14px |
| UX mới | Chọn nguồn saved, chọn person/sample, xác minh, refresh giữ purpose/sample, drawer mobile/đóng bằng Escape đều qua |
| Bảo toàn source/data | SHA256 **1.191 file**, 0 file thay đổi/mất trong backend/core/firmware/models/data có trước redesign |

Backend/dev suite không chạy lại trong nhiệm vụ UI này; kết quả43backend và188dev+1skip trong báo cáo Stage7 là mốc bàn giao trước, không phải kết quả mới của redesign. E2E hiện tại chạy backend thật với simulation và MOCK, không thay response bằng kết quả giả để chụp ảnh.

Các lượt nghiệm thu:

- Trước: `runtime/product/redesign/before_7d6baab9`, matrix52.9s.
- Sau: `runtime/product/redesign/after_03c373a8`, matrix56.9s; `screens/checks.json` và `results.json`.
- E2E: `runtime/product/e2e/89bb8101aa`,21ca73.28s + restart1ca1.65s; tổng hợp `runtime/product/stage07_browser_results.json`.
- Hash: `runtime/product/redesign/protected-before.json`, `protected-after.json`.

Trong quá trình review, một lượt simulation `after_606c002a` bị core từ chối chốt checkpoint với `PermissionError/WinError5` khi replace `session/checkpoint.tmp` → `checkpoint.json`; lượt được đánh FAILED. Không sửa core hoặc che lỗi trên giao diện. Dữ liệu/log lỗi vẫn giữ trong runtime. Lượt review mới và E2E cuối đã qua; lỗi ghi file Windows quan sát được này cần theo dõi riêng ở phần vận hành, không kết luận đã sửa bằng redesign. Một lỗi font13px trên nút thu hồi hồ sơ cũng đã được test phát hiện và sửa14px.

## Ảnh trước/sau

Đã sao chép **85 ảnh** vào `docs/assets/product_redesign_20261202/`:42trước và43sau. Các ảnh dùng dữ liệu simulation và AI MOCK, không phải phép đo/nhận diện thật. Timeline16giây trong ảnh là profile test rút ngắn speed2 của runner; cấu hình mặc định backend330giây không đổi.

Xem [toàn bộ ảnh từng trang trên desktop và mobile](PRODUCT_UI_REDESIGN_SCREENSHOTS.md).

User dashboard trước:

![Dashboard User trước redesign](assets/product_redesign_20261202/before/user-dashboard-desktop.png)

User dashboard sau:

![Dashboard User AI/IoT sau redesign](assets/product_redesign_20261202/after/user-dashboard-desktop.png)

[Admin trước](assets/product_redesign_20261202/before/admin-dashboard-desktop.png) · [Admin sau](assets/product_redesign_20261202/after/admin-dashboard-desktop.png) · [Màn hình đo sau — desktop](assets/product_redesign_20261202/after/measurement-desktop.png) · [Màn hình đo sau — mobile](assets/product_redesign_20261202/after/measurement-mobile.png).

## Chạy và kiểm tra lại

```powershell
.\scripts\product.ps1 -Action start -Simulation
```

Mở `http://127.0.0.1:8001`. Các tài khoản và dữ liệu vận hành hiện hữu giữ nguyên. Nếu frontend dependencies của checkout chưa cập nhật, chạy `-Action setup` theo [PRODUCT_RUN.md](PRODUCT_RUN.md).

Các lệnh đã chạy trong nhiệm vụ:

```powershell
.\scripts\product.ps1 -Action build
.\scripts\product.ps1 -Action e2e
.\.venv-product\Scripts\python.exe scripts/product_ui_review.py before
.\.venv-product\Scripts\python.exe scripts/product_ui_review.py after
```

Frontend tests chạy bằng `npm.cmd test` trong `product/frontend`, Node portable trên PATH; `-Action test` vẫn hỗ trợ chạy cả backend và frontend như trước. Runner review tạo DB/config/data/admin test riêng, luôn mode simulation/MOCK, dừng server do nó tạo. Không chạy hardware, bật tải hoặc dùng dữ liệu vận hành để seed ảnh.

`before`/`after` là nhãn lượt chụp, không tự checkout hoặc khôi phục source. Bộ ảnh before bàn giao được chụp trước khi sửa frontend; chạy lại nhãn before với source hiện tại vẫn chụp giao diện hiện tại.

Không publish cloud, không commit/push. Các giới hạn hardware/model thật của Stage7 vẫn giữ nguyên; chỉ nghiệm thu UI trên Edge desktop/mobile emulation, chưa kiểm Safari/điện thoại vật lý.
