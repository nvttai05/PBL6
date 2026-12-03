# Product Stage 4 — Hồ sơ và dữ liệu

Ngày 02/12/2026. **Hoàn thành nghiệp vụ và migration phần mềm.**

Migration `0002_workflows` nối từ `0001_foundation`, thêm persons/device_sessions/measurements/odor_samples/inference_results; giữ users/auth_sessions/settings/system_logs. Không drop/reset/seed DB vận hành. Person có owner, code, tên, consent/status; một person nhiều sample. Query không tự liên kết reference. Admin quản lý toàn hệ thống; API ownership chặn user truy cập chéo bằng 404, quyền admin bằng 403.

Phân biệt measurement CREATED/CAPTURING/FINALIZING/PENDING_SYNC/COMPLETED/CANCELLED/FAILED; sample process_status/finalized; reference REGISTERED/QUERY/REVOKED; QC và ai_ready. Consent thu hồi vô hiệu reference tương ứng. Tên mẫu sửa trong DB không đổi UUID, technical folder hay raw. Tìm kiếm/lọc thư viện, phân trang API, lịch sử, dùng lại sample và export admin đã có.

Core giữ nguyên layout v2, raw schema và hash. Product lưu relative folder, raw SHA256, protocol/config snapshot, UUID mapping; thêm product-links manifest riêng. Không import dataset train/Pi/dev vào gallery. Simulation/emulation/hardware tách root và gallery theo mode; khi đăng ký mới person phải thuộc account đang đo, kể cả admin.

Startup có OS owner lease rồi đối chiếu measurement pending với export đã biết. COMPLETE/finalized/hash hợp lệ khôi phục sample/commit; partial/thiếu/sai hash đánh FAILED, nhả slot và giữ nguyên dữ liệu. Không tự resume/open thiết bị hoặc sửa raw/metadata sau crash. Hard crash trước finalized có thể chỉ còn raw phiên; cần người vận hành kiểm, không nhận là sample hoàn chỉnh.

Đã kiểm nhiều reference/person, auto name/custom name, rename giữ hash, ownership, consent, dùng mẫu cũ, migration lặp/bảo toàn account, restart sau file chốt trước DB sample commit và export sai. Kết quả ở [PRODUCT_FINAL_IMPLEMENTATION_REPORT.md](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md).
