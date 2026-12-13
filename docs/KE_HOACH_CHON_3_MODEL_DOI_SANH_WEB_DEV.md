# Phân tích và kế hoạch chọn model đối sánh trên web thu data cũ

Ngày: **08/12/2026**, Asia/Saigon. Trạng thái: **chỉ phân tích và lập kế hoạch, chưa triển khai**.

**Cập nhật sau duyệt:** người dùng đã yêu cầu triển khai đủ bốn lựa chọn kể cả legacy; chấp nhận WAIT có sẵn mùi và duyệt MA3 đệm lặp biên chỉ nhánh filtered cho V4 do thiếu công thức light3 gốc. Những nhận định “chưa triển khai” và V4 không lọc bên dưới giữ mốc phân tích ban đầu. Trạng thái triển khai mới tại [DEV_FOUR_MODELS_REPORT.md](DEV_FOUR_MODELS_REPORT.md), cách chạy tại [DEV_FOUR_MODELS_RUN.md](DEV_FOUR_MODELS_RUN.md).

## 1. Phạm vi đã chốt

Đích tích hợp là **web dev thu data/đối sánh**: `robonose_s3/web_server.py`, `robonose_s3/inference.py`, `robonose_s3/web/`, entry point `python -m robonose_s3` hoặc `scripts/run_robonose.py`. Cổng web mặc định hiện cấu hình 8000. Không phải web Product User/Admin ở `product/` và cổng 8001.

Thêm lựa chọn model tại trang **Đối sánh**, trước khi bấm Chạy đối sánh. Một lần chạy dùng một model cùng đúng pipeline tiền xử lý của model đó, cho cùng một mẫu X và danh sách ứng viên A/B/C… do người dùng chọn.

Giữ nguyên quy trình thu thủ công, firmware, phase owner, bơm/van, ghi raw và danh sách mẫu hiện có. Không đổi giao diện/nghiệp vụ Product, không thêm hồ sơ/đăng ký danh tính hay database vào web dev. Không tự chạy cả ba model, tự chọn model tốt nhất, train, hiệu chuẩn hoặc đặt ngưỡng Unknown.

Trong lượt phân tích này chỉ tạo file kế hoạch này. Không chạy chương trình thu, mở COM, sửa source/config/model, xuất NPZ hoặc suy luận trên dữ liệu người dùng.

## 2. Nguồn đã đọc và kiểm tra

- [README bộ bàn giao](../BAN_GIAO_ROBONOSE_3_MODELS/README.md), [tài liệu tiền xử lý](../BAN_GIAO_ROBONOSE_3_MODELS/TIEN_XU_LY_VA_SO_DO.md), ảnh `SO_DO_PIPELINE.png`.
- `predict.py`, `preprocess.py`, `handoff_core/core.py`, `handoff_core/signals.py`.
- Parameters của V3/V4/Features36; manifest/settings encoder chung. Checkpoint được đọc metadata bằng `torch.load(..., weights_only=True, map_location='cpu')`, không chạy forward hay code trong bundle.
- Luồng web cũ: HTML/JS, HTTP endpoints, InferenceCoordinator, ResCNN64Predictor, ResCNNWorker, TrialCatalog, CLI và `configs/run.json`.
- AGENTS.md và `configs/project_target.json` để phân biệt hệ dev với Product.

### Kết quả xác minh tĩnh

| Nội dung | Kết quả thực đọc/kiểm |
| --- | --- |
| Encoder `shared_rescnn64/model.pt` | SHA256 khớp manifest nội bộ và giống byte encoder cũ `20261119_053351_6b8717` |
| Settings `shared_rescnn64/model.json` | SHA256 khớp manifest nội bộ và giống byte settings cũ |
| Checkpoint V3 | SHA256 khớp parameters; schema=1; encoder/settings SHA khớp encoder chung |
| Checkpoint V4 | SHA256 khớp parameters; schema=1; encoder/settings SHA khớp encoder chung; fusion=0.6/0.2/0.2 |
| Các MLP | `gain=0.5`, `relative_context=False`; hai MLP V4 có options này |
| QC/encoder trong handoff_core | AST của `_phase_values`, `_values`, `_check_compatibility`, `prepare_trial`, `_build_rescnn64` giống code dev hiện tại |
| Signal validity | Nội dung sau chuẩn hóa cách đọc newline giống bản dev; AST number/flag/validity giống. Byte file khác do newline, không phải bằng chứng thuật toán khác |
| Môi trường dùng đọc checkpoint | `.venv` hiện nạp PyTorch 2.15.0+cpu; chưa cài/thay dependency nào trong lượt này |

Checksum trên chỉ chứng minh khớp manifest nằm cùng bộ bàn giao, không phải xác thực nguồn độc lập hoặc chứng minh accuracy. Parameters chưa có manifest hash riêng; cần ghim chúng cùng source preprocessing ở bước tích hợp.

## 3. Ba cấu hình thực sự khác nhau ở đâu?

Đây là **ba pipeline đối sánh**, không phải ba checkpoint ResCNN độc lập. V3/V4 dùng cùng encoder cũ nhưng khác xử lý đầu vào và bộ hiệu chỉnh. Features36 không chạy CNN để tạo vector, nhưng code bàn giao vẫn import/use Torch nên vẫn cần dependency Torch.

| Lựa chọn | ID cấu hình trong parameters | Mốc nền | Xử lý chính | Biểu diễn và điểm |
| --- | --- | --- | --- | --- |
| V3 | `V3/mean30/log_a023/none` | Mean 30 điểm cuối BASELINE | Log tỷ số A0/A2/A3/gas, delta A1/RH; alignment/scaler cố định; MLP baseline rồi CNN | Vector 64, cosine, lớn hơn là gần hơn |
| V4 | `V4/median60/std_base/none` | Median toàn bộ 60 điểm BASELINE | Delta A0–A3/RH, log gas; chia std nền có floor; alignment/scaler; 1 nhánh trực tiếp + 2 MLP | Vector 192, cosine gộp trọng số 60/20/20, lớn hơn là gần hơn |
| Features36 + Euclid | `Direct36/pre30/std_base/none` | Median 30 giây sát EXPOSURE; fallback median 30 điểm cuối BASELINE | Biến đổi/std/floor như V4; alignment/scaler; trích 36 đặc trưng và scaler đặc trưng | Vector 36, Euclid; CLI trả **âm khoảng cách**, gần 0 hơn là gần hơn |

### 3.1 Hợp đồng đầu vào chung

- Thư mục một lượt có raw.csv và metadata.json, dataset v1, COMPLETE, UUID/session/start time và cấu hình thiết bị đủ để kiểm tương thích.
- Đúng 60 điểm BASELINE và 120 điểm EXPOSURE, 1Hz sai số khoảng cách tối đa 0.1 giây; mono_s tăng trên toàn lượt.
- Sáu kênh đúng thứ tự: **TGS2602 A0, MQ3 #1 A1, MQ135 #2 A2, MQ3 #2 A3, gas Ω, RH %**. Không dùng đủ tám kênh biểu đồ làm đầu vào mạng. Không đổi gas sang kΩ trước preprocessing.
- Giá trị hữu hạn/cờ hợp lệ; điện áp/gas dương, RH 0–100%; từ chối kênh gas/điện áp hằng suốt EXPOSURE. Không fill/interpolate/forward-fill để ép qua QC.
- Tương thích PWM80, ADS LSB 0.0001875, divider=1, map A0–A3 và BME S3 300°C/100ms T2/H2/P4. Không tự coi dữ liệu Pi là tương thích.
- `baseline_warn=true`: một số drift được ghi cảnh báo và tiếp tục; không đồng nghĩa bỏ mọi kiểm tra chất lượng.
- RECOVERY, T và P không nằm trong tensor. WAIT có thể dùng cho QC và mốc nền Features36; không gộp thành EXPOSURE.

### 3.2 Các bước phải tái sử dụng đúng

1. `Preprocessor.prepare()` gọi core.prepare_trial để kiểm QC rồi đọc lại raw, **không dùng tensor cũ làm đầu vào để chuẩn hóa lần nữa**.
2. Với V4/Features36: std nền dùng `ddof=0`, gas tính std trên ln(BASELINE); floor lần lượt 0.000375V ×4, 0.001 log-gas, 0.05 điểm %RH.
3. Alignment: `(response − source_median) × gain + target_median`, rồi `(aligned − center)/scale` thành float32. Không refit scaler theo mẫu X hoặc danh sách ứng viên.
4. V3/V4: context 36 là sáu mean cửa sổ 10 điểm mỗi kênh trên BASELINE; gas dùng log. MLP 36→16→12, clamp context theo code; hiệu chỉnh offset/slope bằng options/buffers trong checkpoint.
5. V4: ba vector 64 được nhân sqrt(weight) rồi nối. Không cộng ba vector trực tiếp hoặc lấy trung bình đều. Không trộn vector V3 vào V4.
6. Features36: mỗi kênh có 4 quantile 0.5 của cửa sổ 30 điểm, P90−P10 và slope trên trục đều −1…1; ghép theo đúng thứ tự rồi dùng feature_center/feature_scale đã fit. **Không chuẩn L2 vector Features36** trước Euclid.
7. Không có bước làm mịn trong đường suy luận hiện được bàn giao. Người dùng chỉ chọn pipeline; không thêm dropdown chọn preprocessing độc lập có thể ghép sai model.

### 3.3 Điểm cần xác nhận: V4 smoothing

Checkpoint `02_V4/identity_ensemble.pt` chứa `smoothing='light3'`. Nhưng parameters ghi `/none`, README/tài liệu nói tắt lọc, và predict.py thực sự đưa **cùng tensor không lọc** vào cả ba nhánh; code không đọc/apply trường smoothing.

Đây là khác biệt giữa metadata checkpoint và runtime được giao, chưa đủ để kết luận artifact sai. Có thể là chủ ý đánh giá cấu hình không lọc; cần người bàn giao xác nhận.

Hướng xử lý trong kế hoạch:

- Đối chiếu số học với **CLI đang được giao** trước; không tự thêm light3 hoặc sửa checkpoint.
- Ghi rõ `runtime_smoothing=none`, `checkpoint_smoothing=light3` trong provenance V4 và cảnh báo pending xác nhận.
- Không tuyên bố pipeline khớp điều kiện train/benchmark trước khi có xác nhận. Phần registry/UI/adapter khác vẫn có thể triển khai độc lập.
- Nếu bàn giao lại pipeline lọc, tạo version/fingerprint riêng, kiểm lại parity; không thay âm thầm cấu hình đã chạy.

### 3.4 Điểm cần quan sát: Features36 sát EXPOSURE

Code chọn đoạn `[t_exp−30, t_exp)`, chỉ dòng BASELINE/WAIT_EXPOSURE, tối thiểu 24 điểm, sáu kênh hợp lệ và cùng `air_path_commanded` với dòng EXPOSURE đầu tiên. Không thỏa thì fallback.

Điều kiện cùng route chỉ là **đường khí theo lệnh**, không chứng minh khí sạch hoặc chưa có mùi. Web dev giữ SAMPLE trong WAIT và người vận hành có thể đưa mẫu trước expose; vì vậy đoạn này có thể đã chứa đáp ứng mẫu. Không tự sửa quy trình thu hoặc đổi cách lấy nền để che khác biệt.

Kết quả phải hiển thị baseline_reference cho X và từng ứng viên, nhất là trường hợp một bên dùng pre-exposure, bên kia fallback. Fallback hiện được ghi bằng chuỗi baseline_reference, không nhất thiết có dòng warnings riêng; UI cần hiển thị trực tiếp, không chỉ đếm warnings.

## 4. Benchmark bàn giao nói được gì?

README ghi V3 đứng đầu tổng hợp 52.5%; ở một số nhóm tháng 12, V4 hoặc Features36 tốt hơn V3. Các lượt tháng 12 ngày 1–4/12 đã được dùng để so cấu hình; chưa phải phép kiểm độc lập trên phiên mới. Gói không có raw benchmark, gallery người dùng hoặc mã train đầy đủ để tái lập toàn bộ kết quả đó.

Do đó:

- Không chọn mặc định V3 chỉ vì 52.5%, cũng không chọn V4 vì 3/4 lượt xác minh. Không gọi các tỷ lệ này là accuracy dự kiến của web.
- Cả ba chỉ **xếp hạng mẫu**, chưa có ngưỡng đúng/sai hoặc Unknown. Không tự xuất MATCHED/UNKNOWN hay phần trăm tin cậy.
- Khi đánh giá sau tích hợp, dùng cùng X/cùng ứng viên qua từng model và thêm phiên thu mới chưa dùng lựa chọn cấu hình. Báo cáo theo model/phiên, tránh self-match và bản sao raw.

## 5. Web dev hiện tại cần thay đổi chỗ nào?

| Hiện tại | Hệ quả với ba pipeline mới |
| --- | --- |
| CLI tạo một predictor lúc startup; Coordinator dùng self.predictor cho cả identity và compare | Không đủ để đổi model theo từng job; không được thay predictor toàn cục khi dropdown đổi |
| POST `/api/inference/compare` nhận reference_id/candidate_ids | Cần model_key và snapshot model/version trước khi enqueue |
| UI gửi reference_id và các UUID đã lưu lựa chọn | Giữ cách chọn X/A/B/C hiện tại, chỉ bổ sung lựa chọn model |
| renderComparison đọc similarity, nhãn Cosine và clamp −1…1 | Sẽ hiển thị sai Features36; phải tách renderer theo metric |
| renderModelStatus cập nhật cùng trạng thái cho banner identity và comparison | Phải tách trạng thái model đối sánh khỏi predictor danh tính cũ |
| Legacy compare bỏ qua ứng viên QC lỗi và trả skipped_candidates | Adapter mới cần chính sách lỗi rõ, không làm mất cả danh sách vì một ứng viên lỗi thông thường |
| TrialCatalog có COMPLETE/export_finalized, UUID và roots | Tái sử dụng catalog/resolver; không nhận đường dẫn tùy ý từ HTTP |
| ResCNNWorker là subprocess, timeout 60s, có Python riêng | Là mẫu triển khai worker cho ba pipeline; không cần kéo model vào thread thu |
| Kết quả trong memory và có event_sink ghi log phiên đang mở | Bổ sung model/metric/hash/baseline provenance vào chính kết quả; không sửa raw hoặc metadata lượt cũ |

Các điểm source chính: `robonose_s3/web/index.html`, `web/app.js`, `web/styles.css`, `inference.py`, `web_server.py`, `__main__.py`, `rescnn_worker.py`, `rescnn64.py`, `scripts/run_robonose.py`.

## 6. Thiết kế giao diện chọn model

Trong trang **Đối sánh**, phía trên nút Chạy:

1. **Model đối sánh**: V3 — baseline mean30 + MLP/CNN; V4 — ensemble 60/20/20; Features36 — Euclid. Giữ thêm lựa chọn **ResCNN64 cũ — cosine** nếu predictor cũ thực sự sẵn sàng, để đối chứng/rollback.
2. Mỗi lựa chọn ghi metric, chiều vector, loại nền, tình trạng artifact và cảnh báo tương ứng. Model chưa khả dụng bị disabled kèm lý do; không tự thay bằng Mock/model khác.
3. Mẫu X và danh sách ứng viên giữ nguyên luồng Danh sách mẫu/Lưu lựa chọn. Đổi model không xóa lựa chọn mẫu và không tự chạy suy luận.
4. Lần đầu có thể yêu cầu chọn model rõ ràng; các lần sau nhớ model_key hợp lệ riêng trong localStorage. Không lưu đường dẫn model hoặc tensor vào localStorage.
5. Khóa selector/nút chạy khi job của trang đang pending; hiển thị “Đang đối sánh bằng V4…” theo model đã submit. Job backend vẫn có snapshot độc lập để an toàn với nhiều tab.
6. Đổi dropdown sau khi xong không đổi nhãn của kết quả cũ. Header kết quả luôn lấy model/version/metric từ job đã chạy; muốn kết quả model mới phải bấm chạy lại.

### Hiển thị điểm

| Pipeline | Hiển thị chính | Thang và thứ tự |
| --- | --- | --- |
| Legacy/V3/V4 | Cosine similarity và số thực | −1…1, lớn hơn tốt hơn; không đổi thành phần trăm |
| Features36 | **Khoảng cách Euclid**, số không âm | Nhỏ hơn tốt hơn; nếu hiện score thì ghi rõ score = −distance, không clamp −1…1 |

Với Features36, ưu tiên bảng khoảng cách và thứ hạng thay vì thanh “độ tương đồng %”. Không so trực tiếp 0.8 cosine với −2 Euclid, không chuẩn hóa giữa model để tạo kết luận chung. Cùng model cũng chưa có ngưỡng xác nhận danh tính.

Mở phần chi tiết để xem QC warnings, baseline_reference thực tế của X/ứng viên, skipped_candidates, model/configuration, fingerprint và raw hashes. Không thay trang nhận diện danh tính hoặc chức năng cà phê trong đợt này.

## 7. Kiến trúc tích hợp đề xuất

```mermaid
flowchart LR
    UI[Web dev: chọn X, ứng viên, model] --> API[POST compare + model_key]
    API --> REG[Registry whitelist + snapshot phiên bản]
    REG --> Q[InferenceCoordinator: queue hữu hạn]
    Q --> W[Subprocess đối sánh riêng]
    W --> RES[Resolve UUID trong roots chỉ đọc]
    RES --> PP[Preprocessor đúng model trong bundle]
    PP --> M[V3 / V4 / Features36]
    M --> OUT[Ranking + metric + QC + provenance]
    OUT --> UI
    Q -. độc lập .-> ACQ[Thu/heartbeat/writer hiện tại]
```

### 7.1 Registry và adapter

- Thêm module dự kiến `robonose_s3/comparison_models.py` quản lý model_key whitelist: v3, v4, features36 và legacy_rescnn64 khi có predictor thật. Không cho HTTP gửi module, tên checkpoint hoặc đường dẫn tùy ý.
- Coordinator giữ predictor identity hiện tại; thêm provider/registry riêng cho tác vụ reference_comparison. Không đổi self.predictor toàn cục theo dropdown.
- Factory nhận roots từ CLI độc lập với việc legacy model-dir có được bật hay không; ba pipeline mới không cần references.json/nhãn gallery train cũ.
- Tái sử dụng TrialModel/Preprocessor được bàn giao trong worker. Bundle dùng import tuyệt đối `handoff_core` và `preprocess`, chưa phải package repo-native: worker cần sys.path/cwd được kiểm soát tới đúng bundle, kiểm __file__ và tránh đụng module cùng tên trong process chính.
- Không chép lại công thức thành pipeline gần giống hoặc chạy thêm prepare_trial cũ rồi đưa đầu ra đã chuẩn hóa vào pipeline mới. Không tự di chuyển/đổi nội dung folder bàn giao trong giai đoạn đầu.

### 7.2 Manifest, version và readiness

- Tạo manifest tích hợp mới nằm ngoài bundle, ghim hash source preprocess/predict/core/signals, parameters từng cấu hình, settings/compatibility và các checkpoint thực dùng. Hiện manifest nội bộ chỉ bảo vệ một phần artifact.
- pipeline_fingerprint phải bao gồm model_key + các hash cấu hình/source/weights/scoring liên quan. Encoder chung cùng hash **không** đồng nghĩa cùng pipeline hoặc cùng cache.
- Registry công bố từng model: AVAILABLE_UNLOADED, LOADING, READY hoặc UNAVAILABLE/FAILED với lý do. Không load Torch/inference trong mỗi HTTP polling. Chỉ báo đã nạp khi worker thực sự nạp thành công.
- Hash/metadata preflight có thể làm nhanh; load nặng trong worker/lazy theo job. Không kéo dài hoặc khóa acquisition/heartbeat vì người dùng chọn V4.
- Lỗi một checkpoint/parameters chỉ vô hiệu cấu hình liên quan. Shared model.pt lỗi ảnh hưởng V3/V4; Features36 không dùng trọng số CNN. Settings/compatibility chung lỗi ảnh hưởng cả ba. Thiếu Torch ảnh hưởng cả ba với code bàn giao hiện tại.
- Đổi file sau preflight phải bị phát hiện, từ chối chạy dưới fingerprint cũ. Không hot-reload một model trong lúc job đang chạy.

### 7.3 Worker và cache

- Module dự kiến `robonose_s3/comparison_worker.py`, subprocess không mở cửa sổ, Python được cấu hình tin cậy; không import Serial hoặc tạo owner thiết bị.
- Bản đầu ưu tiên cơ chế subprocess theo job có timeout như ResCNNWorker để giữ thay đổi nhỏ. Trong một job chỉ tạo TrialModel một lần cho X và toàn bộ ứng viên. Chỉ nâng thành persistent worker/cache nhiều job sau khi có số đo tải và quản lý shutdown/timeout đầy đủ.
- CPU threads mặc định 1 theo CLI bàn giao. Giữ queue hữu hạn hiện có (16), giới hạn số ứng viên/request và thời gian theo benchmark máy đích; không enqueue vô hạn hoặc tạo worker thay thế vô hạn.
- Timeout phải terminate/join child, không chỉ bỏ chờ một thread Torch còn chạy. Không có fallback model khác khi timeout.
- Nếu thêm cache, khóa gồm pipeline_fingerprint + raw SHA256 + metadata/preprocessing-context hash (route/pha/config ảnh hưởng tính toán). Không chỉ dùng trial UUID hoặc model.pt hash. Không chia sẻ embedding 64/192/36 giữa pipeline.
- Đóng app: ưu tiên OFF/đóng acquisition theo core hiện có rồi thu hồi worker. Job lỗi không làm bật tải hoặc tự reconnect.

## 8. API và hợp đồng kết quả dự kiến

Các tên dưới đây là thiết kế, chưa có endpoint/code mới.

### 8.1 Danh sách model

`GET /api/inference/models?task=reference_comparison` trả model_key/display_name/configuration/metric/vector_dims/readiness/fingerprint/warnings. Không trả filesystem path hay bytes checkpoint.

Giữ `/api/health`, snapshot.model và describe cũ cho identity/khách cũ; thêm thông tin comparison riêng, không giả vờ model identity đã đổi theo dropdown.

### 8.2 Submit đối sánh

```json
{
  "reference_id": "UUID-cua-mau-X",
  "candidate_ids": ["UUID-A", "UUID-B", "UUID-C"],
  "model_key": "v4"
}
```

- API kiểm model_key whitelist/readiness, UUID và số lượng ứng viên trước enqueue. Snapshot model/config/hash phải nằm trong payload job, không đọc lại dropdown sau đó.
- Thiếu model_key ở client cũ: dùng legacy provider đang được cấu hình và ghi rõ selection_source=legacy_default; nếu legacy không có thì báo yêu cầu chọn model. Không tự chọn V3/V4.
- Model_key sai/không khả dụng phải có lỗi rõ, không tự chạy Mock. Demo/mock được gắn nhãn riêng, không giả làm một trong ba model mới.

### 8.3 Kết quả model-aware

Giữ task `reference_comparison` và trạng thái job QUEUED/PREDICTING/SUCCEEDED/FAILED để không phá polling. Kết quả mới nên version schema riêng, tối thiểu có:

- job_id, thời điểm, model_key, configuration, pipeline_fingerprint, model_backend, synthetic_prediction=false.
- metric: cosine hoặc negative_euclidean; higher_is_better=true; vector_dims 64/192/36; calibrated=false.
- reference_id/raw_sha256/baseline_reference/warnings của X.
- ranking: rank, candidate_id, input_order, score, raw_sha256, baseline_reference, warnings; Features36 bổ sung distance=−score.
- skipped_candidates: UUID và mã lỗi/lý do, không phải điểm 0 giả.
- runtime/checkpoint smoothing của V4 và các version/hash cần tái lập.

Legacy endpoint/result giữ trường similarity cho cosine để tương thích. Với Features36 không đặt tên khoảng cách âm là similarity hoặc để renderer cũ clamp điểm. Frontend mới dùng score/metric, có fallback đọc similarity của kết quả legacy.

Kết quả chỉ nói mẫu nào gần X nhất trong tập được chọn, không suy tên người từ labels của encoder chung. Không cần gallery/DB Product.

## 9. Chính sách dữ liệu và lỗi

- Chỉ resolve UUID trong sample roots cấu hình, kiểm path thực không thoát roots. Tên folder không thay UUID. UUID trùng trong nhiều nguồn phải có lỗi rõ theo resolver, không âm thầm chọn bản khác dựa vào tên.
- Mẫu trên catalog web phải COMPLETE, export_finalized và đọc được raw/metadata nhất quán. Archive thiếu bằng chứng finalized cần chính sách import offline riêng, không sửa metadata/raw để vượt kiểm tra.
- X lỗi: job thất bại, không có ranking giả. Ứng viên QC lỗi thông thường: có thể bỏ ứng viên đó và trả lý do, giống trải nghiệm legacy. Đây là lớp orchestration; công thức score trên các mẫu hợp lệ phải khớp CLI.
- Gói CLI hiện fail cả lệnh nếu có ứng viên lỗi. Adapter web cần test riêng chính sách partial result này, không tuyên bố mọi hành vi lỗi giống CLI.
- Trùng UUID trong request, tự đối sánh X với chính nó, hoặc raw hash trùng giữa X/ứng viên và các ứng viên: từ chối rõ, phù hợp nguyên tắc chống duplicate của bundle. Kiểm hash khi worker đọc dữ liệu, không chỉ dựa vào tên mẫu.
- Không còn ứng viên hợp lệ: kết quả UNAVAILABLE/không xếp hạng. Không tự gán score=0, không coi là Unknown.
- Kiểm vector shape, số hữu hạn, norm phù hợp: V3/V4 là vector đơn vị trong dung sai; Features36 không bắt buộc norm=1. Không làm tròn score trước khi sort; tie theo trial UUID như CLI, làm tròn chỉ khi hiển thị.
- Lưu thông tin model trong job/result/event log hiện có. Nếu cần file kết quả/NPZ chẩn đoán, chỉ tạo mới trong runtime riêng, có kiểm soát; không ghi cạnh raw hoặc vào bundle. Mặc định không xuất NPZ cho mỗi lượt.

## 10. Cấu hình và phạm vi file dự kiến khi triển khai

| File/vùng | Vai trò dự kiến |
| --- | --- |
| `robonose_s3/comparison_models.py` (mới) | Registry, model-aware adapters, manifest/fingerprint |
| `robonose_s3/comparison_worker.py` (mới) | Bridge subprocess tới bundle, encode/score đúng pipeline |
| `robonose_s3/inference.py` | Submit/snapshot model cho comparison, giữ identity predictor |
| `robonose_s3/web_server.py` | GET models, validate model_key/UUID/catalog, chuyển request |
| `robonose_s3/web/index.html`, `app.js`, `styles.css` | Dropdown model, mô tả pipeline, metric-aware ranking/QC |
| `robonose_s3/__main__.py`, `scripts/run_robonose.py` | Đọc cấu hình comparison riêng, roots/worker Python; giữ CLI cũ |
| Config/manifest mới | Whitelist đường dẫn bundle, fingerprint, giới hạn/timeout, default legacy |
| `tests/test_web_dashboard.py`, test model/worker mới | Regression, parity, API, UI và lỗi |
| `docs/WEB_DASHBOARD.md`, báo cáo tích hợp mới | Cách chọn model, đọc điểm và rollback |

Đề xuất thêm section comparison_models tùy chọn trong cấu hình chạy để bật registry và chỉ định bundle/config/worker Python. Không dùng model.directory legacy để trỏ thẳng vào 01_V3 hoặc 02_V4: các thư mục đó không phải artifact ResCNN64Predictor cũ.

Khi triển khai, giữ nguyên các trường hardware.port/serial_kind/web port hiện có; không suy COM từ lịch sử. Có thể bổ sung flag comparison riêng cho cách chạy trực tiếp; các flag --model-dir/--model-python cũ tiếp tục phục vụ predictor legacy.

Requirements bundle là numpy>=1.26,<3 và torch>=2.4,<3; tài liệu nêu môi trường kiểm Python3.11.9/NumPy2.4.6/Torch2.15 CPU. Trước triển khai cần kiểm pip/import thực tế, pin phụ thuộc AI riêng hoặc dùng worker Python đã chỉ định; không tự đổi core/Arduino hoặc môi trường Product. Lượt lập kế hoạch này không cài dependency.

## 11. Các giai đoạn và tiêu chí nghiệm thu

| Giai đoạn | Công việc | Đầu ra/điều kiện qua |
| --- | --- | --- |
| D0 — Chốt artifact | Inventory/hash, V4 smoothing, môi trường, fixture chuẩn | Manifest nguồn và danh sách điểm chưa xác nhận; không chọn model thắng thay người dùng |
| D1 — Parity offline | Bridge worker và đối chiếu intermediate/vector/score với CLI từng model | V3 64, V4 192, Features36 36; công thức/score/order khớp trong dung sai có giải thích |
| D2 — Registry/API | Model list, model_key theo job, validation, timeout và backward compatibility | Đổi model không đổi identity/global predictor; nhiều tab không lẫn job |
| D3 — Giao diện | Dropdown, thông tin pipeline, cosine/Euclid đúng nhãn/thang, QC/baseline details | Người dùng giữ X/ứng viên và chạy lại bằng model khác, không đổi kết quả cũ khi đổi lựa chọn |
| D4 — Regression/tải | Web dev tests, browser desktop/mobile, acquisition mock/emulator song song AI | Không khóa acquisition/writer/heartbeat, thiếu một model không làm mất chức năng thu |
| D5 — Bàn giao | Hướng dẫn, ảnh, lệnh/kết quả test, hash trước/sau, rollback | Phần mềm được nghiệm thu độc lập với accuracy/đo phần cứng |

### Ma trận kiểm thử cần có

1. **Parity:** cùng fixture qua CLI/adapter; so baseline/reference/std/floor/aligned/model_input/context/feature/vector/score. Chỉ so V3/V4 trực tiếp với pipeline tương ứng, không đòi chúng bằng encoder legacy.
2. **Features36:** đủ/thiếu 24 điểm, invalid một kênh, route khác, cửa sổ lẫn WAIT, fallback; query và ứng viên dùng baseline_reference khác nhau vẫn có provenance.
3. **V4:** fusion đúng 60/20/20, không vô tình kích hoạt light3, buffer/gain đúng checkpoint, nội dung runtime không phụ thuộc tên nhánh filtered.
4. **Dữ liệu:** sai 60/120/Hz/schema/profile/units, null/nonfinite, tín hiệu hằng, drift, chưa finalized; không chỉnh raw khi lỗi.
5. **Duplicate/resolver:** self UUID, UUID trùng nguồn, cùng hash, đường dẫn ngoài roots và sample đổi folder. Không tự nối nhãn train thành người đăng ký.
6. **Artifact/dependency:** hash sai ở từng head/parameters/shared settings/weights, thiếu Torch, phiên bản không hỗ trợ, metadata không khớp; cô lập trạng thái lỗi theo dependency từng model.
7. **API/job:** không model_key (client cũ), key lạ, queue đầy, timeout, nhiều tab chọn model khác nhau, đổi dropdown giữa chạy, retry và shutdown. Không có silent fallback.
8. **Hiển thị:** cosine âm/dương, Euclid lớn hơn 1 và gần 0, score âm ngoài −1…1, không round trước sort, không phần trăm giả; cảnh báo baseline/model đúng job.
9. **Hiệu năng:** so V3/V4/Features36 theo số ứng viên, cold/warm load, CPU/RAM, HTTP latency, acquisition mock/emulator/heartbeat/writer; quyết định cache/cap/timeout từ số đo thực.
10. **Bảo toàn:** hash raw/model/source bundle trước-sau; tests dev cũ (web/ResCNN/protocol/thu) đạt; không có sửa đổi Product/firmware/COM/config hardware do tích hợp model.

Không chạy phần cứng thật trong triển khai phần mềm. Đánh giá trên phiên mùi thật mới là hoạt động sau, do người vận hành thực hiện và ghi nhận riêng. Parity với bundle chứng minh tích hợp đúng bundle, chưa chứng minh pipeline đúng train hoặc accuracy thực tế.

## 12. Cách người dùng sẽ sử dụng sau triển khai

1. Mở web thu data cũ như hiện tại, hoàn thành/đặt tên/lưu các lượt bằng quy trình hiện có.
2. Vào Danh sách mẫu, tick các ứng viên cần so và Lưu lựa chọn.
3. Vào Đối sánh, chọn mẫu X và **Model đối sánh**.
4. Đọc mô tả baseline/metric/cảnh báo, bấm Chạy đối sánh.
5. Xem ranking, model thực chạy, điểm theo đúng đơn vị/metric, QC và baseline_reference.
6. Giữ nguyên X/ứng viên, đổi model rồi bấm chạy lại nếu muốn đối chiếu. Không cần đo lại chỉ vì đổi model nếu raw đã đủ input contract.

Rollback phần mềm: tắt registry mới/chọn legacy_rescnn64; giữ các mẫu, raw, checkpoints và kết quả cũ. Không thay bản model cũ để giả làm V3/V4. Nếu V4 smoothing chưa được xác nhận, giữ nhãn thử nghiệm/cảnh báo hoặc chưa cho nghiệm thu cấu hình V4; không làm chậm việc hoàn thiện các phần độc lập.

**Kết luận phạm vi:** có đủ source suy luận và artifact để chuẩn bị tích hợp ba lựa chọn vào luồng đối sánh web dev. Những phần cần làm là registry theo job, adapter dùng đúng preprocessing, worker cách ly và UI biết metric. Không chỉ thêm dropdown hoặc đổi đường dẫn checkpoint. Chưa có triển khai hay nghiệm thu suy luận/accuracy mới trong lượt lập kế hoạch này.
