# Báo cáo tích hợp AI thật vào RoboNose Product

Ngày 04/12/2026, Asia/Saigon. Thực hiện theo yêu cầu tích hợp model web cũ vào web mới và `KE_HOACH_TICH_HOP_AI_CU_VAO_PRODUCT.md`.

## Kết quả triển khai

Đã tích hợp hai model hiện có vào User/Admin qua `plugin:product.ai_extensions.legacy_models:LegacyModelsAI`. Model chạy thật, không tạo kết quả mock thay cho suy luận. Gallery dùng các mẫu/hồ sơ của database Product; không nhập nhãn train hoặc kho references cũ vào tài khoản.

- Chuẩn bị reference: tạo embedding 64 chiều và lưu version/raw hash trong artifact JSON hiện có của sample.
- Xác minh: cosine với các mẫu được phép của person đã chọn, chọn mẫu gần nhất, trả SIMILARITY_ONLY.
- Nhận diện: xếp hạng mẫu gần nhất mỗi person trong gallery được service cho phép, trả RANKED_ONLY.
- Cà phê: chạy trích đặc trưng/phân loại cũ, trả DETECTED hoặc NOT_DETECTED. Thiếu dữ liệu trả UNAVAILABLE.
- UI hiển thị ứng viên theo person Product, cosine và cảnh báo chưa hiệu chuẩn; không hiển thị cosine thành xác suất. Đã sửa xuống dòng mã model dài trên mobile.

Không thay firmware, schema raw, trọng số, scaler hoặc thuật toán tiền xử lý core. Không thêm migration DB. Không mở COM, reset/nạp firmware hoặc bật tải trong lần triển khai này. Không commit/push.

## Những phần đã thay đổi

| Vùng | Thay đổi và lý do |
| --- | --- |
| `product/ai_extensions/legacy_models/` | Adapter, runtime, worker spawn riêng, manifest hash và lệnh preflight |
| `product/backend/services/ai.py` | Truyền Settings cho plugin built-in này, ánh xạ lỗi typed-status, thu hồi worker khi shutdown; không thay plugin ngoài |
| `product/backend/services/ai.py` | Chỉ đánh ai_ready khi kết quả REFERENCE vẫn SUCCEEDED sau kiểm tra thu hồi consent |
| `product/backend/config.py` | Thêm ai_model_dir và ai_cpu_threads có validation |
| `product/backend/requirements-ai.txt` | NumPy/PyTorch CPU cùng dependencies, ràng buộc backend lock hiện có |
| `scripts/product.ps1` | Thêm setup-ai; không cài AI bắt buộc vào setup nền tảng |
| `configs/product.ai.example.json` | Cấu hình model thật ở simulation, hardware tắt |
| `configs/product.local.json` | File local mới, cấu hình như mẫu AI; không ghi đè local có sẵn |
| Frontend experience/workflows/styles | Readiness, cảnh báo, tên ứng viên/điểm và wrap mã model; giữ thiết kế đã duyệt |
| Tests và `scripts/product_ai_e2e.py` | Fixture tổng hợp, real-weight integration/API/worker và browser riêng |
| Tài liệu/AGENTS/target | Cập nhật trạng thái theo yêu cầu mới; giữ các báo cáo Stage cũ làm lịch sử |

Các thay đổi giao diện sáng/giảm mật độ đã tồn tại trước lượt tích hợp này được giữ nguyên. Không quy toàn bộ working tree hiện có thành thay đổi của phần AI.

## Tiền xử lý và tương thích

ResCNN gọi trực tiếp prepare_trial và encoder loader từ code cũ: đúng 60 baseline/120 exposure, 1Hz, sáu kênh theo model.json, median cuối baseline, delta/log và center/scale cũ. Runner mới không gọi predict_identity của dev để lấy nhãn train, mà encode query/reference do Product cung cấp.

Coffee gọi trực tiếp predict_trial/extract_features của module cũ. Manifest Product ghim hash identity artifacts và coffee model, không ghi lại các file cũ. Khi identity thiếu/hỏng, coffee vẫn có readiness riêng và dùng acquisition contract trong manifest Product.

Đầu vào Product được kiểm finalized/COMPLETE/UUID/hash, protocol mặc định 60/90/120/60, clock speed 1 và profile thiết bị khớp S3. Không cắt gộp WAIT, sửa số điểm, fill null, nội suy hoặc fit scaler trên dữ liệu mới. Lượt timing tùy chỉnh vẫn giữ nguyên raw và nghiệp vụ thu; AI trả lý do từ chối nếu không tương thích.

Embedding và quyết định cà phê Product đã được so với runtime dev trên cùng fixture tổng hợp; embedding kiểm allclose rtol=1e-6, atol=1e-7. **Đây là parity với runtime cũ, chưa phải đối chiếu với source huấn luyện gốc**: nguồn train đầy đủ chưa có trong workspace.

## Worker và vòng đời

Một process con Windows spawn nạp Torch một lần, CPU threads mặc định 1, cache tối đa 256 embedding. Polling status chỉ đọc trạng thái, không chạy inference. Không có owner Serial trong worker AI. Request có ID và giới hạn 8MiB.

Queue Product giữ giới hạn 16; deadline nội bộ worker là 80% ai_timeout_s (mặc định 24/30 giây). Timeout/lỗi IPC kết thúc và join worker; không sinh worker thay thế vô hạn. Trạng thái tiếp theo là offline/chưa cấu hình, cần kiểm rồi restart backend. Đóng backend thu hồi worker sau khi station shutdown theo thứ tự sẵn có.

Reference dùng raw được kiểm hash và encode/cache, không tin mù quáng vector lưu trong DB. Service vẫn lọc owner/consent/mode/REGISTERED và loại self/hash trùng. Query không tự đăng ký reference. Không đổi reference_status khi chỉ chạy suy luận.

## Bằng chứng kiểm thử

Các lệnh chạy từ workspace trên Windows. Một số lệnh test cần chạy ngoài sandbox vì sandbox chặn named pipe/process của Windows hoặc esbuild; không có COM/tải vật lý trong các lần chạy này.

| Kiểm tra | Kết quả / bằng chứng |
| --- | --- |
| Backend Product cuối cùng | 57 passed, 1 test dài không bật, 98.04s; `runtime/product/real_ai_20261204/backend-final.xml` |
| Nhóm AI thật sau bổ sung test đồng thời acquisition và sai hash | 14 passed, 1 test dài không bật; `runtime/product/real_ai_20261204/ai-final.xml` |
| Chu trình emulation đủ 330s → finalized/DB → reference thật → coffee thật | 1 passed, 333.04s; `runtime/product/real_ai_20261204/emulated.xml` |
| Frontend Vitest | 11 passed; có test tên person/cosine và cảnh báo chưa hiệu chuẩn |
| TypeScript + production build | `npm run build` đạt, có `tsc --noEmit` |
| E2E hồi quy User/Admin simulation/mock | 21 luồng chính + 1 restart đạt; real-ai được skip trong runner mock; `runtime/product/e2e/c7e8eda281/` |
| E2E model thật trên fixture tổng hợp | 1 passed, 3.1s; không pageerror, không tràn desktop/mobile; `runtime/product/real_ai_e2e/c189dcd0b4/browser.json` |
| Preflight cấu hình local | 4 tác vụ READY, synthetic=false; identity calibrated=false |
| Dependency | `.venv-product` Torch 2.15.0+cpu, NumPy 2.4.6; pip check không lỗi |
| Bảo toàn source/data/model | 1.234 file trong robonose_s3/models/data/firmware, 0 hash thay đổi; protected-before/after trong thư mục báo cáo runtime |

Các test AI bao phủ parity với dev, reference động/người mới, self-match, gộp mỗi person theo mẫu gần nhất, sai timing/profile/flags/hash/protocol/finalized, thiếu hoặc sai artifact, worker riêng/timeout/shutdown, API và consent, cùng model thật chạy song song với acquisition emulator.

Lệnh tái chạy:

```powershell
.\.venv-product\Scripts\python.exe -m pytest tests/product --confcutdir=tests/product -q
.\.venv-product\Scripts\python.exe scripts/product_ai_e2e.py
.\.venv-product\Scripts\python.exe scripts/product_e2e.py
.\.venv-product\Scripts\python.exe -m product.ai_extensions.legacy_models.check
```

Test đủ 330 giây được tách opt-in để suite thường không kéo dài mỗi lần:

```powershell
$env:ROBONOSE_AI_FULL_PROTOCOL_TEST = '1'
.\.venv-product\Scripts\python.exe -m pytest tests/product/test_legacy_ai.py --confcutdir=tests/product -q -k full_emulated
Remove-Item Env:\ROBONOSE_AI_FULL_PROTOCOL_TEST
```

Test AI tự skip nếu máy chưa cài dependency AI tùy chọn. Máy nghiệm thu này đã cài và đã chạy model thật. Emulator và fixture tổng hợp không phải dữ liệu mùi thật hoặc bằng chứng accuracy.

Ảnh đã xem lại và lưu:

- [Kết quả desktop](assets/product_real_ai_20261204/real-ai-desktop.png)
- [Kết quả mobile](assets/product_real_ai_20261204/real-ai-mobile.png)
- [Trạng thái AI](assets/product_real_ai_20261204/real-ai-status.png)

## Giới hạn và bước tiếp theo

1. Chưa có ngưỡng hiệu chuẩn: không tự trả VERIFIED/NOT_VERIFIED/MATCHED/UNKNOWN từ điểm tương đồng. Không dùng độ chính xác trên train để đặt ngưỡng.
2. Chưa đánh giá accuracy trên protocol WAIT90 và người ngoài train/gallery. Cờ protocol_validated=false hiển thị đúng giới hạn đó; không chặn người vận hành thử thu để đánh giá.
3. Chưa kiểm hardware thật, độ ổn định USB/nguồn/van/bơm hay throughput thực khi vừa thu vừa AI. Người vận hành làm theo PRODUCT_REAL_AI_RUN.md và PRODUCT_HARDWARE_PREPARATION.md.
4. Lỗi dev cũ WinError5 khi ghi metadata và MCU fault host_off không được sửa trong phạm vi AI; không tuyên bố tích hợp model đã giải quyết hai lỗi đó.
5. Model identity vẫn được fit trên dữ liệu 9 nhãn cũ; gallery Product động không bảo đảm tổng quát hóa sang mọi người mới.

Hướng dẫn bật hardware, đăng ký person/reference, thu query độc lập và chạy từng task ở [PRODUCT_REAL_AI_RUN.md](PRODUCT_REAL_AI_RUN.md). Rollback bằng unconfigured + restart; giữ dữ liệu và lịch sử. Không có server test được để chạy sau nghiệm thu.
