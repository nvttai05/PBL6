# RoboNose Dataset S3 — hướng dẫn cho Codex

Đây là dự án PBL6. Người dùng đã duyệt kế hoạch và yêu cầu triển khai từng giai đoạn trên Windows, dùng VS Code + Codex. Đọc tài liệu trong workspace; không giả định có toàn bộ lịch sử chat.

## Thứ tự căn cứ

1. Yêu cầu mới nhất của người dùng trong phiên làm việc.
2. File này và `configs/project_target.json`.
3. `docs/KE_HOACH_ROBONOSE_DATASET_ESP32S3.md` đã cập nhật yêu cầu terminal/PWM 80%.
4. `docs/BAN_GIAO_ROBONOSE_ESP32S3.md` là đặc tả hệ Pi cũ. Source Pi và test S3 là tài liệu đối chiếu; các thông số cũ không tự trở thành cấu hình đích.

Nếu thấy thông tin mâu thuẫn, giữ yêu cầu mới và ghi chênh lệch trong báo cáo. Không tự chuyển sang thu độc lập/microSD hoặc tự chạy các pha liền nhau theo giờ.

## Web dev: bốn model đối sánh, duyệt 08/12/2026

Cập nhật 13/12/2026: người dùng duyệt chế độ so sánh nhiều pipeline trên desktop, bảng Top3 mẫu/điểm từng pipeline, không sửa layout/nghiệm thu mobile. Có13 mục registry:9 khả dụng nếu legacy cấu hình đủ;4 learned head DMS/MoE/reranker/multi-reranker giữ khóa vì thiếu feature/runtime gốc. Người dùng chọn tái dựng Gallery Z+BME15/57/28 và Fixed Z+BME8/66/26 theo tài liệu, bắt buộc ghi `USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY`; không khẳng định khớp benchmark gốc. Hai bản này dùng dependency V4 không lọc riêng; V4 MA3 và weights1/3 của E1/E2/E3 không đổi. Batch dùng common gallery trước normalization, cache riêng trong job, trace runtime. Xem `docs/DEV_MULTI_PIPELINE_RUN.md` và `docs/DEV_MULTI_PIPELINE_REPORT.md`.

Cập nhật 09/12/2026: người dùng duyệt thêm E1/E2/E3 với trọng số ngoài V3/V4/Features36 đều 1/3. Web dev có bảy lựa chọn, ensemble theo trial UUID, không suy danh tính từ tên. E1 cần 2/3 phiếu, đồng hạng abstain; E2 RRF k60; E3 gallery Min-Max gắn nhãn thử nghiệm, không phải xác suất. Preset ở `configs/dev_ensemble_profiles.json`; không tự tune weights. Gallery hữu hiệu chung, không fallback thiếu model. Trace giới hạn ở runtime riêng. Xem `docs/DEV_ENSEMBLE_RUN.md` và `docs/DEV_ENSEMBLE_IMPLEMENTATION_REPORT.md`. Chưa hiệu chuẩn fixed Z-score/threshold hoặc nghiệm thu accuracy mùi thật.

- Web thu data cũ có registry bốn lựa chọn: legacy_rescnn64, v3, v4, features36; chọn theo từng job đối sánh, không đổi predictor identity hoặc Product.
- Người dùng xác nhận WAIT_EXPOSURE có thể đã đặt mẫu 1–3 phút; Features36 vẫn dùng cửa sổ sát exposure/fallback đúng bundle, ghi baseline thực tế, không ép thành nền sạch.
- V4 được duyệt dùng MA3, đệm lặp biên, chỉ nhánh filtered trên model_input trước corrector. Tên phiên bản `light3_ma3_replicate_filtered.v1`; checkpoint chỉ ghi light3 và không có công thức gốc, không tuyên bố parity train hoặc parity với CLI V4 không lọc.
- Giữ nguyên weights/source bundle, raw, firmware và môi trường Product. Worker đối sánh dùng `.venv`, không sở hữu Serial. Chạy `scripts/run_robonose.py`, cấu hình registry `configs/dev_comparison_models.json`; xem `docs/DEV_FOUR_MODELS_RUN.md`.
- Bỏ chọn tất cả chỉ xóa lựa chọn trong trình duyệt, gồm mẫu đang ẩn; không xóa dữ liệu. Tìm kiếm mẫu có/không dấu, UUID/ngày/nguồn.

## Phạm vi product được duyệt ngày 02/12/2026

Cập nhật Product16/12/2026: đã triển khai kế hoạch `docs/KE_HOACH_CHON_MOI_MAU_VA_XOA_HO_SO_PRODUCT_20261216.md`. Danh sách mẫu/nhận diện/cà phê/đổi reference hiện bảng sẵn, tìm kiếm trước phân trang,20 dòng/trang, số kết quả và URL giữ điều kiện; không giấu danh sách trong dropdown. Chọn query cho mọi COMPLETE/finalized đúng quyền/current mode, gồm REGISTERED/REVOKED; vẫn loại self/raw trùng, không phục hồi1:1. Hồ sơ UI chỉ thêm/đổi mẫu đăng ký/xóa; bỏ nút Thu hồi đồng ý, không restore/lock. DELETE person là DELETED + consent=false + revoke references mọi mode trong transaction, giữ raw/FK/history, chặn khi enrollment đang hoạt động và chặn phục hồi qua PATCH cũ. AI kiểm lại trước commit, không công bố kết quả mới dùng reference vừa xóa. API paged opt-in giữ mảng legacy; thống kê không đếm person DELETED. Không đổi model/runtime/firmware/dev, không mở COM/restart hardware, không thử xóa DB thật. Xem `docs/PRODUCT_LISTS_PROFILES_RUN.md` và `docs/PRODUCT_LISTS_PROFILES_IMPLEMENTATION_REPORT.md`.

Cập nhật triển khai Product 13/12/2026: User dùng `/app/enroll`, `/app/identify`, `/app/coffee`; bỏ yêu cầu mới VERIFICATION 1:1, giữ lịch sử. Mỗi trang cố định intent, không chọn mục đích/task/target. Enrollment tự link/thay reference cùng person/mode sau finalize hợp lệ trong transaction; hủy/lỗi giữ reference cũ, raw/lịch sử không xóa. Backend tự REFERENCE và tự IDENTIFICATION/COFFEE sau thu, job `auto:` durable/idempotent, chỉ phục hồi AI chứ không thu tiếp hoặc mở COM. Thu mới có8 biểu đồ; kết quả chính chỉ tên gần nhất, Top3 person/điểm sau Chi tiết kết quả. Product identity/reference dùng plugin `product.ai_extensions.gallery_z_bme:GalleryZBMEAI`, bản tái dựng Gallery Z+BME15/57/28, V4 không lọc, giữ cà phê legacy độc lập và artifact legacy. Pin hash/fingerprint, chuẩn bị lại registered references hợp lệ từ raw, không fallback. Chỉ desktop; không thay thiết kế/nghiệm thu mobile. Xem `docs/PRODUCT_SIMPLE_USER_RUN.md` và `docs/PRODUCT_SIMPLE_USER_IMPLEMENTATION_REPORT.md`; không tự mở COM hoặc restart phiên hardware đang chạy.

- Hệ thu/web dev bên dưới giữ quy trình thủ công. Hệ sản phẩm User/Admin có entry point riêng trong `product/`; không ghi đè dev hoặc gọi vòng qua HTTP API dev.
- Căn cứ sản phẩm: `docs/KE_HOACH_ROBONOSE_WEB_USER_ADMIN_V2.md`, `docs/RA_SOAT_PHAM_VI_ROBONOSE_WEB_V2.md` và prompt triển khai mới nhất. Prompt mới cho phép admin kết thúc phiên an toàn, dù không có nút Pause/Resume trong lượt đo.
- Công nghệ product: FastAPI, React/TypeScript/Vite, SQLite/SQLAlchemy/Alembic, HTTP polling; một process/owner thiết bị. Python riêng `.venv-product`; không thay `.venv` dev/core ESP32.
- Quy trình product sẽ tự gửi lệnh qua adapter sau ACK: BASELINE 60 s → WAIT_EXPOSURE 90 s (30+60, thu raw liên tục, van SAMPLE, PWM80) → EXPOSURE 120 s → RECOVERY 60 s → FINISH/name/NEXT nội bộ → finalized và DB commit. Đây là yêu cầu Stage 3, không đổi timer/phase owner của MCU.
- Registration nhập person trước Start; query tên tùy chọn, trống tự đặt `sampleN_YYYY-MM-DD`, không có màn hình chờ tên bắt buộc. UUID/layout kỹ thuật vẫn giữ. Hủy là ABORT lượt, không đồng nghĩa tắt bơm; lỗi/thoát/kết thúc phiên vẫn OFF.
- AI product chỉ chuẩn bị adapter và trạng thái, không tự chọn thuật toán/threshold/embedding hoặc sửa model. Raw và dữ liệu cũ không được sửa/xóa/di chuyển.
- Cập nhật theo yêu cầu ngày 04/12/2026: đã được phép tích hợp hai model dev hiện có vào Product qua `product/ai_extensions/legacy_models/`, giữ nguyên trọng số/preprocessing. Plugin dùng gallery Product, danh tính chỉ SIMILARITY_ONLY/RANKED_ONLY vì chưa hiệu chuẩn. Đã kiểm phần mềm bằng model thật/tín hiệu tổng hợp/emulation; không tự mở COM, đo vật lý, train hoặc chọn ngưỡng. Chạy theo `docs/PRODUCT_REAL_AI_RUN.md`; trạng thái mới tại `docs/PRODUCT_REAL_AI_INTEGRATION_REPORT.md`.
- Yêu cầu User UI mới 04/12: User được mở/đóng phiên từ tổng quan qua API chỉ open/close, có login/CSRF; không được đóng lượt đang đo của tài khoản khác (admin vẫn có quyền vận hành). Tổng quan có một đồ thị 5 đường với trục V/kΩ riêng; đăng ký và lượt ENROLLMENT có đủ 8 biểu đồ. Không mở COM/tác động tải khi triển khai; không thay quy trình pha, firmware hoặc AI.
- Yêu cầu mới nhất đã mở phạm vi **Stage 2–7 product**: triển khai phần mềm và kiểm thử simulation/emulation/MOCK, không mở COM, nạp firmware, bật tải hay đo vật lý. Stage 1 là mốc nền tảng; các chức năng thu hiện tại dùng adapter core thật, dữ liệu thử được tách khỏi hardware.
- Báo cáo từng Stage00–07 và tổng hợp ở `docs/PRODUCT_FINAL_IMPLEMENTATION_REPORT.md`; chạy theo `docs/PRODUCT_RUN.md`, tích hợp AI theo `docs/PRODUCT_AI_INTEGRATION.md`, chuẩn bị hardware theo `docs/PRODUCT_HARDWARE_PREPARATION.md`. Đã kiểm phần mềm simulation/emulation/MOCK; chưa nghiệm thu hardware/model thật.

## Yêu cầu đích đã chốt

- ESP32-S3 trực tiếp đọc cảm biến, điều khiển bơm/van và thời gian pha. Laptop Windows luôn kết nối USB, ghi dữ liệu và hiện số đo/biểu đồ/quality.
- A0 **TGS2602** thay MQ135 #1; A1 MQ3 #1; A2 MQ135 #2; A3 MQ3 #2. BME688 là cảm biến thứ năm.
- ADS1115: VDD 5 V, 0x48, single-shot single-ended, gain 2/3 FSR ±6.144 V, 128 SPS, count ×0.0001875 V; không có chia áp, không nhân đôi AO.
- ADS dùng bus GPIO10 SDA/GPIO11 SCL qua BSS138; BME bus GPIO8 SDA/GPIO9 SCL, 3.3 V, ưu tiên 0x77.
- GPIO5 PWM bơm, GPIO4 cuộn van; kênh HIGH là bật theo test hiện tại, kiểm lại board trước phần hardware.
- Van OFF/A → khí lọc. Van ON/B → đầu lấy mẫu. Đây là mapping đường ống người dùng đã xác nhận; không có đo lưu lượng/phản hồi vị trí van.
- Chạy chương trình thu hardware → khởi tạo kết nối/log → **tự bật bơm PWM 80%** → WARMUP/MONITOR. Không thêm nút Start Session hoặc opt-in bật bơm riêng mỗi lần. Demo/test không tác động tải.
- Bơm giữ 80% qua warm-up, tất cả các pha, WAIT, đặt tên và giữa lượt. Chỉ dừng khi quit/thoát chương trình hoặc lỗi cần dừng. Boot MCU/reset khi chưa có app vẫn OFF; reconnect trong phiên đã lỗi không tự chạy lại.
- Điều khiển bằng terminal; đồ thị live chạy song song. Input/Enter/notes không được chặn acquisition, writer, UI hoặc heartbeat.

## Chuỗi pha bắt buộc

| Trạng thái | Chuyển tiếp | Đường khí |
| --- | --- | --- |
| MONITOR | `start` → BASELINE | Đầu lấy mẫu |
| BASELINE | Hết 60 s → WAIT_EXPOSURE | Đầu lấy mẫu |
| WAIT_EXPOSURE | Chờ đặt mẫu rồi `expose` → EXPOSURE | Đầu lấy mẫu |
| EXPOSURE | Hết 120 s → WAIT_RECOVERY | Đầu lấy mẫu |
| WAIT_RECOVERY | `recover` → RECOVERY | Đầu lấy mẫu cho tới lúc nhận recover |
| RECOVERY | Đổi sang khí lọc, đếm 60 s → WAIT_FINISH | Khí lọc |
| WAIT_FINISH | `finish`, hoặc `extend <s>` | Khí lọc |
| Sau finish | `name Mau1`, notes tùy chọn, `next` → MONITOR | Khí lọc cho tới next |
| MONITOR sau next | Chờ `start` cho lượt mới | Đầu lấy mẫu |
| Bất kỳ | `quit` → OFF và đóng phiên | Khí lọc |

Mọi WAIT vẫn ghi raw với nhãn riêng, không cộng vào thời gian pha chính. Hết giờ không tự sang exposure/recovery. `finish`/`next` không reinit sensor hoặc phát ON bơm lại. Giữ lệnh mark/status/help/info/durations/abort theo đặc tả phù hợp. Lệnh sai trạng thái phải có lý do và không đổi trạng thái.

Tên có thể nhập sau finish bằng `name Mau1`; không bắt nhập trước start. UUID bất biến, trùng tên không ghi đè. COMPLETE chỉ nói quy trình đủ pha; chất lượng dữ liệu là trường đánh giá riêng.

Theo yêu cầu mới về tìm mẫu bằng folder: layout v2 dùng folder phiên
`Phien_HHMMSS_YYYY-MM-DD_<ID12>` và folder lượt
`Ten_mau_HHMMSS_YYYY-MM-DD_<ID12>`; UUID đầy đủ vẫn bất biến trong raw/metadata.
Chưa đặt tên dùng `Chua_dat_ten`; writer đổi folder khi nhận name, giữ raw và
thu liên tục. Chuyển folder dữ liệu cũ chỉ khi offline, có journal và kiểm hash;
không đổi nội dung file dữ liệu cũ. Không dùng tên folder để thay UUID trong protocol.

## Dữ liệu và kỹ thuật

- Giữ raw count/V/Ω, timing theo từng device, monotonic/boot ID/seq, pha/context, lỗi/null và cờ hợp lệ. Không fill lỗi thành 0 hoặc forward-fill. Không sửa/xóa đỉnh chỉ vì heuristic suspect.
- Dùng schema dataset mới và adapter nếu đọc dữ liệu Pi/ControlTest. Không đổi tên cột MQ135 cũ thành TGS để trộn dataset.
- Phân biệt baseline qua đầu lấy mẫu với recovery qua lọc. Log route, T/RH/P và PWM; có blank để khảo sát hiệu ứng đường khí.
- BME profile S3 test (300°C/100 ms, T2/H2/P4) khác profile Pi (320°C/150 ms, T8/H2/P4). Ghi rõ requested/applied/profile; chọn cấu hình thu chính sau pilot, không âm thầm trộn.
- TGS2602 chỉ thu AOUT; chưa có RL/mạch module/hiệu chuẩn để quy đổi ppm hoặc Rs.
- Một owner COM, một owner ADC/I2C, một writer. UI/analysis không khóa đường thu. Queue hữu hạn, checkpoint/flush/sync và OFF khi lỗi theo kế hoạch.
- Không dùng file BAT hoặc đổi ExecutionPolicy. Gọi trực tiếp `.venv\Scripts\python.exe` trên Windows.
- Giữ source Pi/test S3 làm tài liệu tham chiếu, không sửa dữ liệu thu cũ. Source S3 test trước gán TGS ở A2; đích mới ở A0.
- Không khẳng định build/test/hardware passed nếu chưa có lệnh và kết quả thật. Tách kiểm thử mock khỏi đo thực tế.

## Mốc triển khai hệ thu dev (tài liệu tham chiếu)

Giai đoạn `firmware_usb_serial_device`: thực hiện `stage03_input/PROMPT_03_FIRMWARE_USB.md`. Giữ demo và suite bước 02; dùng `python_exe`/Arduino CLI trong `configs/paths.local.json`. Source S3 chỉ đọc tại `stage03_input/reference_s3/RoboNose_ControlTest_v2_1`. Triển khai firmware dataset riêng, SerialDevice, protocol, mock tests và compile; xuất `runtime/STAGE03_REPORT.md`.

Trong bước 03 chưa mở serial thật, chạy chương trình cũ, nạp firmware hoặc bật tải. Có thể build/link generic S3 với profile PROVISIONAL_COMPILE_ONLY khi board thật chưa xác định; không suy board/flash/PSRAM/USB thật từ profile này. Không đổi môi trường/core. Chương trình hardware được viết ở bước này phải tự bật bơm 80% sau startup hợp lệ khi người dùng chạy thu thật sau này.

Nếu thiếu model board/source cũ, tiếp tục các phần chuẩn bị không phụ thuộc chúng, ghi UNKNOWN/NEEDS_INPUT. Không đoán PSRAM/flash/USB từ tên chung ESP32-S3.
