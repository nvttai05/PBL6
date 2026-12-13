# Kế hoạch tích hợp model web dev vào RoboNose Product

Ngày lập: 04/12/2026. Trạng thái: **kế hoạch, chưa triển khai**.

## 1. Mục tiêu và phạm vi

Đưa hai model hiện có vào web User/Admin bằng điểm mở rộng AI của Product:

1. Chuẩn bị mẫu tham chiếu cho hồ sơ đăng ký.
2. Xác minh mẫu query với một danh tính được chọn.
3. Nhận diện bằng xếp hạng các danh tính được phép trong database Product.
4. Phát hiện dấu hiệu cà phê, độc lập với tác vụ danh tính.

Giữ nguyên firmware, quy trình thu, API nghiệp vụ và giao diện hiện tại ngoài những bổ sung cần thiết để hiển thị trạng thái AI thật. Không thay trọng số, không train lại, không tự chốt ngưỡng. Không sửa, chuyển hoặc xóa raw/model cũ. Không triển khai trong lúc lập kế hoạch này.

Triển khai phần mềm dùng dữ liệu kiểm thử cô lập, không mở COM, reset MCU hoặc bật tải. Đo đánh giá vật lý là bước nghiệm thu riêng do người vận hành thực hiện sau khi phần mềm đạt yêu cầu.

## 2. Hiện trạng đã đối chiếu source

| Thành phần | Đang có | Cách sử dụng dự kiến |
| --- | --- | --- |
| ResCNN64 | `models/rescnn64/20261119_053351_6b8717/`, encoder và tiền xử lý ở `robonose_s3/rescnn64.py` | Tái sử dụng encoder/preprocessing; không dùng gallery train làm database người dùng |
| Cà phê | `robonose_s3/coffee_detection/`, tham số logistic regression trong `model.json` | Tái sử dụng `extract_features` và `predict_trial` |
| Product AI | `product/backend/services/ai.py`, plugin đủ năm method | Implement plugin thật, giữ mock/unconfigured |
| Mẫu Product | Raw finalized, UUID, hash, metadata, intervals, protocol, QC | Đầu vào duy nhất của adapter vận hành |
| Gallery Product | Lọc REGISTERED, consent ACTIVE, owner, mode; loại self/hash trùng | Dùng nguyên phạm vi do service cấp |
| Job AI | Queue 16, timeout, lưu kết quả và reference snapshot | Giữ cơ chế nghiệp vụ, bổ sung cách xử lý worker thật |

Đọc cùng `PRODUCT_AI_INTEGRATION.md`, `MODEL_RESCNN64_INTEGRATION.md`, `PRODUCT_RUN.md`, `RA_SOAT_PHAM_VI_ROBONOSE_WEB_V2.md` và AGENTS.md.

### Giới hạn cần phản ánh đúng

- Artifact ResCNN64 chưa có ngưỡng similarity/margin hiệu chuẩn. `report.json` là full_fit, 77 mẫu/9 nhãn, không có test group độc lập; không dùng kết quả trên train để công bố accuracy.
- Code cũ hiện trả `RANKED_ONLY` khi chưa hiệu chuẩn, nhưng vẫn có thể kèm `predicted_id`. Product phải diễn giải là **ứng viên gần nhất**, không biến thành danh tính đã xác nhận. Tài liệu cũ có chỗ ghi predicted_id=null; lấy trạng thái/thực thi làm căn cứ và ghi rõ khác biệt khi bàn giao.
- `references.json` hiện là gallery gắn artifact, không phải các hồ sơ Product và không được tự nhập vào tài khoản.
- Source huấn luyện gốc chưa tìm thấy trong workspace. Hash artifact và unit test chỉ chứng minh tính toàn vẹn/hợp đồng hiện tại, chưa chứng minh tương đương hoàn toàn với pipeline train.
- Lỗi thu cũ ngày 04/12 về thay thế metadata trên Windows và MCU `host_off` là việc riêng. Tích hợp AI không sửa được lỗi lưu dữ liệu/khởi tạo thiết bị này; chúng phải được giải quyết trước nghiệm thu đo thật.

## 3. Các quyết định triển khai đề xuất

### 3.1 Plugin riêng trong Product

Tạo package dự kiến `product/ai_extensions/legacy_models/`, gồm adapter, runner encoder, bộ kiểm tra tương thích và giao tiếp worker. Tên file có thể điều chỉnh theo cấu trúc repo khi triển khai.

Plugin implement đủ `get_model_status`, `prepare_reference`, `verify`, `identify`, `detect_coffee`. Dùng `plugin:product.ai_extensions.legacy_models:LegacyModelsAI` sau khi module thực sự tồn tại.

Không gọi HTTP sang web dev. Không yêu cầu web dev chạy song song. Không sửa `configs/run.json` của dev hoặc cấu hình local hiện có để tự bật AI.

Không gọi trực tiếp `predict_identity()` để lấy danh tính Product: hàm đó tra gallery artifact. Runner Product tái sử dụng `prepare_trial()` và kiến trúc encoder hiện có, nạp cùng checkpoint/settings với kiểm tra hash/state dict, nhưng nhận references do Product cung cấp. Tránh lệ thuộc private method bằng một wrapper Product có kiểm chứng số học; không sao chép toàn bộ thuật toán sang phiên bản riêng.

### 3.2 Môi trường và worker

- Dùng `.venv-product`; bổ sung file requirements AI riêng có phiên bản đã kiểm chứng cho Python 3.11/Windows, không thay `.venv` dev.
- Ưu tiên PyTorch CPU; không bắt buộc GPU/CUDA. Chốt dependency sau thử cài/import thực tế, không mặc định lock dev tương thích Product.
- Ưu tiên một subprocess AI của Product, dùng chính `.venv-product`, nạp model một lần và xử lý tuần tự. Không có quyền sở hữu Serial trong worker AI.
- Giao tiếp JSON có giới hạn kích thước, request ID, whitelist tác vụ; stdout dành cho protocol, stderr cho log. Chạy nền không mở cửa sổ Windows.
- Giữ queue hữu hạn của service. Timeout phải kết thúc và thu hồi subprocess bị kẹt; không tạo vô hạn worker/thread mới. Đóng backend phải thu hồi child process.
- Giới hạn thread CPU/cache bằng cấu hình tin cậy và đo tải trên máy đích. Không khẳng định tách process tự bảo đảm realtime.
- `get_model_status()` chỉ đọc readiness đã cache sau preflight, không load Torch hoặc suy luận mỗi lần polling.
- Hai task family có readiness độc lập: lỗi Torch/ResCNN không khóa cà phê nếu model cà phê còn hợp lệ.

Adapter hiện không nhận settings qua constructor. Chỉ bổ sung cơ chế truyền cấu hình cần thiết bằng đường tương thích ngược, hoặc file cấu hình AI tin cậy riêng; không nhận đường dẫn model từ request frontend.

### 3.3 Trạng thái kết quả

| Tình huống | Kết quả Product |
| --- | --- |
| Đăng ký mẫu đạt QC/preprocessing, embedding hợp lệ | Chuẩn bị reference thành công |
| Xác minh, chưa hiệu chuẩn | `SIMILARITY_ONLY`; ghi rõ chưa xác nhận danh tính |
| Nhận diện, chưa hiệu chuẩn | `RANKED_ONLY`; ứng viên và điểm tương đồng thật |
| Có ngưỡng được bàn giao, kiểm chứng và phiên bản hóa | Mới mở VERIFIED/NOT_VERIFIED hoặc MATCHED/UNKNOWN |
| Cà phê dự đoán thành công | `DETECTED` / `NOT_DETECTED` từ quyết định model cũ |
| Thiếu model/dependency | `MODEL_NOT_CONFIGURED` theo tác vụ |
| Raw hoặc protocol không phù hợp | `UNAVAILABLE` và mã lý do cụ thể |
| Không có reference được phép dùng | `NO_REFERENCE` |
| Worker lỗi/timeout | `FAILED`, có mã kỹ thuật; không trả kết quả giả |

Không đổi cosine thành xác suất hoặc phần trăm tin cậy. Không suy ra sức khỏe, việc uống cà phê hoặc bảo đảm sinh trắc học từ kết quả cà phê.

Service hiện coi decision không hợp lệ là lỗi và chưa có đường trả UNAVAILABLE rõ cho mọi output của plugin. Cần bổ sung ngoại lệ/result envelope có kiểu để ánh xạ đúng UNAVAILABLE; không nhét status vào payload rồi vô tình commit thành công. Đây là thay đổi backend nhỏ, cần test tương thích plugin cũ.

## 4. Kiểm chứng tiền xử lý trước tích hợp

### 4.1 Hợp đồng ResCNN64 cần giữ

- Dataset v1, COMPLETE, finalized, UUID và hash đúng.
- 60 điểm BASELINE, 120 điểm EXPOSURE, 1 Hz, khoảng cách sai số tối đa 0,1 giây.
- Thứ tự sáu kênh: TGS2602, MQ3 #1, MQ135 #2, MQ3 #2, BME gas, độ ẩm.
- Nền là median 30 điểm cuối BASELINE. Gas dùng log tỷ lệ exposure/nền; năm kênh còn lại dùng hiệu exposure−nền.
- Chuẩn hóa bằng center/scale của model.json, không fit scaler mới trên query hoặc gallery Product.
- Tensor float32 6×120; embedding đơn vị 64 chiều.
- Giữ chính sách validity, drift/warnings theo artifact. `baseline_warn=true` không đồng nghĩa bỏ mọi kiểm tra chất lượng.
- Kiểm PWM80, channel map, ADS LSB/divider, BME profile và các thông số trong artifact. Không tự sửa metadata cho đủ điều kiện.

### 4.2 Bộ đối chiếu với nguồn train

Tìm lại gói `odor_embed (1).zip` được tài liệu ghi nhận; kiểm hash nguồn. Thu thập code reader/preprocessing/train, phiên bản thư viện, mẫu raw dùng train và nếu có tensor/feature đã xuất. Không giải nén đè data hoặc model cũ.

Chạy cùng mẫu qua pipeline train gốc và runtime cũ, rồi so từng bước: chọn dòng/kênh, nền, delta/log, scaler, tensor, embedding. Với cà phê, so vector 10 đặc trưng, chuẩn hóa, điểm tuyến tính và quyết định. Kiểm nhiều mẫu của nhiều phiên, gồm trường hợp biên/cờ lỗi; không chỉ một mẫu dự đoán đúng.

Lưu sai số max/mean và dung sai đã giải thích theo dtype/nền tảng. Kiểm bất biến hash raw trước/sau. Nếu source train chưa có, vẫn xây adapter/test nối hệ thống nhưng ghi **chưa xác minh tương đương train**, không tự tuyên bố đã khớp.

### 4.3 Tương thích quy trình Product

Product mặc định 60 BASELINE → 90 WAIT_EXPOSURE → 120 EXPOSURE → 60 RECOVERY. WAIT vẫn SAMPLE/PWM80 và có thể làm thay đổi đáp ứng dù không đi vào tensor model.

- Dùng nhãn pha và intervals hiệu lực, không cắt theo vị trí dòng cố định trong raw toàn lượt.
- Không gộp WAIT vào EXPOSURE hoặc lấy lại 90 giây WAIT làm baseline.
- Ghi nhận các cấu hình timing tùy chỉnh của admin; không làm tròn/cắt/nội suy để ép hợp đồng 60/120.
- Kiểm thực tế boundary pha của core có luôn tạo đúng 60/120 dòng ở 1 Hz hay không. Nếu không, trả lý do; chỉ thiết kế cách thích ứng sau khi có căn cứ từ nhóm AI, không âm thầm đổi preprocessing.
- Mẫu simulation/emulation chỉ kiểm plumbing, không chứng minh model tương thích mùi thật. Timing rút ngắn phải bị từ chối nếu vi phạm input contract.
- Tách kiểm chứng số học và đánh giá phân bố tín hiệu/hiệu năng trên protocol mới. Chưa có đánh giá thì hiển thị giới hạn sử dụng thử nghiệm, không công bố độ chính xác.

## 5. Gallery và vòng đời reference

1. User chọn person trước Start; thu và lưu mẫu theo quy trình hiện có.
2. Sau finalized + DB commit, tác vụ chuẩn bị reference tạo embedding bằng encoder cũ.
3. Lưu artifact JSON nhỏ trong `qc.feature_artifact`: schema, model/preprocessing version, hash checkpoint/settings/raw, sample/trial/person ID và embedding. Không lưu đường dẫn raw để frontend hiển thị.
4. Dùng thao tác chuẩn bị reference hiện có trong thư viện cho đợt đầu; không tự tạo job ngoài lựa chọn người dùng. Tự động chuẩn bị sau đăng ký chỉ bổ sung khi cần và có chống chạy lặp.
5. Khi query, chỉ dùng refs service đã cấp; kiểm lại artifact/hash/version. Mẫu chưa chuẩn bị có thể encode trong worker theo cùng pipeline, nhưng không tự sửa trạng thái đăng ký trong DB. Reference không tương thích phải bị loại có lý do; không còn ref hợp lệ thì NO_REFERENCE.
6. Dùng UUID person Product làm danh tính; tên là display name hiện hành. Không ánh xạ bằng chuỗi nhãn hoặc tên folder.
7. Áp dụng cosine và cách chọn mẫu gần nhất mỗi person của code cũ, loại self/hash trùng; thứ tự tie phải ổn định. Ghi sample thắng vào kết quả. Đây là tái sử dụng hành vi cũ, không thử metric/gộp mẫu mới.
8. Không dùng centroid classifier hoặc nhãn train để thay gallery động. Người mới có thể tạo embedding, nhưng khả năng tổng quát hóa sang người chưa xuất hiện trong train vẫn cần đánh giá.
9. Consent/revoke, ownership và mode tiếp tục kiểm lại khi commit. Cache có giới hạn, khóa theo model/preprocessing/raw hash; không được khiến reference bị thu hồi xuất hiện lại.

Giữ bảng DB hiện tại nếu JSON artifact đáp ứng. Chỉ thêm migration khi chứng minh cần, không lập bảng embedding mới mặc định. Trạng thái REGISTERED hiện không đủ để suy ra đã có feature_artifact tương thích; cần kiểm riêng readiness.

## 6. Tích hợp cà phê

- Gọi pipeline cũ trên raw chỉ đọc của sample Product, không phụ thuộc person/gallery hoặc model danh tính.
- Giữ hai tín hiệu, mười đặc trưng, cửa sổ thời gian, validity/coverage và tham số model hiện có.
- Phiên bản preprocessing cà phê tách khỏi ResCNN64. Manifest Product mới ghi hash module/model được sử dụng mà không sửa model.json cũ.
- Map `PREDICTED/has_coffee` sang DETECTED/NOT_DETECTED; map UNAVAILABLE sang UNAVAILABLE. Không đổi dữ liệu không đủ thành NOT_DETECTED.
- Bổ sung kiểm tương thích sensor/unit/profile/protocol cho cà phê tại adapter; phân biệt các điều kiện kiểm được từ code với điều kiện train còn thiếu chứng cứ. Không mặc định mọi yêu cầu ResCNN cũng chính là hợp đồng train cà phê.

## 7. Kế hoạch thực hiện theo giai đoạn

| Giai đoạn | Công việc | Điều kiện hoàn thành |
| --- | --- | --- |
| AI-00: Chốt bằng chứng | Inventory/hash artifact; tìm source train; bộ input/output chuẩn; rà timing Product | Báo cáo rõ đã xác minh/thiếu bằng chứng, không tự sửa dữ liệu |
| AI-01: Runtime | Dependency AI riêng, runner/subprocess, preflight/readiness, timeout/shutdown | Load thật; cà phê độc lập; thiếu/hỏng model không làm chết thu |
| AI-02: Preprocessing | Wrapper tái dùng code cũ, kiểm schema/profile/protocol; đối chiếu số học | Tensor/embedding và feature cà phê khớp nguồn đã có; raw hash bất biến |
| AI-03: Gallery | prepare_reference, version/cache, ownership/revoke, đối sánh động | Đăng ký person Product mới; không rò nhãn/gallery cũ; self-match bị loại |
| AI-04: Tác vụ AI | Verify/identify/coffee; kết quả không hiệu chuẩn; UNAVAILABLE mapping | Kết quả thật có version/hash, không có xác suất/danh tính xác nhận giả |
| AI-05: Web và hồi quy | Nối UI hiện có, test backend/frontend/E2E, tải đồng thời | Không mất chức năng thu/lưu/User/Admin; nhãn mode/model rõ |
| AI-06: Đánh giá và bàn giao | Đối chiếu protocol mới, hướng dẫn cấu hình/rollback; báo cáo giới hạn | Tách nghiệm thu software khỏi model accuracy và hardware |

Không đợi source train để dừng mọi việc: AI-01 và contract test có thể làm độc lập. Thiếu source chỉ chặn kết luận tương đương train; thiếu ngưỡng chỉ chặn kết luận danh tính xác nhận, không chặn xếp hạng/độ tương đồng.

## 8. Kiểm thử và nghiệm thu

### Kiểm thử số học và đầu vào

- Tensor/embedding từ runner Product so với runtime cũ trên cùng raw; thêm đối chiếu train khi có nguồn.
- Feature/score/quyết định cà phê so với pipeline cũ.
- Thiếu dòng, sai Hz/thứ tự/đơn vị/profile, NaN/null/cờ lỗi, gas không dương, kênh hằng, drift, timing rút ngắn và metadata thiếu.
- Artifact thiếu/sai hash; dependencies thiếu; settings/checkpoint không khớp. Không dùng raw cũ làm fixture bị chỉnh sửa.

### Kiểm thử nghiệp vụ và vận hành

- Nhiều mẫu/người, nhiều người/tài khoản, tài khoản khác, admin, consent thu hồi, mode khác, self/raw trùng, reference chưa chuẩn bị hoặc khác model version.
- Chuẩn bị lại reference, query chạy nhiều lần, idempotency, restart trong job, queue đầy, timeout và subprocess bị kẹt.
- Không có ngưỡng: chỉ SIMILARITY_ONLY/RANKED_ONLY; không có danh tính đăng ký phù hợp không tự suy UNKNOWN bằng ngưỡng tùy ý.
- Lỗi identity vẫn chạy coffee; lỗi AI không đổi COMPLETE/raw hoặc gửi lệnh điều khiển tải.
- Acquisition emulator song song inference: đo queue/writer gap/heartbeat, độ trễ API, CPU/RAM và shutdown. Không coi emulator là hardware nghiệm thu.
- Backend suite hiện có, frontend tests, TypeScript check/build và E2E các tác vụ mới. Kiểm UI desktop/mobile cho kết quả dài, nhiều ứng viên và thông báo lỗi.

### Phân biệt ba mốc hoàn thành

1. **Tích hợp phần mềm đạt:** model thật load/chạy qua Product, gallery đúng, contract/regression đạt trên fixture cô lập.
2. **Model phù hợp protocol mới:** có đánh giá trên mẫu thật độc lập theo phiên/ngày, không trùng mẫu train/reference/query. Báo cáo performance riêng cho identity và coffee.
3. **Xác nhận danh tính đạt:** có protocol hiệu chuẩn riêng cho verify 1:1 và identify 1:N, gồm người ngoài gallery; ngưỡng/metric được người phụ trách AI chốt. Không tự dùng ngưỡng identify cho verify.

Chỉ báo đạt mốc nào khi có lệnh, kết quả và bằng chứng tương ứng. Không tự đưa ra con số accuracy/FAR/FRR mục tiêu khi chưa được chốt.

## 9. Cấu hình, triển khai và rollback

- Tạo ví dụ cấu hình AI mới, đường dẫn model cố định do admin tin cậy quản lý, hash manifest, chính sách protocol và tài nguyên worker. Không ghi đè config local đang chạy.
- Bật plugin qua config rồi restart Product; không hot-swap model giữa job. Không chạy dev và Product cùng COM.
- Mặc định không đổi hardware_enabled/mode hoặc tự mở phiên khi bật AI.
- Kết quả lưu model/preprocessing version, raw hash, reference snapshot, cảnh báo QC/protocol và trạng thái hiệu chuẩn. Candidate ID phải thuộc gallery được phép; payload không lộ path hoặc traceback.
- Rollback bằng `ai_adapter=unconfigured` và restart; giữ lịch sử inference/reference/raw. Model version mới làm artifact cũ không còn tương thích cho suy luận mới, không xóa lịch sử hoặc tự rebuild toàn DB.
- Chỉ bổ sung UI readiness/calibration/cảnh báo và kết quả còn thiếu. Không redesign lại bố cục đã duyệt.

## 10. Sản phẩm bàn giao sau triển khai

- Plugin và worker AI thật của Product; dependency/config mẫu riêng; test fixture và báo cáo parity.
- Test gallery/bảo vệ dữ liệu/timeout và E2E có bằng chứng, không dùng MOCK để chứng minh model thật.
- Cập nhật `PRODUCT_AI_INTEGRATION.md`, `PRODUCT_RUN.md` và trạng thái thực tế trong báo cáo/config target liên quan sau khi nghiệm thu.
- Báo cáo `PRODUCT_REAL_AI_INTEGRATION_REPORT.md`: file thay đổi, hash artifact/raw trước-sau, lệnh kiểm thử, kết quả, ảnh màn hình, giới hạn chưa nghiệm thu và rollback.

Kế hoạch này chọn hướng tái sử dụng model cũ; không yêu cầu train lại. Nếu parity hoặc đánh giá protocol phát hiện không tương thích, dừng kết luận tại phần bị ảnh hưởng, báo bằng chứng và lập thay đổi riêng thay vì tự sửa model hoặc quy trình thu.
