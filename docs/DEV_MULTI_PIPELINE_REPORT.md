# Báo cáo triển khai đối sánh nhiều pipeline và BME tái dựng

Ngày 13/12/2026, Asia/Saigon. Đích: web thu dataset `robonose_s3`, không phải Product User/Admin. Phần mới chỉ thiết kế/kiểm desktop, không sửa các media-query layout mobile cũ hoặc chạy nghiệm thu mobile.

## Phạm vi đã hoàn thành

Người dùng yêu cầu bổ sung pipeline gói mới và chạy nhiều pipeline trên cùng một lượt, hiển thị **Top1/điểm, Top2/điểm, Top3/điểm**. Khi phát hiện source runtime gốc vẫn thiếu, người dùng đã chọn:

> Tái dựng theo tài liệu, gắn nhãn thử nghiệm/chưa xác nhận khớp bản gốc; bốn learned pipeline giữ khóa.

Đã hoàn thành theo phạm vi cập nhật này:

- Thêm Gallery Z+BME và Fixed Z+BME dưới dạng **tái dựng thử nghiệm được duyệt**, chạy weights thật và scaler bàn giao.
- Thêm DMS/MoE/Linear6/Linear17 vào registry/UI ở trạng thái **UNAVAILABLE**, kèm lý do. API từ chối chạy, không dựng feature phỏng đoán.
- Thêm chế độ desktop chọn nhiều pipeline, bảng Top3/điểm và xem chi tiết toàn bộ ranking/QC/config.
- Giữ bảy option cũ, identity predictor/cà phê, Product, quy trình pha, COM/firmware, raw và weights.

Tổng13 mục registry,9 khả dụng khi legacy thật đã cấu hình,4 learned bị khóa. Nếu dependency hoặc artifact lỗi, mục liên quan không khả dụng; không tự chuyển sang Mock.

## Hai BME tái dựng: những gì thực sự được chạy

| Pipeline | Chuẩn hóa | Weights V3/V4/F36 |
| --- | --- | --- |
| Gallery Z+BME reconstructed.v1 | Mean/std population theo common gallery | 0.15/0.57/0.28 |
| Fixed Z+BME reconstructed.v1 | μ/σ đầy đủ đọc từ fixed_z_bme.pt | 0.08/0.66/0.26 |

Các pipeline mới dùng dependency `v4_unfiltered` độc lập với V4 MA3 đang dùng trên web. Không thay nhánh MA3 hoặc weights ngoài1/3 của E1/E2/E3. Dùng lại V3/F36 đúng bundle, xác thực hash base artifacts, alignment các front và feature scaler36 của checkpoint so với bundle trước khi trả kết quả.

Rule BME tái dựng:

1. Chỉ xét near-reference hợp lệ của query và ít nhất2 candidate.
2. CNN đi thẳng trên model_input near và khoảng cách Features36 toàn6 kênh phải đồng thuận một UUID Top1 duy nhất.
3. Khoảng cách bỏ riêng6 đặc trưng gas BME phải đổi sang một UUID Top1 duy nhất khác. RH vẫn giữ.
4. Nếu UUID đồng thuận chưa là Top1 duy nhất của fusion nền, nâng điểm nó lên `max(base)+1e-5*max(1,abs(max(base)))`. Các score/thứ tự còn lại giữ nguyên.
5. Fallback, thiếu candidate near, tie hoặc bất đồng thì giữ fusion nền; lỗi runtime vẫn làm job lỗi, không được giấu thành không kích hoạt BME.

Quy tắc số học tái dựng được version `documented_z_bme_midrank_atol1e-7_rtol1e-6.v1`: cột gallery có std gần0 đóng góp0; tie dựa anchored groups/midrank như web hiện tại. Đây là **chính sách implementation mới**, chưa chứng minh là tolerance/rank policy của runtime nguồn.

Mọi output ghi `runtime_provenance=USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY`, `original_runtime_parity=false`, experimental=true. Giữ base_score/base_rank/final_score/rank, normalization parameters, member scores/QC và BME diagnostics. Không dùng kết quả fixture để tuyên bố đạt12/18 như tài liệu gốc.

## Chạy nhiều pipeline: bảo đảm cùng điều kiện

API `POST /api/inference/compare` nhận `model_keys` thay cho `model_key` khi chạy batch. Không nhận cả hai, không chấp nhận key trùng/không sẵn sàng. Snapshot toàn bộ selections/dependencies/fingerprints khi enqueue, giữ task reference_comparison và queue hiện hữu.

Một subprocess/job, torch threads=1, timeout180s và100 candidate theo cấu hình hiện tại. Worker:

- Resolve UUID trong permitted roots; chống self/duplicate UUID/raw hash; snapshot raw/metadata trước/sau toàn batch.
- Tính các dependency cần thiết một lần, lấy giao ứng viên valid. Mẫu lỗi bất kỳ dependency bị loại khỏi gallery chung với lý do cụ thể.
- Tính lại rank/normalization/fusion **sau khi có common gallery**; không chỉ lọc bảng kết quả ensemble đã normalize trên một tập khác.
- Dùng cache model/vector/prepared data theo fingerprint+pipeline variant+trial trong job; V4 MA3 và V4 unfiltered không chia nhầm cache. Gọi lại scoring/fusion không chạy lại encoder.
- Chỉ trả Top3 thực có và đầy đủ ranking bên trong từng hàng. Tie có rank chung; không dùng thứ tự UUID làm winner giả. E1 no consensus giữ trạng thái/phiếu đúng.
- Bảng ghi metric: Cosine↑, Euclid↓, phiếu/3, RRF↑ hoặc Fusion↑; không ghép thành một thang xác suất.

Với fixture4 trial (1 query+3 candidate), chạy9 pipeline ghi nhận: legacy/V3/V4-MA3/F36/V4-unfiltered mỗi model class nạp1 lần, mỗi dependency encode4 trial, near-CNN encode4 trial,72 vector-cache hits. Worker compute khoảng3.313s ở lần browser cuối trên fixture này; không coi đó là latency bảo đảm cho dữ liệu/máy khác. Thời gian dependency được dùng chung, không gán thời gian cache/fusion thành latency độc lập của từng model.

Output schema `robonose.comparison.multi.v1`; trace atomic/runtime/giới hạn dung lượng giữ cơ chế hiện có. Event sink chỉ ghi summary vào đường log thu. Worker không mở Serial, không có COM owner hoặc ghi NPZ cạnh raw.

## Các file chính

| File | Vai trò |
| --- | --- |
| robonose_s3/handoff_catalog.py | Metadata6 lựa chọn, trạng thái blocked và kiểm manifest |
| robonose_s3/handoff_bme.py | Normalization/rule BME/runtime tái dựng, provenance |
| configs/dev_handoff_manifest.json | Hash18 file bàn giao; không đổi byte source/weights gốc |
| configs/dev_comparison_models.json | Bật BME tái dựng theo lựa chọn người dùng |
| robonose_s3/comparison_models.py | Registry13 mục, dependency variant, snapshot batch/fingerprint/dispatch |
| robonose_s3/comparison_worker.py | Common gallery, model/vector cache, V4 unfiltered và batch |
| robonose_s3/inference.py, web_server.py | Nhận model_keys, queue, summary log |
| robonose_s3/web/index.html, app.js, styles.css | Desktop chọn nhiều pipeline, Top3/điểm, chi tiết, status blocked |
| tests/test_multi_pipeline.py | Số học BME, gas/RH, fallback, common gallery, cache/parity từng model, validation/timeout/hash |
| scripts/multi_pipeline_browser.py/.cjs | Server/fixture test riêng và nghiệm thu desktop |

## Kiểm chứng đã thực hiện

| Kiểm tra | Kết quả |
| --- | --- |
| Regression dev/core tại mốc tích hợp | 233 passed,1 skipped,157.35s; regression.xml |
| Nhóm test cuối model/ensemble/batch | 47 passed,1 failed; đã tìm và sửa lỗi nhánh manifest malformed |
| Kiểm lại nhánh lỗi và cô lập dependency | 4 passed,30 deselected,28.14s; manifest-repair.xml |
| Testcase cuối không trùng, ưu tiên kết quả chạy sau | **236 passed,0 failed,1 skipped**; test-summary.json |
| Browser cuối |9 pipeline/3 candidate, đủ Top3; 2 BME chạy riêng;4 learned bị chặn API/UI; predictor identity giữ nguyên |
| Desktop |1920×1200 và1440×1000; không pageerror/page overflow; xem ảnh thực tế |
| Dependency | pip check: No broken requirements found; không cài thêm package |
| Bảo toàn dữ liệu/model/firmware/Product/gói bàn giao |**1402 file,0 hash đổi**, protected-check.json |

Một test skipped là firmware contract native vì thiếu compiler C++; không coi firmware/hardware đã nghiệm thu. Lỗi test cuối là `files: []` trong manifest sai schema vẫn bị đọc như dict khi tạo metadata catalog; đã normalize metadata khi thất bại và kiểm lại để các pipeline cũ tiếp tục hoạt động. Không bỏ qua test lỗi hoặc sửa assertion để che lỗi.

Browser dùng Edge headless qua process ngoài sandbox vì Windows chặn spawn trong sandbox (EPERM). Chỉ server localhost port tạm/dataset tổng hợp, không mở COM. Các server/process thử đã đóng sau test.

Bằng chứng tại `runtime/multi_pipeline_20261213/`. Browser nghiệm thu cuối: `browser/5e7e6232fe/results.json`. Các lệnh đã chạy:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m pytest tests --ignore=tests/product -q --junitxml=runtime/multi_pipeline_20261213/regression.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_multi_pipeline.py tests/test_ensemble.py tests/test_ensemble_worker.py tests/test_comparison_models.py tests/test_comparison_cli.py -q --junitxml=runtime/multi_pipeline_20261213/final-targeted.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_multi_pipeline.py tests/test_ensemble_worker.py tests/test_comparison_models.py -q -k 'bad_handoff or registry_reconstruction or missing_profile or one_corrupt' --junitxml=runtime/multi_pipeline_20261213/manifest-repair.xml
.\.venv\Scripts\python.exe -B scripts/multi_pipeline_browser.py
```

## Ảnh và hướng dẫn sử dụng

- [Bảng Top3 desktop1920](assets/dev_multi_pipeline_20261213/multi-top3-1920.png).
- [Bảng Top3 desktop1440](assets/dev_multi_pipeline_20261213/multi-top3-1440.png).
- [Gallery Z+BME tái dựng](assets/dev_multi_pipeline_20261213/handoff_gallery_z_bme-desktop.png).
- [Fixed Z+BME tái dựng](assets/dev_multi_pipeline_20261213/handoff_fixed_z_bme-desktop.png).
- [Hướng dẫn chạy và đọc kết quả](DEV_MULTI_PIPELINE_RUN.md).

Đã bật cấu hình; chưa tự restart phiên hardware. Người dùng kết thúc phiên cũ an toàn, thoát process cũ rồi chạy launcher, Ctrl+F5. Cấu hình cổng hiện COM11, giữ nguyên. Không cần nạp ESP32.

## Giới hạn còn lại

Hai BME chỉ được nghiệm thu implementation tái dựng/số học/tích hợp trên tín hiệu tổng hợp, không khẳng định parity source gốc, accuracy mùi thật, threshold/Unknown hoặc kết quả benchmark bàn giao. Chưa mở COM, đo vật lý, train/refit hay chọn weights mới.

Bốn learned head được giữ khóa đúng lựa chọn người dùng vì chưa có feature builder/runtime gốc. Không giả vờ đã triển khai inference bốn head này chỉ vì registry có tên. Muốn mở chúng cần bổ sung source/golden parity hoặc một scope tái nghiên cứu riêng, không suy feature từ kích thước checkpoint.
