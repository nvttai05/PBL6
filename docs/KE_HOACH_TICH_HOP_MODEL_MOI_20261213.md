# Phân tích gói model mới và kế hoạch tích hợp vào web thu data

Ngày lập: **13/12/2026**, Asia/Saigon. Trạng thái: **chỉ nghiên cứu và đề xuất, chưa triển khai**.

Thư mục được xác định trong workspace: `docs/2 hướng xử lý/ensemble/`, gồm `learned_fusion/` và `gallery_fixed_bme/`. Tài liệu bổ sung: `docs/2 hướng xử lý/KE_HOACH_TICH_HOP_3_ENSEMBLE_WEB_DEV.md`. Đích tích hợp đề xuất là web dev `robonose_s3`, tiếp nối bảy lựa chọn đối sánh hiện tại, không phải Product User/Admin.

Trong lượt phân tích này chỉ đọc tài liệu/source/JSON và nạp checkpoint bằng `torch.load(..., map_location='cpu', weights_only=True)` để kiểm cấu trúc. Không gọi entry point bàn giao, không suy luận trên dữ liệu, không train, cài thư viện, sửa code/config, mở COM hoặc đo phần cứng. File kế hoạch này là đầu ra được tạo.

## 1. Kết luận chính

Gói mới có **sáu phương án triển khai riêng**, không phải sáu CNN mới:

1. Dynamic Model Selection — DMS.
2. Mixture of Experts — MoE.
3. Candidate Reranking.
4. Multi-Preprocessing Reranking.
5. Gallery Z + kiểm tra chéo BME.
6. Fixed Z + kiểm tra chéo BME.

Chúng tiếp tục dùng CNN/MLP V3/V4 và Features36 hiện có, bổ sung tầng chọn expert, xếp hạng hoặc quy tắc nâng hạng. Các file `.pt` mới cỡ 23–24 KB chủ yếu chứa hệ số/scaler/cấu hình/manifest, **không chứa trọn backbone ResCNN64**.

**Đề xuất:** ưu tiên tích hợp hai bản BME dưới dạng thử nghiệm riêng, sau khi bổ sung runtime gốc và tái lập kết quả. Bốn bản learned fusion dành cho nhóm khảo sát, chưa dùng làm mặc định. Không chọn mô hình chỉ vì kiến trúc có vẻ phức tạp hơn.

Hiện **chưa đủ source để triển khai trung thực toàn bộ gói**: sáu file `preprocess_*.py` đều chỉ là wrapper gọi `scripts.compare_ensemble_trials.main`, module không có trong workspace đã kiểm. Các module benchmark/feature builder được tài liệu dẫn tới cũng thiếu. Không nên đoán các feature rồi gắn weights đã học vào một pipeline khác.

## 2. Kiểm kê và mức độ sẵn sàng

| Nhánh | Có trong gói | Vai trò | Còn thiếu để chạy độc lập |
| --- | --- | --- | --- |
| learned_fusion | 4 checkpoint riêng, 1 checkpoint tổng, 4 wrapper, results.json, tài liệu | Head tuyến tính đã học + tham số tiền xử lý | Runtime inference, feature builder và mapping thứ tự feature chính xác |
| gallery_fixed_bme | 2 checkpoint riêng, 1 checkpoint tổng, 2 wrapper, results.json, tài liệu | Preset Z-score + quy tắc kiểm tra BME | Runtime normalization/BME, tie policy và đường chuẩn bị tensor/score gốc |
| Tài liệu cấp trên | Kế hoạch cập nhật kết quả 10/12 | Giải thích thí nghiệm thực tế và các giới hạn | Không thay thế source thực thi |

Có tổng cộng **8 file `.pt`**: 6 artifact từng phương án và 2 artifact tổng. Artifact tổng còn giữ các đối chứng như ranker10 biến, anchored gate hoặc fixed_capped; không tự thêm tất cả thành option web.

Các wrapper không phải hàm tiền xử lý đầy đủ dù có tên `preprocess_...`. Chạy chúng hiện không phải một bước kiểm chứng hợp lệ, vì import module gốc đang thiếu. Những lệnh trong tài liệu dùng đường dẫn máy nguồn `D:/PBL6/...` và layout `models/ensemble/...`; không sao chép nguyên vào máy hiện tại.

## 3. Những điều đã xác nhận trực tiếp từ artifact

### 3.1 Backbone và tham số front

Bốn SHA-256 trong `base_sha256` khớp file đang có trong `BAN_GIAO_ROBONOSE_3_MODELS`:

- `shared_rescnn64/model.pt`.
- `shared_rescnn64/model.json`.
- `01_V3/identity_corrector.pt`.
- `02_V4/identity_ensemble.pt`.

Các đường dẫn tuyệt đối `D:\PBL6_feature\models_v3\...` trong checkpoint là định danh từ máy nguồn. Khi triển khai cần map sang artifact local theo **vai trò + hash**, không sửa byte checkpoint và không tin đường dẫn đó là nơi phải load.

Ba `fronts[*].alignment` khớp chính xác alignment V3/V4/Features36 trong parameters.json đang dùng. `fronts[2].center/scale` khớp feature scaler36 của Features36.

`fronts[0/1].center/scale` cũng có **36 phần tử**, không phải center/scale6 của tensor CNN. Không lấy chúng thay cho `model.json.center/scale`6. Ý nghĩa và chỗ áp dụng trong các feature/front chéo cần được xác nhận bằng source gốc.

Head riêng của bốn file learned fusion khớp head tương ứng trong checkpoint tổng. V4 nhánh filtered trong checkpoint nền có state bằng V3 corrector, nhưng nhánh đó trên web hiện còn được lọc MA3; vì vậy cùng weights không có nghĩa cùng score.

### 3.2 Kiểu head thực tế

| Phương án | Dữ liệu head đã đọc | Tham số head số học | Khác với đề xuất lý thuyết ban đầu |
| --- | --- | ---: | --- |
| DMS | weight3×7, bias3; center7/scale7 | 24 weights+bias | Linear7→3, không phải MLP lớn |
| MoE | weight3×7, bias3; center7/scale7 | 24 weights+bias | Gate tuyến tính, không phải mạng nhiều tầng |
| Candidate Reranking | weight1×6; bias/center/scale=null | 6 | Không tự normalize thêm vector6 bằng scaler tự fit |
| Multi-Preprocessing | weight1×17; bias/center/scale=null | 17 | 9 tổ hợp preprocessing/head, ranker tuyến tính17→1 |
| Ranker evidence đối chứng | weight1×10 trong checkpoint tổng | 10 | Không có wrapper riêng; ngoài sáu option ban đầu |

Các hệ số là cấu trúc list/dict số, không phải một `nn.Module` hoàn chỉnh. Adapter cần dựng đúng phép tính; không thể chỉ gọi `load_state_dict` trên toàn bộ file.

Checkpoint tổng learned fusion ghi `epochs=250`, `l2=0.02`. Adam, learning rate0.035 và chi tiết loss được tài liệu mô tả; chưa có source/log đầy đủ để kiểm chứng độc lập toàn bộ quá trình train.

### 3.3 Dữ liệu fit được ghi nhận

- `archive_manifest`: 68 UUID duy nhất, thuộc 18 session, từ 09 đến 20/11/2026.
- Số lượt từng ngày: 09/11:5; 10/11:4; 16/11:15; 17/11:23; 18/11:12; 19/11:5; 20/11:4.
- Có 47 query OOF được ghi theo bảy ngày: 5,4,10,11,8,5,4. Không đồng nhất 68 raw với 47 query đủ điều kiện có gallery.
- results.json ghi `archive_reference_overlap=63`. Tài liệu nói đây là 63/68 UUID hoặc hash trùng kho tham chiếu ResCNN64. Đây là thông tin bàn giao, chưa tái dựng phép so overlap trong lượt này.
- OOF mô tả kiểm soát phần fit preprocessing/tầng fusion, **không đủ chứng minh query độc lập với tập học backbone**. Không gọi đó là đánh giá hoàn toàn ngoài mẫu của toàn hệ thống.

## 4. Kết quả bàn giao và thứ tự ưu tiên

Đã đọc hai results.json và đếm lại trường `correct` theo query; số đếm khớp các hàng dưới. Đây là **kiểm tính nhất quán JSON**, không phải chạy lại model hoặc xác nhận accuracy mới.

| Cấu hình | Hardware tháng11 | Khác phiên 1–4/12 | Nhóm gọi là xác minh4/12 |
| --- | ---: | ---: | ---: |
| V3 đối chứng | 9/13 | 5/18 | 1/4 |
| V4 bàn giao không lọc | 5/13 | 7/18 | 3/4 |
| Features36 đối chứng | 4/13 | 8/18 | 2/4 |
| DMS | 9/13 | 6/18 | 1/4 |
| MoE | 9/13 | 5/18 | 1/4 |
| Candidate Reranking | 9/13 | 5/18 | 1/4 |
| Multi-Preprocessing Reranking | 6/13 | 4/18 | 1/4 |
| Gallery Z 15/57/28, chưa BME | 10/13 | 9/18 | 4/4 |
| **Gallery Z + BME** | **10/13** | **11/18** | **4/4** |
| Fixed Z 8/66/26, chưa BME | 7/13 | 10/18 | 4/4 |
| **Fixed Z + BME** | **7/13** | **12/18** | **4/4** |

Trên nhóm khác phiên, MRR của Gallery Z+BME là0.7048433; Fixed Z+BME là0.7288360. Không cộng ba mẫu số thành một accuracy tổng vì các giao thức/gallery khác nhau.

Nhóm học được chưa tốt hơn các đối chứng chính. Tài liệu ghi OOF nghiêng mạnh về V3: V3 đúng37/47, V4 đúng12/47, Features36 đúng7/47; chỉ V3 đúng ở21 query, chỉ F36 đúng1, chỉ V4 đúng0. Không có query Huy trong OOF. DMS chọn V3 ở17/18 query tháng12; MoE cho V3 khoảng99% trọng số. JSON có các weights từng query phù hợp nhận xét MoE nghiêng mạnh về V3.

Hai bản BME chỉ thay winner ở hai query `711de148` và `72e8f501`; cùng sửa từ Sơn/Huy sang Tài. Hai lượt này chọn nhau làm reference. Quy tắc được hình thành từ việc phân tích chính các ca đó; 11/18 hoặc12/18 là kết quả khảo sát, không phải test độc lập.

**Ưu tiên đề xuất:** Gallery Z+BME và Fixed Z+BME cùng đợt đầu, để so tính phụ thuộc gallery và khác biệt giữa phiên. Không mặc định Fixed tốt hơn mọi lúc: Fixed cao hơn ở tháng12, Gallery cao hơn ở hardware tháng11. Giữ bốn learned heads ở nhóm nghiên cứu, không mặc định bật hoặc thay E1/E2/E3.

4/4 là truy hồi trên gallery có người đúng. Không phải xác minh1:1 có threshold, không đo FAR/FRR/EER hoặc từ chối người ngoài gallery. Tên nhóm đánh giá không tự biến thuật toán thành bộ xác minh sinh trắc đã hiệu chuẩn.

## 5. Hai bất tương thích phải xử lý trước

### 5.1 V4 không lọc và V4 MA3 là hai dependency khác nhau

Tài liệu gói mới nói rõ chấm V3/V4 **tắt lọc**. Web hiện dùng `V4/median60/std_base/light3_ma3_replicate_filtered.v1` theo phê duyệt trước. Không dùng cột V4 MA3 hiện tại đưa thẳng vào gate/scaler/ranker mới rồi tuyên bố chạy đúng checkpoint.

Đề xuất tạo dependency nội bộ `v4_bundle_unfiltered.v1` dành riêng cho gói mới. V4 đang hiển thị trên web và E1/E2/E3 tiếp tục dùng MA3. Không đổi option V4 cũ, không sửa checkpoint/source bundle.

Nếu muốn khảo sát gói mới với MA3, phải là variant khác fingerprint và đánh giá lại; fixed scaler/learned weights cũ chưa được chứng minh phù hợp với biến thể đó.

### 5.2 Quy tắc 1/3 hiện tại và weights mới

`ensemble.py.validate_profile` hiện chủ động chặn weights khác1/3; registry chỉ nhận ba method tương ứng E1/E2/E3. Đây là hành vi đúng theo yêu cầu đã duyệt, không phải lỗi để bỏ đi toàn cục.

Đề xuất giữ nguyên validator/preset cũ. Thêm family `handoff_20261210` có whitelist riêng:

- Gallery Z+BME: `[0.15,0.57,0.28]`.
- Fixed Z+BME: `[0.08,0.66,0.26]`.
- DMS: chọn expert bằng head đã học, không có weighted sum1/3.
- MoE: weights theo query từ checkpoint, không ép1/3.
- Reranker: hệ số tuyến tính đã học có thể âm; không phải convex weights ba model.

Đây là đặc tính các **option mới được đề xuất**, không phải thay weights E1/E2/E3. Không tự tune, làm tròn, hoặc đổi weights gói mới thành1/3 để vượt validator: làm vậy tạo model khác.

## 6. Công thức hai bản BME và điều kiện triển khai

### 6.1 Điểm nền và chuẩn hóa

Cùng query và effective gallery G, đúng phiên bản front/encoder ở cả hai phía:

```text
s3(q,j) = cosine V3 không lọc
s4(q,j) = cosine V4 không lọc
sF(q,j) = -Euclid Features36
```

Gallery Z dùng mean và std population (`ddof=0`) trên từng cột score của G:

```text
zG_m(j) = (s_m(j)-mean_G(s_m))/std_G(s_m)
SG(j) = 0.15*zG_3(j)+0.57*zG_4(j)+0.28*zG_F(j)
```

Tài liệu nói cột gần hằng đóng góp0. Ngưỡng gần hằng chính xác và tie policy cần lấy từ runtime gốc; không thay tùy tiện bằng ngưỡng web cũ rồi coi parity.

Fixed Z lấy số đầy đủ từ checkpoint:

| Model | μ | σ |
| --- | ---: | ---: |
| V3 | 0.07405074865530448 | 0.2883000818826442 |
| V4 không lọc | 0.18435337108213481 | 0.3288047988131934 |
| Features36 | -11.830222425021418 | 4.674226207832313 |

```text
zFixed_m(j) = (s_m(j)-mu_m)/sigma_m
SF(j) = 0.08*zFixed_3(j)+0.66*zFixed_4(j)+0.26*zFixed_F(j)
```

Không refit từ gallery mới hoặc raw của query; không clip về[-1,1], không đổi sang xác suất. Với preset Fixed, điểm nền của một cặp q-j không đổi chỉ vì thêm ứng viên, **nhưng bước nâng hạng BME ở sau vẫn phụ thuộc gallery**, nên điểm/kết quả cuối không bất biến theo gallery.

### 6.2 Kiểm tra BME không đồng nghĩa chỉ đọc một cảm biến

Theo tài liệu, có thêm **CNN đi thẳng trên tensor tiền xử lý gần exposure của Features36**, trước bước rút36 thống kê. CNN này vẫn nhận6 kênh, không phải CNN chỉ nhận BME.

Gọi `f_q,f_j` là Features36 đã scale. Nhóm kênh gas BME là index4, tương ứng sáu đặc trưng `[24:30]`; nhóm RH là `[30:36]` và vẫn giữ khi bỏ riêng gas BME:

```text
Dc(q,j) = sum_k (f_q[c,k]-f_j[c,k])^2
Dall(q,j) = sum_c Dc(q,j)
DwithoutGasBME(q,j) = Dall(q,j)-DgasBME(q,j)
```

Tạo tập C gồm các ứng viên có near-exposure reference hợp lệ; query cũng phải hợp lệ. Cần ít nhất2 ứng viên trong C. Cùng C được dùng cho ba phép kiểm:

1. CNN đi thẳng và Dall có cùng **một UUID Top-1 duy nhất** là u.
2. DwithoutGasBME có một UUID Top-1 duy nhất khác u.
3. Nếu u chưa đứng đầu fusion nền, nâng u bằng công thức tài liệu:

```text
Sfinal(u) = max_j Sbase(j) + 1e-5*max(1, abs(max_j Sbase(j)))
```

Các score khác giữ nguyên. Đây là **can thiệp thứ tự bằng quy tắc**, không phải bằng chứng score tăng là xác suất tăng.

Query/candidate thiếu near reference chỉ làm không đủ điều kiện BME; nếu vẫn qua preprocessing/QC cơ sở thì vẫn có thể tham gia fusion nền. Thiếu C, fallback, bất đồng hoặc tie trong kiểm tra BME → không promote, giữ kết quả nền. Phải phân biệt việc bỏ qua BME theo quy tắc với lỗi runtime/thiếu trọng số: lỗi runtime không được giấu dưới dạng BME không kích hoạt.

Cần source gốc để chốt predicate near-valid, cách giải base tie, tie tolerance, negative-roundoff trong Dwithout và thứ tự cập nhật score. Các công thức tài liệu đủ để lập thiết kế, chưa thay cho phép kiểm parity thực thi.

### 6.3 Chưa đưa đối chứng A1/gate vào scope đầu

Artifact tổng còn có gate giới hạn và fixed_capped phục vụ đối chứng. A1 guard không kích hoạt trong ba giao thức theo bàn giao; chưa có căn cứ tăng scope UI bằng các variant này. Không trộn gate/A1 vào Fixed/Gallery+BME vì cùng folder chứa weights.

## 7. Bốn learned heads: cách tích hợp dự kiến và thông tin còn thiếu

### DMS và MoE

Tài liệu cấp trên mô tả7 biến theo query: ba margin sau Gallery Z-score; log dịch nền gas BME; cờ đủ near baseline; tỷ trọng A1 trong khoảng cách Features36 tới ứng viên đứng đầu; cờ CNN đi thẳng đồng ý V4.

Head lưu center7/scale7; cần xác nhận **thứ tự chính xác, công thức log/floor, cách xử lý thiếu dữ liệu/ít hơn2 ứng viên, tie, clip và định nghĩa nhánh CNN** bằng code. Không dùng tên mô tả để đoán thứ tự cột.

Sau khi xác nhận runtime, phép tính dự kiến:

```text
u = transform_meta_features(f; center,scale,clip_policy_goc)
logits = W*u+b
DMS: chọn expert có logit lớn nhất, giữ ranking của expert đó
MoE: w = softmax(logits), S(j) = sum_m w_m*zGallery_m(j)
```

Ba sigmoid DMS là competence score đã học, không tự coi là xác suất đúng đã hiệu chuẩn. Softmax MoE là weights gate, cũng không phải xác suất danh tính. Không đổi sang MLP như sơ đồ đề xuất ban đầu.

### Candidate Reranking

Linear6→1 sử dụng ba Gallery Z-score và ba nghịch đảo rank. Cần lấy thứ tự6 cột, rank kiểu dense/ordinal/midrank và tie policy từ source. Weight lớn hoặc âm không được normalize/clamp lại. Bản10 biến chỉ giữ làm đối chứng offline ở giai đoạn sau.

### Multi-Preprocessing Reranking

Tài liệu nói9 tổ hợp = ba preprocessing `mean30/log_a023`, `median60/std_base`, `pre30/std_base` × ba matching heads V3/V4/F36. Vector17 gồm10 biến mở rộng, một điểm CNN gần exposure và6 score chéo; bốn score CNN chéo chia2, hai score F36 chéo chia√2.

Mọi query/gallery phải dùng cùng pipeline ở từng tổ hợp. Cần xác nhận đủ alignment/scaler cho các tổ hợp chéo và mapping17 cột; checkpoint chỉ có ba `fronts`, chưa đủ để tự suy ra toàn bộ phép phối hợp. Không gọi V4/F36 nguyên bản trên tensor front khác rồi mặc định đó là pipeline đã train.

Đây là phương án triển khai sau cùng vì vừa thiếu runtime vừa có chi phí lớn hơn và kết quả bàn giao chưa thuyết phục. Không tăng timeout hoặc số process theo suy đoán “9 model” mà chưa đo.

## 8. Những tài liệu/source cần bổ sung trước coding

Ưu tiên bàn giao module chạy inference gốc và toàn bộ dependency import trực tiếp/gián tiếp. Các tên dưới là tham chiếu có trong tài liệu nhưng chưa thấy ở workspace:

| Nguồn cần có | Để xác nhận |
| --- | --- |
| scripts/compare_ensemble_trials.py | compare_trials/main, dispatch preset, path mapping, output schema |
| scripts/benchmark_learned_ensemble.py | Feature7/6/10/17, tensor fronts, score/rank, head inference |
| scripts/benchmark_robust_ensemble.py | BME eligibility, promote, A1/gate đối chứng và tie |
| scripts/benchmark_three_model_ensemble.py | Gallery/fixed Z, epsilon và nguồn fit thống kê |
| scripts/benchmark_baseline_v5.py | Alignment/front definitions và fallback |
| models_v2/learned.py, models_v4/identity.py, models_v5/benchmark_head_features.py hoặc bản đóng gói tương đương | Hàm nền mà code trên thực sự import; so parity với bundle hiện có |
| tests/test_robust_ensemble.py và test learned tương ứng | Test/fixtures gốc, kết quả kỳ vọng |
| Bộ golden input/output | Raw+metadata có hash, gallery UUID/order, score/rank/tensor/meta-feature đầy đủ |
| Manifest môi trường và source hashes | Python/NumPy/Torch, versions/schema/unit/smoothing, reproducibility |

Không nhất thiết đưa toàn repo train vào app; tốt nhất tách một runtime inference nhỏ, thuần đọc dữ liệu, kèm các hàm phụ thuộc và golden fixtures. Bản package phải chạy trên một thư mục sạch không dựa đường dẫn máy nguồn.

**Gate G0:** Nếu thiếu source feature builder/runtime và golden scores, chưa bật lựa chọn mới. Có thể chuẩn bị schema/manifest/test skeleton khi được triển khai, nhưng không ghi trạng thái READY giả hoặc bù công thức bằng phỏng đoán. Nếu nguồn gốc không thể cung cấp, việc tự tái dựng chỉ được coi là implementation mới cần nghiệm thu riêng, không phải bản khớp bàn giao.

## 9. Thiết kế tích hợp vào hệ hiện tại

### 9.1 Layout đề xuất

Giữ gói trong docs làm bản tham khảo chỉ đọc. Khi được duyệt triển khai:

```text
models/ensemble_handoff_20261210/     # bản artifact phát hành đã ghim hash
configs/dev_handoff_models.json     # whitelist 6 lựa chọn + manifest
robonose_s3/handoff_models/         # adapter/runtime độc lập
  artifacts.py                     # role/path/hash, preflight
  runtime.py                       # inference có nguồn gốc đã kiểm
  features.py                      # đúng feature schema gốc
  bme.py                           # diagnostics/promotion có provenance
runtime/handoff_models/<run_id>/    # trace/test, không cạnh raw
```

Đây là layout đề xuất, chưa tạo thư mục/copy checkpoint. Không chỉnh hash để che artifact bị đổi. Không tự chép các wrapper sang scripts rồi cho rằng dependency đã được đóng gói.

### 9.2 Registry và dropdown

Giữ nguyên key/preset của7 option hiện tại. Thêm nhóm “Gói model mới — thử nghiệm” với các key dự kiến:

| Key | Nhãn | Đợt |
| --- | --- | --- |
| handoff_gallery_z_bme | Gallery Z + BME · 15/57/28 | 1 |
| handoff_fixed_z_bme | Fixed Z + BME · 8/66/26 | 1 |
| handoff_dms | DMS · chọn expert đã học | 2 |
| handoff_moe | MoE · gate đã học | 2 |
| handoff_rerank | Candidate Reranking · Linear6 | 2 |
| handoff_multi_rerank | Multi-Preprocessing · Linear17 | 3 |

Nếu duyệt và nghiệm thu đủ6 thì tổng13 lựa chọn. Không ép triển khai đủ6 cùng lúc; option thiếu runtime/dependency phải disabled với lý do. Không đưa checkpoint tổng, ranker10 hoặc anchored gate thành thêm option trong đợt đầu. Không đổi model mặc định.

V3/V4 unfiltered/CNN near là dependency nội bộ của family mới; không cần thêm dropdown riêng chỉ để phục vụ nó. Registry mới tham chiếu đúng dependency graph, không dùng model_key `v4` hiện hữu vốn là MA3.

### 9.3 Worker và bảo toàn thu data

- Dùng task `reference_comparison`, API nhận reference UUID/candidate UUID/model_key hiện hữu. Không gọi API Product hoặc owner COM.
- Một worker độc lập/job, CPU thread budget có giới hạn; không chạy9 child song song. Queue hữu hạn như hệ hiện tại.
- Nạp weights/scaler một lần/job; giữ bảng score đủ toàn gallery. Tái sử dụng tensor/embedding chỉ khi cache key gồm front/head/smoothing/hash đầy đủ.
- Query lỗi thì fail; ứng viên lỗi model cơ sở loại đồng bộ khỏi tất cả cột dùng fusion. Candidate near-invalid vẫn có thể thuộc fusion nền nhưng không thuộc tập kiểm BME, như mục6.
- Không âm thầm bỏ model, thay MA3, đổi weights hoặc chạy Mock khi dependency thiếu.
- Chốt hashes nguồn/preset/base/front/meta-feature schema/tie policy khi enqueue; kiểm trước/sau job, input raw/metadata không đổi.
- Timeout theo family phải đo bằng fixture/latency trên máy đích; không mặc định180s hiện tại đủ cho multi pool. Nếu tăng phải có giới hạn được giải thích, không làm inference chiếm đường acquisition.
- Result/trace runtime riêng; event log phiên thu chỉ nhận summary, không nhét tensor/ranking lớn vào raw writer.

### 9.4 Phần hệ hiện tại cần chạm khi triển khai

`comparison_models.py`: nhận family mới, status/capabilities/fingerprint; giữ validator1/3 cũ. `comparison_worker.py`: dispatch adapter theo family. `web/app.js`: renderer cho base/final score, gate/chosen expert/BME diagnostics. `web_server.py`: chỉ bổ sung summary theo schema mới nếu cần. `inference.py`: tiếp tục snapshot job, không đổi identity predictor. Tests và offline benchmark thêm protocol/golden provenance mới.

Không cần sửa firmware, phase/timer/PWM/van, schema raw hoặc Product User/Admin.

## 10. Output và UX phải làm rõ

Kết quả đề xuất chứa:

- `model_family`, version/checkpoint SHA, source hash, front definitions, base hashes.
- Smoothing mỗi member, đặc biệt `v4=unfiltered`; không chỉ ghi chung “V4”.
- Requested/effective gallery + hashes, model score/rank và normalization stats đúng job.
- DMS: expert được chọn, logits/competence scores; MoE: ba weights thực tế theo query.
- Ranker: feature_schema version và contribution theo cột, không chỉ vector không tên.
- BME: near eligibility/fallback của query/candidate, tập kiểm C, CNN winner, F36 winner, winner sau bỏ gas BME, lý do kích hoạt/bỏ qua.
- `base_score/base_rank` và `final_score/final_rank`; `promotion_applied`, promoted UUID và epsilon. UI ghi rõ “Điều chỉnh hạng theo kiểm tra BME” khi có promote.
- Tiếp tục `calibrated=false` cho quyết định danh tính/Unknown; thêm trường normalization đã fit riêng, tránh nhầm có scaler với đã hiệu chuẩn sinh trắc.

Có thể dùng bảng điểm gọn và details mở rộng để tránh nhồi UI. Không biểu diễn Z-score/reranker/final score như thanh cosine[-1,1] hoặc phần trăm xác suất. Tên mẫu chỉ để hiển thị, identity label trong results.json không được dùng khi suy luận query mới.

## 11. Kế hoạch kiểm chứng và lộ trình

| Stage | Công việc | Điều kiện hoàn tất |
| --- | --- | --- |
| 0 — hoàn thiện bàn giao | Nhận runtime/dependencies/golden fixture, ghim hashes | Module chạy được ở môi trường sạch, không đường dẫn máy nguồn |
| 1 — parity model nền | Đúng V3/V4 không lọc/F36/front/nearCNN | Tensor/vector/score cùng input khớp golden; MA3 cũ vẫn nguyên |
| 2 — hai bản BME offline | Gallery Z/Fixed Z rồi BME, trace base/final | Winner/eligibility/promotion/tie khớp runtime gốc |
| 3 — web đợt1 | Hai option BME, registry/worker/UI | Responsive, status/error, job snapshot/timeout,7 option cũ không regress |
| 4 — learned offline | Feature7/6/17, logits/weights/ranking | Khớp golden theo từng cột/head; source/scaler có version |
| 5 — web nghiên cứu | Bật DMS/MoE/Ranker nếu đạt parity; multi sau cùng | Không giả xác suất, latency có giới hạn và trạng thái thử nghiệm rõ |
| 6 — đánh giá phiên mới | Nhãn/split/gallery chốt trước, query mới độc lập | Báo cáo accuracy/coverage/latency thật; không tune test sau khi xem |

Stage0–5 có thể kiểm phần mềm bằng fixture và model thật, không cần mở COM. Stage6 không được thay bằng synthetic pass; việc thu phần cứng mới phải là tác vụ được yêu cầu riêng.

### Test cần có khi triển khai

1. Artifact thiếu/hash sai/đường dẫn máy nguồn: chỉ option liên quan unavailable, không phá legacy/model đơn/E1/E2/E3.
2. So sánh head riêng với checkpoint tổng, schema kích thước feature và dtype; fail khi hoán đổi thứ tự feature/scaler.
3. Golden parity toàn chuỗi, không chỉ winner: raw→front tensor→embedding/F36→score→normalization→head→BME→final ranking. Dung sai dựa môi trường gốc/kiểm chứng số học, không tự nới để ép pass.
4. Xác nhận V4 mới không lọc, V4 cũ vẫn MA3 filtered-only; model gốc/raw/bundle giữ byte.
5. Gallery Z điểm hằng/std0; Fixed đọc đầy đủ số, không refit; weights đúng preset. E1/E2/E3 vẫn chặn weight khác1/3.
6. BME đủ/thiếu24 điểm, route khác, query/candidate fallback, C nhỏ hơn2, tie ở từng phép kiểm, bất đồng, promoted UUID đã đứng đầu, promote tạo winner duy nhất và không đổi thứ tự các UUID còn lại.
7. Bỏ đúng6 đặc trưng gas BME, giữ RH. Không bỏ cả12 đặc trưng vì cùng thuộc cảm biến BME688.
8. Permutation gallery, UUID/self-match/raw duplicate, input đổi giữa job, QC invalid common gallery; không đem candidate bị loại BME nhầm sang QC hard reject.
9. Learned xử lý N=1/ties theo runtime gốc; nếu input reliability không xác định mà runtime không hỗ trợ thì báo không khả dụng, không điền0 tùy ý.
10. Browser desktop/mobile, nhãn nguồn Hardware/Simulation, base/final score, selected expert/gate weights, lỗi/trace/timeout/reap. Không thay kết quả job cũ khi đổi dropdown.
11. Regression dev/core + kiểm hash Product/firmware/model/data; không restart chương trình thu đang chạy trong khi triển khai.

## 12. Protocol đánh giá hiệu quả sau tích hợp

- Tái lập benchmark bàn giao trước để xác nhận adapter; giữ nhãn “khảo sát đã dùng lựa chọn cấu hình”, không gọi nó là final test.
- Dùng cùng query/gallery/QC cho model đơn, E1/E2/E3 và gói mới; phân biệt V4 unfiltered và V4 MA3 bằng cột riêng.
- Duy trì sample UUID là đơn vị xếp hạng. Dùng manifest person_id đã xác nhận để đánh giá cùng người; không tự parse tên người từ filename.
- Nếu một người có nhiều reference, chốt số reference/người và cách tính đúng; không đổi sang gộp person mean rồi gắn kết quả đó cho pipeline train theo UUID.
- Thu/đánh giá ngày/phiên mới, có nhãn nhiều người cân bằng hơn, gồm điều kiện WAIT/baseline đã chốt. Với learned heads, phân tích query khác miền và gate collapse; không tự train lại để sửa dưới cùng version.
- Báo Top-1 micro/macro, MRR, coverage/tie/failure, theo người/ngày/phiên; BME activation/corrected/harmed, tỷ lệ fallback và độ nhạy theo gallery.
- Test subset trước/sau bỏ hai query Tài để thấy mức phụ thuộc hai ca đã dùng thiết kế; không dùng việc bỏ ca để chọn lại metric đẹp.
- Đo latency/CPU/RAM, tách cold start, preprocessing và inference. So multi pool với chi phí thực, không suy từ tên9 expert.
- Không dùng4/4 hoặc12/18 làm xác suất đúng cho người mới. Chưa thêm reject threshold/open-set hoặc sửa môi trường thu để làm tăng điểm.

## 13. Các quyết định đề xuất để duyệt scope sau nghiên cứu

1. Giữ nguyên bảy option hiện tại và weights1/3 đã chốt.
2. Bổ sung family bàn giao riêng, đúng pipeline **không lọc**, đúng weights/artifact; không bẻ preprocessing gói mới theo runtime MA3 cũ.
3. Làm hai BME trước sau khi có source/golden parity. Bốn learned heads chỉ nghiên cứu, multi sau cùng; không thay mặc định dựa kết quả bàn giao hiện có.
4. Không train, refit, cài thêm thư viện hoặc sửa data trong scope inference ban đầu. Môi trường cần được xác nhận từ runtime được bổ sung; chưa có cơ sở lập requirements mới chỉ từ wrapper import.
5. Nếu thiếu mã nguồn không khắc phục được, báo rõ phạm vi chưa đạt parity; không khẳng định đã triển khai nguyên bản bằng cách đoán phần thiếu.

## 14. Nguồn đối chiếu local

- [Kế hoạch bàn giao cập nhật](<2 hướng xử lý/KE_HOACH_TICH_HOP_3_ENSEMBLE_WEB_DEV.md>).
- [Tài liệu bốn hướng learned fusion](<2 hướng xử lý/ensemble/learned_fusion/tam hợp + 4 hướng.md>).
- [Tài liệu Gallery/Fixed Z+BME](<2 hướng xử lý/ensemble/gallery_fixed_bme/KIEN_TRUC_GALLERY_Z_VA_FIXED_Z_BME.md>).
- [Kết quả learned fusion](<2 hướng xử lý/ensemble/learned_fusion/results.json>) và [kết quả BME](<2 hướng xử lý/ensemble/gallery_fixed_bme/results.json>).
- [Registry hiện tại](../robonose_s3/comparison_models.py), [worker hiện tại](../robonose_s3/comparison_worker.py), [validator/fusion hiện tại](../robonose_s3/ensemble.py).
- [Preset1/3 hiện tại](../configs/dev_ensemble_profiles.json), [báo cáo triển khai hiện tại](DEV_ENSEMBLE_IMPLEMENTATION_REPORT.md).

Các citation dạng `turn...search...` còn nằm trong tài liệu bàn giao là dấu vết của hội thoại nguồn, không phải link có thể truy cập từ repo. Phân tích này dựa trên nội dung local và artifact đã đọc, không sử dụng chúng như nguồn xác minh độc lập.

## Phụ lục A. SHA-256 checkpoint đã kiểm chỉ đọc

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| gallery_fixed_bme/checkpoint.pt | 23423 | `82a760dd10a0b93a4b09af017604e21f1cdb6d5920dd28e90bf67d2ffc0063ad` |
| gallery_fixed_bme/fixed_z_bme.pt | 22957 | `d4cd6f7cd937c766c23f636590dc897617e5952f6234d7ff21eb97f8426f2d26` |
| gallery_fixed_bme/gallery_z_bme.pt | 22893 | `3c3dc8db98eaddf43b9dfca51621ab2ab58de27f6e446ff89749c8f1a142230b` |
| learned_fusion/01_dynamic_model_selection.pt | 23277 | `4d42930c604538e2d21f28e7afbe961532f1047828f0f40d4ba7d7a1a6b662e1` |
| learned_fusion/02_mixture_of_experts.pt | 23277 | `77bcee4af0c82c7316e3fd4a428786360a0a94eee2816e3afb54f80252e305e6` |
| learned_fusion/03_candidate_reranking.pt | 22957 | `fb3e3882b9cb39f59cbdb82033e10f69083bd6322c4afa37fb102f3981d1f228` |
| learned_fusion/04_multi_preprocessing_reranking.pt | 23085 | `10b43e930a9fdf5025babf5b9b2bef19a8c8a511be985b393b608a49a0cd3672` |
| learned_fusion/checkpoint.pt | 24383 | `0d73a21d5ff680dc8f27e133e3c33cdf8bdab527d156a8f7d2a2ac9f8ca484f7` |
