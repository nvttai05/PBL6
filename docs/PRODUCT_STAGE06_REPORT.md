# Product Stage 6 — Giao diện User/Admin

Ngày 02/12/2026. **Hoàn thành giao diện nghiệp vụ trên layout Stage1.**

User: dashboard số liệu DB, trạng thái/live chart, hồ sơ/consent, đăng ký nhiều mẫu, query xác minh/nhận diện, cà phê, tracker/countdown/chỉ dẫn, hủy, thư viện tìm/lọc/chọn mẫu cũ, đổi tên/thu hồi, tác vụ AI và lịch sử kết quả, tài khoản/hướng dẫn. Không giữ ComingSoon ở chức năng chính.

Admin: dashboard, khóa/mở account, quản lý person/reference/sample, export raw, trạng thái thiết bị/ACK/quality, open/warm-up/close, vệ sinh, timing, AI status, nhật ký, backup/download/restore vùng mới. User không có quyền điều khiển phiên admin. API kiểm quyền độc lập với route UI.

Giữ palette/layout/typography Stage1, tiếng Việt, responsive. Mode SIMULATED/EMULATED/HARDWARE và MOCK rõ. Kết quả AI ưu tiên thông báo/decision, thông tin hash/JSON để trong details. Null tạo khoảng trống đồ thị, không dùng 0. Có loading, empty, lỗi, thông báo thành công, trạng thái pending/finalizing/committed. Không có Save/WAIT_NAME bắt buộc hay Pause/Resume.

Đã sửa accessible label dropdown sau lỗi Playwright; thêm scroll vùng nav cho laptop thấp. TypeScript/production build/component tests và Edge E2E đã chạy. Browser kiểm desktop/mobile, không pageerror hoặc horizontal body overflow; ảnh/bằng chứng cuối ở [PRODUCT_FINAL_IMPLEMENTATION_REPORT.md](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md). Chưa nghiệm thu trên mọi browser, tablet hoặc thiết bị thật.
