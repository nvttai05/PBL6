# Tích hợp AI vào RoboNose Product

Ngày bàn giao phần mềm: 02/12/2026. **Chưa tích hợp hoặc kiểm chứng model thật.** Không có embedding, khoảng cách, threshold hay huấn luyện mặc định trong product.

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
