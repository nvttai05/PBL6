# Product Stage 2 — Hardware Adapter

Ngày 02/12/2026. **Hoàn thành adapter phần mềm; chưa nghiệm thu hardware thật.** Yêu cầu mới Stage 2–7 thay giới hạn Stage 0–1 trong tài liệu lịch sử. Không mở COM, nạp firmware, bật tải, sửa core/model/dataset cũ.

`product/backend/adapters/hardware.py` tái sử dụng trực tiếp Session/HardwareEngine/SerialDevice/Recorder. Ba mode rõ ràng: simulation với core tạo raw, emulation với transport byte trong RAM, hardware chỉ khi cấu hình enable + cổng xác nhận. Không gọi HTTP API dev hoặc sao chép core.

StationService giữ một gateway và OS lease theo database; Recorder giữ lease theo data root/mode. Uvicorn một worker. Hardware dùng exclusivity COM của transport Windows; không tuyên bố đã kiểm physical contention. Frontend chỉ gọi API và polling.

Adapter đợi MONITOR sau startup, CONFIG hợp lệ, queue xử lý và ACK/state phù hợp trước khi chuyển tiếp. Hardware giữ nguyên preflight, heartbeat, timeout/fault latch và OFF của core. Đóng phiên đợi Session finished; không tự reconnect. UI phản ánh last reported PWM, valve command, phase, quality, writer, heartbeat/device info. Tín hiệu null giữ nguyên, không nội suy hoặc điền 0.

Simulation/emulation kiểm được open, start, WAIT, abort/name/next, bơm 80% qua lượt và OFF khi close. Đã kiểm ACK START bị mất, mất sample emulator, cảm biến ERROR/null và lỗi writer simulation. ERROR có thể xuất hiện trước OFF ACK, nên test đợi shutdown rồi kiểm OFF confirmed; không sửa projection để giả vờ bơm đã tắt.

Vệ sinh product dùng START → ABORT → WAIT_NAME/khí lọc có timer → name/NEXT. Giữ raw kỹ thuật ABORTED/CANCELLED, không reference. Đây là reuse trạng thái core, không thêm firmware phase hay Pause/Resume.

Kiểm thử: `tests/product/test_workflows.py`, `test_recovery_ai_backup.py`; kết quả tổng ở [PRODUCT_FINAL_IMPLEMENTATION_REPORT.md](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md). Chuẩn bị thử thật ở [PRODUCT_HARDWARE_PREPARATION.md](PRODUCT_HARDWARE_PREPARATION.md).
