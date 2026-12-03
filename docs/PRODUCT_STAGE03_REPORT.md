# Product Stage 3 — Thu mẫu tự động

Ngày 02/12/2026. **Hoàn thành điều phối và kiểm simulation/emulation; hardware chưa kiểm.**

StationService là owner workflow, worker riêng; browser không sở hữu timer. Mặc định BASELINE60 → WAIT_EXPOSURE30+60 → EXPOSURE120 → RECOVERY60 → FINISH/name/NEXT nội bộ. Backend dùng phase_elapsed_s thực trong snapshot, đợi trạng thái/ACK từng lệnh; pha chính vẫn do MCU/core điều khiển. WAIT_RECOVERY/WAIT_FINISH chỉ là chuyển tiếp, không yêu cầu thao tác người dùng.

90 giây WAIT vẫn thu raw, SAMPLE/van ON và PWM80; mốc 30 chỉ đổi hướng dẫn. Timer không reset khi refresh/đóng tab. Cấu hình tập trung, giới hạn 1–3600 giây, snapshot theo measurement, không thay lượt đang chạy. Clock tăng tốc chỉ ở simulation, không cho hardware speed khác 1.

Request Start có idempotency key, unique slot + mutex trạm. Double-click/retry cùng key trả cùng lượt; người thứ hai bị 409 khi bận. Registration cần person hợp lệ trước Start; query độc lập, tên tùy chọn tự sinh sampleN_date. Không Pause/Resume, không bắt nhập tên/Save sau đo. Hủy ABORT, giữ raw và không reference; bơm giữ vòng đời phiên. Admin kết thúc phiên/thoát app/lỗi vẫn đi qua OFF core.

Chỉ báo “Đã lưu” sau writer finalized, summary/hash hợp lệ và transaction tạo sample + kết thúc measurement đã commit. Windows reader đợi recorder finalized trước đọc metadata; đã sửa race đọc/replace metadata phát hiện khi emulation. Chốt file timeout 30 giây chuyển fault, không báo lưu giả.

Đã chạy toàn quy trình với timing mặc định 330 giây ảo ở speed20: intervals 60/90/120/60, raw WAIT liên tục và đúng PWM/route. Emulation chạy đầy đủ với profile rút ngắn, clock thực. Kiểm hủy BASELINE/WAIT_EXPOSURE/EXPOSURE/RECOVERY, idempotency, busy, writer fault và restart; browser kiểm refresh/đóng tab.

Kết quả và bằng chứng tổng hợp: [PRODUCT_FINAL_IMPLEMENTATION_REPORT.md](PRODUCT_FINAL_IMPLEMENTATION_REPORT.md). Không coi virtual time hoặc emulator là kiểm hardware.
