# Triển khai bốn model đối sánh trên web dev

Ngày 08/12/2026, Asia/Saigon. Đích là `robonose_s3`/web thu data cũ, không phải Product User/Admin. Đã triển khai/cài và kiểm phần mềm bằng tín hiệu tổng hợp; không mở COM, chạy tải, nạp firmware hoặc đánh giá accuracy mùi thật. Không commit/push.

## Kết quả

| Model | Pipeline hiệu lực | Điểm |
| --- | --- | --- |
| ResCNN64 cũ | Nền/encoder legacy, vector 64 | Cosine, lớn hơn gần hơn |
| V3 | Mean30, log A0/A2/A3/gas, MLP + CNN, vector 64 | Cosine |
| V4 | Median60/std nền, ba nhánh CNN/corrector 60/20/20, vector 192, MA3 nhánh filtered | Cosine |
| Features36 | Nền sát EXPOSURE/fallback, scaler và 36 đặc trưng bàn giao | Euclid, nhỏ hơn gần hơn; backend score=−distance |

Model/configuration/fingerprint được chốt theo từng job; không thay predictor identity/cà phê. Không có ngưỡng mới hoặc xác suất giả. Đổi dropdown không tự chạy và không đổi nhãn kết quả trước đó. UI chờ registry trước khi cho chạy, hiển thị metric/QC/baseline_reference đúng job và không clamp Euclid vào −1…1.

### Điều chỉnh theo phê duyệt mới

- Người dùng chấp nhận WAIT đã có mẫu 1–3 phút. Features36 giữ nguyên cửa sổ sát exposure/fallback, ghi baseline thực tế của X và từng ứng viên; không đổi timing hoặc giả định nền sạch.
- Gói V4 ghi `smoothing=light3` nhưng không giao công thức; CLI gốc không lọc. Người dùng duyệt **trung bình trượt 3 điểm, đệm lặp biên, chỉ nhánh filtered**. Áp dụng trên model_input đã chuẩn hóa, trước corrector thứ hai. Nhánh trực tiếp/corrected và baseline_context không lọc. Weights và fusion 0.6/0.2/0.2 không đổi.

```text
filtered[t] = (z[max(t−1,0)] + z[t] + z[min(t+1,119)]) / 3
```

Phiên bản V4 là `light3_ma3_replicate_filtered.v1`, configuration `V4/median60/std_base/light3_ma3_replicate_filtered.v1`. Output lưu source_configuration cũ, runtime_smoothing, checkpoint_smoothing và `smoothing_provenance=user_approved_replacement_not_training_parity`. Không tuyên bố khớp light3 khi train hoặc CLI V4 không lọc. Cảnh báo này hiển thị trên web.

## Các phần thay đổi

- `comparison_models.py`: registry whitelist, preflight, hash/fingerprint, giới hạn và snapshot.
- `comparison_worker.py`: subprocess theo job cho cả bốn lựa chọn; tái sử dụng bundle và adapter lọc V4, kiểm import đúng module đã ghim.
- `inference.py`/`web_server.py`: dispatch comparison theo model_key, giữ identity predictor; GET models và POST lựa chọn theo job.
- CLI/`scripts/run_robonose.py`: nhận comparison config riêng; `configs/run.json` bật registry. Các trường port/transport/web/legacy trước đó giữ nguyên.
- `configs/dev_comparison_models.json`: worker Python, bundle, manifest, 100 ứng viên/lần, timeout 60s, phiên bản lọc.
- `configs/dev_comparison_manifest.json`: hash source runtime/parameters/weights trong bundle. Fingerprint thêm source registry/worker và model/filter tương ứng.
- `requirements-dev-models.txt`: NumPy2.4.6/Torch2.15.0 cho `.venv`, không thay môi trường Product.
- Web HTML/JS/CSS: selector, cosine/Euclid, QC/provenance, tìm kiếm và bỏ chọn toàn bộ.
- Tests/runner browser/tài liệu: bằng chứng cô lập và hướng dẫn chạy/rollback.
- `.gitattributes`: giữ byte của folder bàn giao, tránh Git đổi newline làm sai checksum; không ghi lại bundle.

Worker CPU threads=1, nạp model một lần/job cho X và ứng viên, không có owner Serial. Giữ queue hữu hạn; timeout kill/reap child, đóng web thu hồi worker, không tự retry/fallback. Trạng thái READY nghĩa đã nạp thành công trong job trước; worker là per-job, không phải model resident lâu dài.

Input resolve UUID trong roots chỉ đọc, kiểm COMPLETE/finalized/hash/QC. X lỗi thì fail; ứng viên QC lỗi có lý do được bỏ qua; duplicate UUID/hash bị từ chối. Kiểm hash source/weights trước/sau job và raw/metadata trước/sau đọc; không xuất NPZ cạnh raw. Legacy không model_key tiếp tục dùng model cũ thực sự sẵn sàng; không tự chọn V3/V4 hoặc Mock.

## Danh sách mẫu

Mobile của trang đối sánh cho cuộn dọc và giữ vùng kết quả ít nhất 250px. Browser test cuộn tới số Euclid và kiểm nó nằm trong viewport, không chỉ kiểm số phần tử hoặc tràn ngang.

- Tìm tên có/không dấu, UUID, ngày ISO/ngày hiển thị, nguồn và trạng thái. Nhiều từ được lọc đồng thời.
- Lọc không làm mất tick các dòng đang ẩn.
- **Bỏ chọn tất cả** xóa cả draft/saved selection và các dòng ẩn, ghi `[]` vào localStorage ngay. Reload vẫn trống, không cần Lưu lựa chọn lần nữa. Không xóa dữ liệu. Browser không ghi được storage thì báo lỗi.

## Bằng chứng kiểm thử

| Kiểm tra | Kết quả |
| --- | --- |
| Suite dev/core, gồm 9 test model mới | 197 passed, 1 skipped, 100.60s; `runtime/dev_four_models_20261208/regression.xml` |
| Snapshot theo job, timeout/reap, checkpoint lỗi cô lập | 3 passed, 18.22s; `worker_cases.xml` |
| Launcher giữ port/legacy, bật registry/rollback | 2 passed; `cli.xml` |
| Tổng hợp testcase không trùng của ba lần trên | **202 passed, 1 skipped, 0 failed**; `test_summary.json` |
| Browser Edge headless | Bốn job model thật, hai ứng viên/job; search/clear dòng ẩn/reload; metric đúng; identity không đổi |
| Responsive | Desktop1440×1000, mobile390×844; không pageerror/overflow, đã xem ảnh |
| Dependency | pip install --no-index -r requirements-dev-models.txt: đã đáp ứng; pip check không lỗi |
| Bảo toàn bundle/model/firmware/Product | **102 file, 0 hash đổi**, protected-before/after.json |

Test skipped là native C++ firmware contract vì không có compiler native. Không báo hardware/firmware passed. Một số test chạy ngoài sandbox vì Windows chặn process/pipe; chỉ dùng fixture/mock/emulator.

V3/Features36 khớp score và thứ tự CLI bàn giao không sửa, dung sai rtol=1e-6/atol=1e-7. V4 có test NumPy độc lập kiểm kernel/biên/chỉ nhánh filtered, cùng job thật kiểm vector192/norm hợp lệ. Test Features36 bao gồm WAIT180s, route khác dẫn tới fallback và ứng viên chưa finalized. Raw/metadata fixture giữ nguyên.

Test worker chứng minh payload trả về không sửa được job đã enqueue, hai model không thay global identity predictor, chặn self/duplicate/fingerprint đổi, timeout thu hồi child. Bản sao checkpoint V3 hỏng không làm tắt V4/Features36.

Các lệnh đã dùng:

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests --ignore=tests/product -q
.\.venv\Scripts\python.exe -B -m pytest tests/test_comparison_models.py -q -k 'per_job or reap or corrupt'
.\.venv\Scripts\python.exe -B -m pytest tests/test_comparison_cli.py -q
.\.venv\Scripts\python.exe -B scripts/dev_models_browser.py
```

Runner browser tạo port/dataset mới trong `runtime/dev_four_models_20261208/browser/`, không dùng web hardware đang chạy. Kết quả JSON và ảnh từng run nằm tại đó; ảnh bàn giao:

- [Danh sách mẫu](assets/dev_four_models_20261208/library-desktop.png)
- [Đối sánh desktop](assets/dev_four_models_20261208/comparison-desktop.png)
- [Đối sánh mobile](assets/dev_four_models_20261208/comparison-mobile.png)

## Cách áp dụng và giới hạn

Đã bật registry/cài kiểm dependencies, chưa tự restart phiên đang thu. Người dùng kết thúc phiên an toàn, restart bằng `.\.venv\Scripts\python.exe scripts\run_robonose.py`, mở http://127.0.0.1:8000 rồi Ctrl+F5. Chi tiết: [DEV_FOUR_MODELS_RUN.md](DEV_FOUR_MODELS_RUN.md).

Không sửa weights/source bundle, raw, firmware hoặc Product; không đổi quy trình pha. Accuracy của model mới, WAIT có mùi và MA3 V4 cần đánh giá trên phiên mùi thật mới. Không lấy fixture hoặc benchmark lựa chọn cấu hình làm accuracy độc lập. Quay lại legacy bằng dropdown hoặc tắt comparison_models.enabled rồi restart; giữ mọi dữ liệu.
