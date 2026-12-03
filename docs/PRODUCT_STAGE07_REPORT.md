# Product Stage 7 — Kiểm thử và bàn giao

Ngày 02/12/2026. Phần mềm được kiểm bằng backend integration, frontend component, TypeScript/build, Microsoft Edge E2E và hồi quy dev. **Hardware/model thật vẫn CHƯA KIỂM.**

Các kịch bản bao gồm account/quyền, person, hai mẫu cùng người, one-Start query, auto/custom name, verify mới/cũ, identify/coffee MOCK, history, hủy nhiều pha, contention hai user, refresh/đóng tab, lỗi simulation/emulation, restart thật process test, admin/ownership và backup/restore.

Runner browser dùng DB/data/config/admin ngẫu nhiên riêng, process backend loopback riêng. Lượt đầu 21 test, lượt sau force-kill/restart backend test rồi kiểm đối chiếu measurement và OFFLINE, không mở lại thiết bị. Ảnh và JSON được giữ ngoài Git; runner dừng các server do nó tạo. Không dùng dữ liệu giả để thay kết quả hardware/model.

Đã phát hiện và sửa: race metadata replace trên Windows; SQLite backup connection chưa đóng trước dọn temp trên Windows; FAULT bị latch lại sau admin close; label dropdown cho automation/accessibility. Thêm kiểm test hồi quy phù hợp. OFF ACK được chờ đúng cơ chế core, không sửa snapshot để che trạng thái chưa xác nhận.

Scripts hỗ trợ setup/migrate/create-admin/start/backend/frontend/build/test/e2e/backup/restore và chọn Config. Đã migrate DB hiện tại, kiểm pip dependency, chạy start trên bản restore riêng, kiểm health/login/OpenAPI200, dừng server có application shutdown complete. CLI backup/restore không ghi đè DB live.

Kết quả cuối, đường bằng chứng và những giới hạn: [PRODUCT_FINAL_IMPLEMENTATION_REPORT.md](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md). Lệnh vận hành: [PRODUCT_RUN.md](PRODUCT_RUN.md). Hướng dẫn AI/hardware riêng đã có; không commit/push.
