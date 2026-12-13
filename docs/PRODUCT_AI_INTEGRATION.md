# Tích hợp AI vào RoboNose Product

Mốc nền tảng: 02/12/2026. **Cập nhật 04/12/2026: đã tích hợp ResCNN64 và model cà phê cũ qua plugin Product**, kiểm bằng trọng số thật trên tín hiệu tổng hợp và core emulation. Chưa nghiệm thu accuracy trên mùi thật/protocol mới hoặc ngưỡng danh tính. Contract plugin tổng quát bên dưới vẫn giữ nguyên.

## Plugin model cũ đã triển khai

- Module: `product/ai_extensions/legacy_models/`; cấu hình mẫu `configs/product.ai.example.json`.
- Adapter: `plugin:product.ai_extensions.legacy_models:LegacyModelsAI`. Plugin này nhận Settings qua loader nội bộ; plugin bên ngoài vẫn giữ constructor không tham số.
- Cài dependency riêng: `.\scripts\product.ps1 -Action setup-ai`, hoặc `.\.venv-product\Scripts\python.exe -m pip install -r product/backend/requirements-ai.txt`.
- Preflight không mở Serial: `.\.venv-product\Scripts\python.exe -m product.ai_extensions.legacy_models.check`.
- ResCNN64 dùng nguyên prepare_trial, center/scale và encoder; gallery lấy từ các reference Product đã được service lọc. Không suy danh tính Product từ nhãn train hoặc tự nhập references.json vào DB.
- Reference chuẩn bị ra embedding 64 chiều và version/hash. Query có thể encode reference hợp lệ chưa chuẩn bị trong worker; không tự đổi reference_status/ai_ready.
- Chưa hiệu chuẩn: verify trả SIMILARITY_ONLY, identify trả RANKED_ONLY. Cosine là điểm tương đồng, không phải xác suất. Coffee trả DETECTED/NOT_DETECTED; dữ liệu không hợp lệ trả UNAVAILABLE.
- Chỉ nhận protocol mặc định 60/90/120/60, 30+60 WAIT, clock speed 1 và profile S3 khớp artifact. Không nội suy/cắt/gộp WAIT để ép model chạy. Timing tùy chỉnh không phù hợp vẫn thu/lưu bình thường nhưng AI từ chối có lý do.
- Hash manifest mới ghim artifact identity và coffee; không sửa artifact cũ. Đường dẫn model có thể cấu hình bằng ai_model_dir nhưng phải chứa đúng bộ đã ghim; model khác cần tích hợp/version riêng.
- Một subprocess nạp model, một yêu cầu mỗi lần, cache 256 embedding, CPU threads mặc định 1. Polling readiness không suy luận. Timeout nội bộ 80% ai_timeout_s rồi dừng worker; trạng thái offline yêu cầu restart backend. Backend thu hồi worker khi đóng.
- Mỗi kết quả ghi cảnh báo protocol chưa được đánh giá accuracy. Cà phê độc lập với readiness Torch/identity. Không tự train hoặc hiệu chuẩn.

Xem hướng dẫn thử phần cứng ở [PRODUCT_REAL_AI_RUN.md](PRODUCT_REAL_AI_RUN.md) và bằng chứng tại [báo cáo tích hợp](PRODUCT_REAL_AI_INTEGRATION_REPORT.md).

## Điểm mở rộng

Interface ở `product/backend/services/ai.py`. Cấu hình `ai_adapter`:

- `unconfigured`: mặc định; mọi tác vụ trả `MODEL_NOT_CONFIGURED`, không đọc model cũ.
- `mock`: kiểm thử integration ở simulation/emulation. Kết quả có `synthetic=true`, nhãn MOCK. Không cho dùng mock trong hardware mode.
- `plugin:ten_module:TenClass`: Python import class không tham số, implement đủ năm method dưới. Module là code tin cậy do nhóm AI cung cấp, chạy trong cùng môi trường Python; không tải plugin do người dùng web gửi lên.

Chạy bằng `.venv-product`, đặt module trong package có thể import từ root workspace. Thêm dependencies AI vào môi trường product sau khi người phụ trách xác định đúng phiên bản; không thay `.venv` dev hoặc sửa artifact hiện có. Model mới có vùng lưu riêng và version riêng.

```python
class MyAIAdapter:
    def get_model_status(self, task: str) -> dict: ...
    def prepare_reference(self, sample: dict, person_id: str) -> dict: ...
    def verify(self, query_sample: dict, target_person_id: str,
               references: list[dict]) -> dict: ...
    def identify(self, query_sample: dict, references: list[dict]) -> dict: ...
    def detect_coffee(self, query_sample: dict) -> dict: ...
```

Task: `REFERENCE`, `VERIFICATION`, `IDENTIFICATION`, `COFFEE`. `get_model_status(task)` phải nhanh, không chạy inference; trả dict với `status`, `model_version`, `preprocessing_version`, `synthetic`. Chỉ khi `status=READY` hệ thống mới gọi inference. Identity và coffee có thể dùng model khác nhau, readiness độc lập trong cùng adapter. Chưa có model cho task nào thì chỉ task đó trả `MODEL_NOT_CONFIGURED`.

Ví dụ khung tích hợp, không chứa thuật toán giả:

```python
class TeamAI:
    def get_model_status(self, task):
        # Thay bằng kiểm tra artifact/version thật do nhóm AI quản lý.
        return {"status": "MODEL_NOT_CONFIGURED", "model_version": None,
                "preprocessing_version": None, "synthetic": False}

    def prepare_reference(self, sample, person_id):
        raise NotImplementedError("Cần pipeline model thật")

    def verify(self, query_sample, target_person_id, references):
        raise NotImplementedError("Cần pipeline model thật")

    def identify(self, query_sample, references):
        raise NotImplementedError("Cần pipeline model thật")

    def detect_coffee(self, query_sample):
        raise NotImplementedError("Cần pipeline model thật")
```

Sau khi implement trong `product/ai_extensions/team.py`, cấu hình:

```json
{"ai_adapter": "plugin:product.ai_extensions.team:TeamAI"}
```

Đây là ví dụ module tương lai, chưa có module hoặc model TeamAI trong source bàn giao. Không đổi READY cho tới khi các method và artifact thật sẵn sàng.

## Input mẫu

Chỉ nhận mẫu `COMPLETE`, recorder finalized và DB committed. Hệ thống kiểm path thuộc data_root, UUID metadata và SHA256 raw trước khi gọi adapter. Input mỗi mẫu:

| Trường | Nội dung |
| --- | --- |
| `id` | UUID bản ghi mẫu product |
| `person_id` | UUID person nếu là mẫu đăng ký; query là null |
| `raw_path` | Đường tuyệt đối file `raw.csv` đã chốt; chỉ đọc |
| `raw_sha256` | Hash byte gốc; không chuẩn hóa newline |
| `metadata` | Metadata core đầy đủ, trial UUID, timing, schema/profile/sensor config |
| `phase_intervals` | Intervals thật của từng pha, gồm các WAIT |
| `config` | Snapshot thời gian, mode, simulation_speed, collection_protocol_version theo lượt |
| `collection_protocol_version` | `product_auto_60_90_120_60.v1`; thời gian tùy chỉnh vẫn phải đọc `config` |
| `mode` | SIMULATED / EMULATED / HARDWARE |
| `qc` | Quality, lý do, AI readiness; artifact lần chuẩn bị tham chiếu nếu đã có |

Tái sử dụng reader/schema core khi phù hợp. Giữ count/V/Ω, null và cờ lỗi. Không fill lỗi thành 0, không đổi tên cột, xóa đỉnh hoặc sửa raw. Preprocessing tạo dữ liệu dẫn xuất trong bộ nhớ hoặc vùng model mới do nhóm AI xác định; không ghi cạnh raw.

**WAIT_EXPOSURE 90 giây vẫn thu mùi, van SAMPLE, PWM80.** Không mặc định tương thích dataset manual/Pi cũ. Chọn cửa sổ bằng intervals hiệu lực; snapshot thời gian nghiệp vụ là cấu hình theo lượt, config cảm biến core là cấu hình phiên. Không diễn giải COMPLETE là đã đạt chất lượng hoặc xác minh danh tính.

Gallery được hệ thống lọc: sample REGISTERED, người còn consent ACTIVE, cùng mode với query, cùng owner của query; không tự nhập dữ liệu train cũ. Loại mẫu query chính nó và raw hash trùng để tránh tự đối sánh. Admin có thể quản lý dữ liệu toàn hệ thống, nhưng inference vẫn dùng gallery theo owner của mẫu query. Đăng ký mẫu mới phải chọn person thuộc tài khoản đang đo, kể cả khi tài khoản là admin.

## Output

Kết quả phải là dict JSON, số hữu hạn; không trả ndarray/Tensor/NaN. Không trả raw_path, token, bí mật hoặc stack trace vào payload. Web hiển thị thông báo, decision và chi tiết payload; output được lưu riêng cho từng lần chạy.

| Method | Các decision được nhận |
| --- | --- |
| `verify` | VERIFIED, NOT_VERIFIED, SIMILARITY_ONLY, UNCERTAIN |
| `identify` | MATCHED, UNKNOWN, RANKED_ONLY, UNCERTAIN |
| `detect_coffee` | DETECTED, NOT_DETECTED |
| `prepare_reference` | Không có decision; ví dụ `{ "status": "SUCCEEDED", "artifact": {...} }` |

Có thể thêm `message`, score, confidence, candidate list hoặc artifact có schema/version riêng do model quyết định. Hệ thống không tự suy threshold từ score. `prepare_reference` trả JSON artifact nhỏ (ví dụ vector hoặc ID/path tới artifact do nhóm AI quản lý), lưu trong `qc.feature_artifact`; không cố định số chiều. Readiness chỉ bật sau job thành công và mẫu/person chưa bị thu hồi. Có thể chạy chuẩn bị bằng tác vụ “Chuẩn bị mẫu tham chiếu” trong thư viện; không tự lấy raw cũ làm reference.

Hệ thống bổ sung model/preprocessing version từ status, raw hash, protocol và snapshot các reference đã dùng. Kiểm lại raw hash sau inference và consent/reference khi commit. Không được thay đổi raw kể cả trong plugin.

Job chạy nền với queue hữu hạn 16; không chiếm station/Serial. Timeout mặc định 30 giây (`ai_timeout_s`), trả FAILED/ADAPTER_TIMEOUT và chặn job mới khi worker đã kẹt. Thread plugin quá thời gian không thể bị Python hủy an toàn; restart backend sau khi xử lý plugin. Không tạo tiếp vô hạn thread thay thế. Shutdown đóng phiên thiết bị trước khi chờ worker AI. Không cam kết hard isolation cho plugin CPU nặng hoặc native library; kiểm hiệu năng thực tế khi tích hợp model.

Trạng thái ngoài SUCCEEDED: MODEL_NOT_CONFIGURED, NO_REFERENCE, UNAVAILABLE, FAILED; PENDING/RUNNING khi đang chạy. Các job dở khi backend restart được đánh FAILED/BACKEND_INTERRUPTED; không tự chạy lại hay tạo thêm kết quả thành công.

## Quy trình nghiệm thu model thật

1. Chốt schema đầu vào, profile phần cứng và collection protocol tương thích; xác định model/version/preprocessing và cách quyết định.
2. Implement adapter và unit test trên fixture do nhóm AI sở hữu, không sửa dữ liệu cũ.
3. Test mẫu hoàn chỉnh, null/lỗi, không reference, self-match, consent thu hồi, model thiếu/sai version, timeout và nhiều lần dùng cùng mẫu.
4. Kiểm gallery ownership/mode; đo tải inference song song với acquisition và heartbeat trên máy đích.
5. Chỉ báo nhận diện/xác minh/cà phê thật sau khi model thật và dữ liệu thực đã được nghiệm thu; MOCK chỉ chứng minh plumbing phần mềm.
