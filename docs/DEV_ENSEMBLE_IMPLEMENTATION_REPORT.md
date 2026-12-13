# Báo cáo triển khai E1/E2/E3 trên web thu data

Ngày 09/12/2026, Asia/Saigon. Phạm vi `robonose_s3`/web thu data cũ. Người dùng duyệt kế hoạch và chốt trọng số V3/V4/Features36 mỗi model **1/3**. Đã triển khai/cài kiểm phần mềm; không mở COM, restart phiên hardware, nạp firmware, bật tải hoặc chạy đánh giá accuracy mùi thật. Không commit/push.

## Kết quả triển khai

Giữ bốn lựa chọn model đơn, thêm đúng ba option trong nhóm Ensemble:

| Key | Thuật toán hiệu lực | Preset |
| --- | --- | --- |
| ensemble_vote | Mỗi model một phiếu; cần ≥2/3, Top-1 đồng hạng abstain | sample_vote_equal.v1 |
| ensemble_rank | RRF, k=60, trọng số đều | sample_rrf60_equal.v1 |
| ensemble_score | Score=cosine/cosine/−Euclid; Min-Max theo gallery, trọng số đều | sample_gallery_minmax_equal.v1 |

E3 có nhãn thử nghiệm và cảnh báo thêm/bớt ứng viên có thể đổi kết quả. Không hiển thị fusion như xác suất/cosine. E1 có NO_CONSENSUS; E2/E3 có TIED, không chọn UUID để tạo winner giả. Engine có Borda/fixed-Z phục vụ mở rộng offline, nhưng registry web chỉ nhận ba phương pháp/preset đã duyệt; không có calibration được phát hành hoặc tự đổi chuẩn hóa.

Weights được validate bằng 1/3 với dung sai 1e-12, không tự tuning. Trọng số nội bộ V4 0.6/0.2/0.2 và MA3 nhánh filtered giữ nguyên. Preprocessing Features36/baseline WAIT/fallback giữ nguyên.

## Kiến trúc và bảo toàn chức năng

- `robonose_s3/ensemble.py`: hàm thuần, dùng Python float/finite checks; phiếu, RRF/Borda, normalization, đóng góp từng model; anchored tie groups và midrank, không round trước tính.
- `configs/dev_ensemble_profiles.json`: version/tie policy/weights/method; `configs/dev_comparison_models.json` bật presets và timeout/trace riêng.
- Registry mở rộng lên bảy key. Selection và dependencies được snapshot khi enqueue, fingerprints gồm ba pipeline, smoothing V4, source fusion và file preset. Thay artifact/preset giữa job bị từ chối; lỗi preset không tắt model đơn.
- Worker ensemble là một process/job, chạy tuần tự ba pipeline và tái sử dụng bảng điểm để fusion. Không HTTP vòng, không queue con, không owner Serial. Các model được nạp một lần/thành phần/job; chưa chia sẻ instance CNN giữa V3/V4 để tránh refactor weights không cần thiết.
- Ensemble lấy giao của các ứng viên có score hợp lệ ở cả ba model. Một ứng viên QC lỗi bị loại đồng bộ; query lỗi hoặc lỗi nội bộ/model làm job lỗi. Không fallback hai model/Mock. Chặn self/duplicate UUID/raw hash và kiểm hash input xuyên toàn lượt ensemble.
- Output lưu raw score/distance, rank, normalized score/contribution, phiếu, warning/baseline từng model × mẫu, effective/requested gallery, nguồn input và provenance V4. Ensemble theo mẫu UUID, không suy danh tính từ tên.
- Worker timeout ensemble 180s, tối đa 100 ứng viên; model đơn vẫn 60s. Timeout/close thu hồi child; torch CPU threads=1.
- Trace atomic JSON/fsync/replace nằm ngoài raw, ở runtime riêng, tối đa 100 file/20MiB và mỗi file tối đa 4MiB. Chỉ dọn file tên `ensemble-*.json` bên trong root runtime đã kiểm. Lỗi ghi trace báo `trace_saved=false`.
- Trace được ghi trên thread inference hiện hữu, **không thêm queue ghi thứ hai**: thread này đã tách acquisition và có queue job hữu hạn. Event sink chỉ gửi summary/trace path vào log thu, tránh nhét bảng điểm lớn vào writer raw. Đây là cách cụ thể hóa giới hạn ghi trace trong kế hoạch.
- Web phân nhóm dropdown, renderer metric riêng, bảng điểm thành phần mở rộng; kết quả cũ vẫn thuộc preset job cũ. Không thay identity/cà phê hoặc Product User/Admin.

## Môi trường và kiểm thử thực hiện

Dependency đã cài đủ: NumPy2.4.6, Torch2.15.0 CPU trong `.venv`. Cài offline theo `requirements-dev-models.txt` báo satisfied; `pip check`: No broken requirements found. Không thêm package hoặc đổi `.venv-product`.

| Kiểm tra | Kết quả thật |
| --- | --- |
| Bộ dev/core đầy đủ tại mốc tích hợp đầu | 221 passed, 1 skipped, 119.32s; regression.xml |
| Kiểm tra cuối cho ensemble + model đơn + launcher | 38 passed, 79.40s; final-targeted.xml |
| Testcase không trùng giữa hai lần trên | **226 passed, 1 skipped, 0 failed**; test-summary.json |
| Browser nghiệm thu cuối Edge headless | 7 job weights thật trên tín hiệu tổng hợp, 2 ứng viên/job; runtime/ensemble_20261209/browser/47081786c2/results.json |
| UI/Responsive | Desktop1440×1000/mobile390×844; kiểm kích thước component, không overflow/pageerror; xem ảnh thực tế |
| CLI benchmark smoke | 1 query tín hiệu tổng hợp, 0 lỗi; benchmark-cli-smoke/benchmark.json; không coi accuracy fixture là kết quả mùi thật |
| Bảo toàn source/model/firmware/Product/data đã snapshot | **1383 file, 0 hash đổi**; protected-check.json |

Một test skipped vì không có native C++ compiler cho firmware contract; không báo firmware/hardware passed. Browser cần chạy ngoài sandbox vì Windows chặn spawn Edge (EPERM); chỉ dùng server localhost/port tạm và dữ liệu thử, đã đóng sau test.

Các trường hợp được kiểm: công thức tính tay, hoán vị gallery, tie/abstain, std/range hằng/gần0, Min-Max phụ thuộc gallery trong khi fixed scaler giữ điểm cặp cũ, finite score, đúng chiều Euclid, snapshot weights/preset, lỗi profile cô lập, common gallery khi chỉ một member lỗi, internal failure không ngụy trang QC, invalid query/finalized, timeout/reap, retention không xóa file ngoài prefix, trace failure trung thực và denominator benchmark có tính failure.

Điểm thành phần V3/V4-MA3/Features36 trong mỗi ensemble được so trực tiếp với chạy model đơn cùng query/gallery, khớp output. Tests model đơn cũ tiếp tục kiểm parity CLI V3/Features36, kernel V4 approved và predictor identity không đổi.

Ảnh kiểm đầu phát hiện component bị grid cũ ép hẹp; đã sửa grid-column riêng và thêm assertion kích thước. Browser cuối qua sau sửa; dropdown refresh trạng thái khi job hoàn tất.

Các lệnh đã thực hiện:

```powershell
.\.venv\Scripts\python.exe -m pip install --no-index -r requirements-dev-models.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m pytest tests --ignore=tests/product -q --junitxml=runtime/ensemble_20261209/regression.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_ensemble.py tests/test_ensemble_worker.py tests/test_comparison_models.py tests/test_comparison_cli.py -q --junitxml=runtime/ensemble_20261209/final-targeted.xml
.\.venv\Scripts\python.exe -B scripts/dev_models_browser.py
.\.venv\Scripts\python.exe -B scripts/benchmark_dev_ensemble.py --manifest runtime/ensemble_20261209/benchmark-fixture-manifest.json --output runtime/ensemble_20261209/benchmark-cli-smoke
```

Mốc hồi quy và kiểm cuối có testcase giao nhau; số 226 không phải cộng cơ học 221+38. Script benchmark giữ manifest/score để tái lập và được test bằng nhãn fixture công bố rõ là tổng hợp.

## Ảnh bàn giao

| Phương án | Desktop | Mobile |
| --- | --- | --- |
| E1 | [Bỏ phiếu](assets/dev_ensemble_20261209/ensemble_vote-desktop.png) | [Bỏ phiếu mobile](assets/dev_ensemble_20261209/ensemble_vote-mobile.png) |
| E2 | [RRF](assets/dev_ensemble_20261209/ensemble_rank-desktop.png) | [RRF mobile](assets/dev_ensemble_20261209/ensemble_rank-mobile.png) |
| E3 | [Score fusion](assets/dev_ensemble_20261209/ensemble_score-desktop.png) | [Score fusion mobile](assets/dev_ensemble_20261209/ensemble_score-mobile.png) |

## Chạy và giới hạn nghiệm thu

Xem [DEV_ENSEMBLE_RUN.md](DEV_ENSEMBLE_RUN.md). Cấu hình launcher hiện đã bật registry; sau khi người dùng kết thúc phiên hardware an toàn, thoát process cũ và chạy lại launcher, Ctrl+F5 để thấy bảy option. Không cần nạp ESP32 hoặc thay model weights.

Đã hoàn thành engine/worker/registry/UI/cài kiểm môi trường/công cụ khảo sát offline và kiểm thử phần mềm. **Chưa chạy benchmark accuracy mùi thật, fit/freeze fixed-Z hoặc final evaluation trên phiên mới có nhãn độc lập**. Những việc đó cần manifest nhãn/split được xác nhận; không suy nhãn từ tên và không tự lấy dataset hiện tại làm test độc lập. Không thêm threshold hoặc tuyên bố ensemble cải thiện accuracy.

Rollback bằng dropdown về model đơn, hoặc bỏ trường ensemble_profiles rồi restart an toàn để vô hiệu hóa ensemble. File data/model/firmware/Product nguyên trạng; các dữ liệu thử và kết quả chỉ ở runtime riêng.
