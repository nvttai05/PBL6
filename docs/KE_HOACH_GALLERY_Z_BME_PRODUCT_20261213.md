# Kế hoạch dùng Gallery Z + BME làm pipeline nhận diện mặc định của Web User

Ngày: **13/12/2026**, Asia/Saigon. Trạng thái: **bổ sung kế hoạch, chưa triển khai hoặc chuyển model đang chạy**.

“Galaxy Z BME” trong yêu cầu được hiểu là **Gallery Z + BME** ở gói đã nghiên cứu và bản tái dựng đã triển khai trên web thu dataset. Đích lần này là **Product User trong `product/`**, gắn với [kế hoạch đơn giản hóa luồng User](KE_HOACH_DON_GIAN_HOA_WEB_USER_20261213.md).

## 1. Quyết định đề xuất chốt

- Dùng **Gallery Z + BME** làm pipeline mặc định cho **REFERENCE và IDENTIFICATION** của Product, thay đường nhận diện legacy ResCNN64 đơn hiện tại.
- Không cho User chọn model, chuẩn hóa, trọng số hoặc tác vụ AI. Đăng ký và nhận diện vẫn là các luồng đơn giản đã chốt.
- Giữ nhánh phát hiện cà phê bằng model cà phê hiện tại. Không dùng Gallery Z+BME để quyết định có cà phê.
- Bỏ chức năng xác minh1:1 theo kế hoạch UX; không triển khai lại1:1 dưới tên mới.
- Giữ pipeline legacy làm cấu hình rollback có chủ đích, không tự fallback khi Gallery Z+BME lỗi.
- Không sửa web thu dataset, firmware, raw, checkpoint, preprocessing hoặc train/refit trong phạm vi tích hợp Product.

**Thay pipeline nhận diện không có nghĩa bỏ hết model nền.** Gallery Z+BME vẫn cần V3, V4 không lọc, Features36 và CNN near. Chúng tiếp tục sử dụng ResCNN64/MLP cũ làm thành phần; không xóa `model.pt` hoặc artifact V3/V4 sau khi chuyển config.

**Tình trạng nguồn:** source runtime gốc của gói mới chưa được bàn giao. Phiên bản có thể tích hợp hiện nay là **bản tái dựng được người dùng duyệt**, có `original_runtime_parity=false`. Tích hợp thành công không chứng minh khớp runtime nguồn hoặc accuracy benchmark của gói gốc.

## 2. Pipeline cụ thể sẽ sử dụng

```text
Raw + metadata Product finalized
          ↓
Kiểm schema, mode, profile, timing, quyền, consent, hash
          ↓
V3              V4 không lọc              Features36
cosine          cosine                   -Euclid
          ↓ cùng tập reference hợp lệ
Gallery Z-score từng cột điểm, std population
          ↓
Fusion 0.15×Z_V3 + 0.57×Z_V4 + 0.28×Z_F36
          ↓
Kiểm tra chéo CNN near / F36 / F36 bỏ gas BME
          ↓
Giữ hoặc nâng hạng theo rule đã version
          ↓
Gộp kết quả theo person_id, trả danh tính gần nhất + Top3
```

Trọng số ngoài giữ **15/57/28** của Gallery Z+BME. Không đổi thành1/3, không dùng weights8/66/26 của Fixed Z. Weights1/3 E1/E2/E3 trên web dev không liên quan và không bị sửa.

V4 của pipeline Product mới là **không lọc** theo tài liệu bàn giao/tái dựng. Không dùng cột V4 MA3 của web dev để thế vào mà giữ nguyên version/scaler. CNN near nhận tensor6 kênh theo front của Features36, không phải một model chỉ đọc gas BME.

Rule BME giữ như bản tái dựng đã kiểm: query và ít nhất2 reference có near reference hợp lệ; CNN near và F36 toàn phần có cùng Top1 UUID duy nhất; F36 bỏ riêng6 đặc trưng gas BME đổi Top1 duy nhất; sau đó có thể nâng UUID đồng thuận bằng epsilon được version. RH vẫn giữ. Thiếu điều kiện chỉ bỏ bước nâng hạng, không đổi sang pipeline khác.

Gallery Z phụ thuộc tập reference hiện hành. Thêm người, thay mẫu hoặc thu hồi consent có thể làm điểm các người còn lại thay đổi; đây là tính chất pipeline, không phải điểm xác suất cố định của từng người.

## 3. Kiến trúc tích hợp Product

### 3.1 Adapter riêng, không gọi vòng web dev

Đề xuất plugin:

```text
product/ai_extensions/gallery_z_bme/
  __init__.py     GalleryZBMEAI: boundary Product
  runtime.py      worker CPU riêng và kiểm input Product
  manifest.json   base weights/front/rule/provenance hashes
```

AIService vẫn cung cấp quyền, gallery, queue và trạng thái job. Adapter chỉ nhận query/reference đã được phép, không sở hữu COM, không tự quét toàn bộ thư mục `data` hoặc dùng gallery người dùng trong checkpoint.

Tái sử dụng công thức thuần `combine` và policy tie/BME đã version ở `robonose_s3/handoff_bme.py`, hoặc tách thành thư viện lõi thuần dùng chung có test parity. Không copy một bản công thức khác rồi để Product và dev sai lệch sau này.

Không tạo instance web dev `ComparisonModels` trong Product để lấy gallery, không gọi `run_reconstructed` nguyên khối vốn dùng resolver/registry/trace của dev, không gọi HTTP sang server8000. Product cần loader/input boundary riêng, nhưng phần toán phải khớp bản tái dựng đang được duyệt.

### 3.2 Hợp đồng adapter

| Method | Hành vi mới |
| --- | --- |
| get_model_status(REFERENCE) | Sẵn sàng khi đầy đủ V3/V4/F36/front/nearCNN và worker còn hoạt động |
| prepare_reference(sample, person_id) | Kiểm raw, chuẩn bị representation đa nhánh, lưu fingerprint đúng pipeline |
| get_model_status(IDENTIFICATION) | Đúng phiên bản Gallery Z+BME tái dựng; không nhận READY của legacy thay thế |
| identify(query, references) | Common-valid gallery, Gallery Z+BME, person-level candidates/winner |
| detect_coffee(query) | Dùng nhánh cà phê cũ, giữ preprocessing/weights/decision hiện tại |
| verify(...) | Stub chức năng đã bỏ nếu boundary cũ vẫn yêu cầu callable; không cung cấp1:1 mới |

Boundary hiện tại kiểm plugin có các method và chỉ truyền `settings` cho class legacy được chỉ định. Khi thêm plugin phải cập nhật wiring constructor để plugin mới nhận Settings thật, gồm data_root/manifest/CPU/timeout, không âm thầm dùng đường dẫn mặc định.

Một worker AI Product được quản lý vòng đời rõ ràng, nạp model một lần, cache có giới hạn, CPU threads theo Settings. Không tạo một worker cho mỗi reference hoặc giữ worker dev dùng chung với Product. Nếu worker lỗi/timeout thì trả trạng thái thật, không tự mở lại thiết bị hoặc fallback model cũ.

Trạng thái identity và coffee độc lập: Gallery thiếu artifact không được làm coffee mất sẵn sàng nếu nhánh coffee vẫn hợp lệ; ngược lại cũng vậy.

### 3.3 Môi trường và config

Dùng **`.venv-product`**, không dùng/chỉnh `.venv` dev. File requirements-ai hiện khai báo NumPy2.4.6/Torch2.15.0; cần kiểm môi trường Product thực tế khi triển khai, không suy rằng dev chạy được là Product đã cài đủ.

Config đề xuất có adapter mới:

```json
{
  "ai_adapter": "plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI",
  "ai_pipeline_manifest": "product/ai_extensions/gallery_z_bme/manifest.json"
}
```

Đây là ví dụ **chưa ghi vào config đang chạy**. Thêm field/validate/path resolution cho manifest nếu chọn cấu trúc này; Settings dataclass hiện không tự hiểu field mới. Giữ nguyên database_path/data_root/port/serial/timing của cấu hình người dùng. Phải xác định file config thực được Settings.load chọn, không chỉ đổi example rồi cho rằng đã chuyển hệ thống.

Timeout hiện của Product là30s trong example, adapter legacy dùng budget con khoảng80% timeout ngoài. Pipeline mới nhiều nhánh cần đo latency và chọn budget đồng bộ cho AIService/worker/preflight; không chỉ tăng timeout con rồi để tầng ngoài coi worker bị treo. Không cam kết sẵn con số latency từ fixture dev.

## 4. Chuẩn bị reference mới và dữ liệu đã đăng ký

### 4.1 Đăng ký mới theo luồng UX

```text
Chọn hồ sơ → Bắt đầu thu → Chốt/lưu/link/thay reference an toàn
    → tự REFERENCE bằng Gallery Z+BME → báo hoàn tất
```

Không chọn lại person hoặc task ở chi tiết mẫu. Chuẩn bị reference có thể lưu representation gồm V3-64, V4-unfiltered-192, F36-36 và near-CNN-64 khi near hợp lệ, tổng tối đa356 giá trị; thêm near eligibility/fallback, warnings và hashes. Không lưu tensor giả khi near không hợp lệ; dùng cờ/null theo schema.

Những vector này đủ để tính cặp score và đóng góp6 nhóm Features36; không nhất thiết lưu toàn bộ tensor6×120 trong DB. Query đi cùng pipeline để không trộn không gian biểu diễn.

### 4.2 Reference hiện có không cần thu lại chỉ vì đổi pipeline

Không dùng lại artifact `robonose.product.legacy_embedding.v1`64 chiều cho Gallery Z+BME. Nếu raw/metadata cũ đầy đủ và tương thích, server tự chuẩn bị representation mới từ raw chỉ đọc.

Đề xuất migration theo version:

1. Liệt kê reference REGISTERED hiện hành theo quyền, mode, consent.
2. Kiểm raw/hash/schema/profile/timing và protocol, không suy nhãn từ tên mẫu.
3. Tạo job REFERENCE mới có idempotency theo sample_id+pipeline_fingerprint.
4. Lưu artifact mới theo version, giữ artifact legacy để rollback và đọc lịch sử.
5. Đánh dấu sẵn sàng **cho pipeline mới** khi job mới thành công. Boolean ai_ready cũ không đủ chứng minh tương thích.

Có thể dùng một cấu trúc artifacts theo fingerprint hoặc bảng artifact riêng nếu cần; không ghi đè duy nhất `qc.feature_artifact` rồi làm mất khả năng rollback. Nếu phải thay schema, migration additive và backup như kế hoạch luồng User.

Mẫu không tương thích được ghi lý do, không sửa raw để ép qua QC và không tự yêu cầu toàn bộ người dùng thu lại. Chỉ những mẫu thực sự thiếu/hỏng dữ liệu mới cần thu lại, qua luồng có8 biểu đồ đã chốt.

## 5. Gallery Product và đơn vị danh tính

Gallery lấy từ DB Product: reference hiện hành, đúng owner/quyền, person ACTIVE/consent hợp lệ, cùng mode, finalized và đúng readiness/fingerprint. Không truy cập hồ sơ tài khoản khác hoặc trộn hardware với simulation/emulation.

Không đồng nhất ProductSample.id, Measurement.id, person_id và metadata.trial_id. Adapter phải giữ mapping ổn định giữa sample Product và UUID raw đã kiểm, để chấm đúng mẫu rồi trả đúng người.

Trong nhận diện:

- Query và mọi reference phải qua cùng V3/V4-unfiltered/F36 version. Mẫu lỗi ở một nhánh bị loại khỏi cả ba cột trước Gallery Z.
- Không còn reference hợp lệ: NO_REFERENCE, không gán tên từ gallery cũ.
- Có một reference: vẫn có thể cho tên gần nhất với metadata “chỉ một ứng viên”, nhưng cột Gallery Z là hằng và không thể dùng điểm đó làm bằng chứng phân biệt. Chi tiết phải ghi giới hạn; không biến0 điểm thành0% xác suất.
- BME chỉ dùng subset near hợp lệ như rule; reference fallback có thể vẫn tham gia fusion nền nếu qua QC, không tự loại chỉ vì không kích hoạt BME.
- Chặn self-match/cùng raw. Nguồn mẫu đã lưu ở User nên ưu tiên query, không lấy chính mẫu đăng ký đang active làm phép nhận diện đánh giá.

Khi hồ sơ cũ còn nhiều reference, **fusion/BME vẫn chấm theo mẫu UUID trước**, rồi gộp người bằng điểm tốt nhất sau fusion. Không gộp người trước Gallery Z hoặc lấy mean mới tùy ý, vì đổi thứ tự này là đổi thuật toán. Sau đăng ký lại, kế hoạch UX giữ một reference hiện hành/người/mode nên mapping đơn giản hơn.

Top3 hiển thị ba person_id khác nhau. Tie giữa các mẫu cùng người không tự tạo tie giữa hai người; tie giữa hai person có điểm cao nhất trong dung sai phải được phản ánh, không chọn tên theo UUID.

Snapshot gallery/consent/fingerprint được kiểm lại trước commit kết quả. Reference bị thay hoặc consent thu hồi khi đang chạy có thể khiến kết quả cần chạy lại, không trả một tên không còn được phép.

## 6. Output và giao diện kết quả

Output Product mới cần chứa tối thiểu:

- `decision=RANKED_ONLY`, calibrated=false; winner_person_id hoặc null khi tie/error.
- `score_type=gallery_z_bme_fusion`, higher_is_better=true; không gán nhãn cosine cho final score.
- candidates theo person_id với sample chứng cứ, rank, final_score/base_score và component scores khi mở chi tiết.
- Pipeline/rule/front/member/manifest versions, smoothing V4=none, runtime provenance tái dựng.
- Requested/used/skipped references, gallery fingerprint, near eligibility, BME promotion diagnostics.
- Raw/metadata hashes, collection_protocol_version và source mode.

AIService/frontend hiện có nơi chỉ đọc trường `similarity` và ghi nhãn “cosine”. Cần sửa hợp đồng thành score+score_type rõ ràng, hoặc mapping tương thích có version; không nhét điểm Z+BME vào `similarity` rồi để UI diễn giải thành cosine[-1,1]. Không round trước rank/tie/promotion.

Giữ UI đã chốt:

```text
Danh tính gần nhất

        NGUYỄN VĂN A

[Chi tiết kết quả]
```

Chi tiết mới có bảng Top1/2/3 và **Điểm đối sánh Gallery Z+BME**, giải thích cao hơn đứng trước, không phải xác suất. Có “Xem tất cả” để xem các người còn lại. Nếu BME đã nâng hạng, chi tiết cho biết có điều chỉnh hạng; không giấu base/final score hoặc claim đó là độ tin cậy được hiệu chuẩn.

Thông tin tái dựng/experimental có trong chi tiết và phần trạng thái AI/Admin, không biến màn User thành một báo cáo kỹ thuật dài. Nhãn MOCK/Simulation/Emulation vẫn đúng nguồn. Không hiện tên người giả khi model unavailable, gallery rỗng hoặc chỉ là mock kết quả danh tính.

## 7. Trình tự chuyển đổi, kích hoạt và rollback

| Stage | Công việc | Điều kiện qua |
| --- | --- | --- |
| A — lõi tính toán | Chuẩn hóa API thuần dùng chung, giữ bản tái dựng/rule version | Score/base/final/tie/BME khớp bản dev tái dựng, không claim parity source gốc |
| B — plugin Product | Worker/data boundary/REFERENCE/IDENTIFICATION, coffee giữ riêng | Input/quyền/mode/hash/timeout đúng, không gọi web dev |
| C — chuẩn bị dữ liệu | Reprepare reference cũ theo fingerprint mới | Không sửa raw; biết rõ số sẵn sàng/không tương thích và lý do |
| D — luồng UX | Tự đăng ký/thay reference/nhận diện, kết quả tên lớn + details | Không phải chọn lại hồ sơ/task, không submit AI trùng |
| E — chuyển mặc định | Config thực chọn GalleryZBMEAI sau software checks | Legacy không còn là pipeline nhận diện mặc định; không fallback âm thầm |
| F — nghiệm thu thật | Người vận hành chạy các lượt mới theo protocol | Báo cáo kết quả thật, chưa hứa đạt benchmark bàn giao |

Việc chuẩn bị dữ liệu/chạy đối chiếu offline dùng raw hợp lệ không mở COM. Khi đổi config đang có phiên thu, kết thúc phiên an toàn rồi restart có chủ đích; không để hai backend cùng sở hữu thiết bị.

Rollback bằng cấu hình adapter legacy sau restart an toàn, với artifact/cache gắn version đúng. Không restore đè DB/raw hoặc đổi tên kết quả cũ thành kết quả model mới. Lịch sử nhận diện giữ model_version của job đã chạy.

## 8. Kiểm thử bắt buộc khi triển khai

1. Parity **với bản tái dựng dev** trên cùng input/gallery: V3, V4-unfiltered, F36, nearCNN, Z-score, base/final, BME eligibility/promotion và tie. Không lấy V4 MA3 hoặc12/18 trong tài liệu làm oracle.
2. Coffee cho cùng output/weights/preprocessing trước và sau khi đổi adapter; identity thiếu model không tự làm coffee unavailable.
3. Cache/ref artifact legacy64 không bị đọc như representation mới; thay raw/metadata/front/rule/weights làm invalidation theo fingerprint.
4. Đăng ký sau thu tự chuẩn bị mới, nhận diện sau thu tự chạy; refresh/nhiều tab/restart không tạo job trùng hoặc tự thu tiếp.
5. Gallery gồm1/2/3/nhiều người, người có nhiều mẫu cũ, fallback near, std0, đồng hạng theo mẫu/người; Top3 không lặp người.
6. Quyền owner/consent/mode/self-match/raw duplicate và snapshot thay giữa job; không suy person từ tên folder hoặc ID checkpoint.
7. Reprepare mẫu cũ không sửa byte raw; mẫu không tương thích có lý do, không silent-drop toàn bộ người mà chỉ báo sẵn sàng.
8. Mock/emulator E2E cho luồng; real-weight fixture dùng timing/protocol tương thích và không gán kết quả tổng hợp thành accuracy thật. Giữ chặn accelerated collection nếu adapter chưa hỗ trợ, không tắt QC để làm test pass.
9. Product backend tests, frontend tests, TypeScript check, build, desktop E2E; xác thực score label không còn cosine/percentage cho final Z+BME.
10. Kiểm process/timeout/CPU/RAM, cache và queue có giới hạn, byte hashes model/firmware/dev/data trước/sau. Không mở COM hoặc nạp firmware khi triển khai phần mềm.

## 9. Giới hạn cần giữ rõ

Phần mềm có thể tích hợp bản Gallery Z+BME tái dựng hiện tại. Chưa có cơ sở khẳng định nó ổn định hơn legacy trên mọi người/phiên hoặc giống nguồn gốc gói bàn giao. Gallery mới của Product và protocol tự động60/90/120/60 khác bối cảnh đánh giá cũ; cần các lượt độc lập để đánh giá sau chuyển đổi.

Không có threshold cùng người/người lạ, FAR/FRR/EER hoặc xác suất danh tính mới trong scope này. Kết quả chính dùng chữ **gần nhất**. Nếu cần hệ xác thực an ninh hoặc quyết định đúng/sai, đó là phạm vi hiệu chuẩn khác.

Không bổ sung Fixed Z, DMS/MoE/reranker, chọn nhiều model cho User hoặc UI quản trị model mới trong tác vụ này. Web dev vẫn giữ các lựa chọn thử nghiệm riêng.

## 10. Nguồn đối chiếu

- [Kế hoạch UX User](KE_HOACH_DON_GIAN_HOA_WEB_USER_20261213.md).
- [Báo cáo hai BME tái dựng ở web dev](DEV_MULTI_PIPELINE_REPORT.md).
- [Phân tích gói mới và thiếu runtime nguồn](KE_HOACH_TICH_HOP_MODEL_MOI_20261213.md).
- [Rule/runtime tái dựng hiện tại](../robonose_s3/handoff_bme.py).
- [Plugin Product legacy](../product/ai_extensions/legacy_models/__init__.py), [runtime Product](../product/ai_extensions/legacy_models/runtime.py).
- [AIService và adapter loader](../product/backend/services/ai.py), [Settings](../product/backend/config.py), [config AI example](../configs/product.ai.example.json).

Chưa tạo plugin/config/migration/artifact mới trong lượt lập kế hoạch; chưa đổi model thực tế, cài môi trường, chạy nhận diện hoặc sửa dữ liệu.
