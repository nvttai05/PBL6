# Chạy ba phương án ensemble trên web thu data

Ngày 09/12/2026. Web dev `robonose_s3`, không phải Product User/Admin. Không cần nạp lại ESP32. Không đổi port/timer/PWM/van hoặc model đã có.

## Cài đặt hiện tại

Đã bật ba preset trong `configs/dev_comparison_models.json`, dùng `configs/dev_ensemble_profiles.json`. Môi trường `.venv` đã có NumPy 2.4.6/PyTorch 2.15.0 CPU, không cần thêm thư viện. Đã thực hiện cài offline theo requirements hiện hữu và pip check.

Chưa tự đóng/restart phiên thu đang chạy. Khi bạn đã kết thúc phiên thu an toàn và thoát chương trình cũ, chạy tại thư mục dự án:

```powershell
.\.venv\Scripts\python.exe scripts\run_robonose.py
```

Mở http://127.0.0.1:8000, nhấn Ctrl+F5. `configs/run.json` hiện ghi COM11; xác nhận đúng cổng thực trước khi tự khởi chạy hardware. Lệnh launcher này có thể mở thiết bị/bật bơm theo quy trình thu đã chốt. Không chạy thêm một process khác sở hữu cùng COM.

## Thao tác

1. Vào **Danh sách mẫu**, tìm và tick các mẫu ứng viên COMPLETE/đã lưu; bấm **Lưu lựa chọn**.
2. Vào **Đối sánh**, chọn mẫu query X ở ô **Mẫu tham chiếu**. Không dùng chính raw/UUID của X làm ứng viên.
3. Trong **Model đối sánh**, nhóm **Ensemble** có ba lựa chọn mới bên cạnh bốn model đơn.
4. Chọn một phương án, bấm **Chạy đối sánh**. Đổi option không tự chạy lại và không đổi kết quả cũ.
5. Xem mẫu đứng đầu/đồng hạng, điểm thành phần và số mẫu thực sự hợp lệ. Mở **Điểm thành phần, QC và nguồn kết quả** để xem baseline, warnings và trace.

| Option | Cách tính/đọc |
| --- | --- |
| E1 · Bỏ phiếu đa số | V3/V4/Features36 mỗi model một phiếu; cần ≥2/3. Model đồng hạng Top-1 không bỏ phiếu. Có thể trả “Chưa đồng thuận”. |
| E2 · Hợp nhất thứ hạng RRF | Tổng `(1/3)/(60+rank)` của ba model. Điểm cao hơn tốt hơn, không phải cosine. |
| E3 · Hợp nhất điểm (thử nghiệm) | Đổi Euclid thành −distance, Min-Max mỗi model trên cùng gallery, tổng ba điểm ×1/3. Điểm tương đối; thêm/bớt mẫu có thể đổi kết quả. |

Trọng số ngoài cố định **V3=1/3, V4=1/3, Features36=1/3**. V4 bên trong vẫn 60/20/20 và MA3 chỉ nhánh filtered. Features36 vẫn giữ nền sát exposure/fallback, kể cả nền đã có mùi.

Đây là đối sánh **mẫu**, không tự gom các mẫu có tên gần nhau thành một người. “2/3 phiếu” hoặc điểm E3 0.9 không có nghĩa xác suất cùng người 66.7%/90%. Chưa có ngưỡng xác minh/Unknown.

Nếu một ứng viên lỗi ở bất cứ model nào, mẫu đó bị loại khỏi cả ba bảng điểm. Query lỗi hoặc model lỗi thì job lỗi, không tự chuyển sang hai model/Mock. Chỉ một ứng viên thì có cảnh báo không đủ cạnh tranh; tất cả điểm bằng nhau có thể trả đồng hạng.

## Trace, timeout và rollback

- Giới hạn 100 ứng viên/job, một child process/job, torch threads=1, timeout ensemble 180 giây; model đơn vẫn 60 giây.
- Kết quả ba model được tính một lần trong worker; fusion không gọi vòng API dev hoặc chiếm COM.
- Trace JSON ở `runtime/ensemble_results/ensemble-<id>.json`, tối đa 100 file/20MiB, từng file tối đa 4MiB. Chỉ trace `ensemble-*.json` trong root runtime cấu hình được dọn theo giới hạn, không xóa raw.
- Có `trace_saved=false` nếu ghi thất bại; điểm đã tính vẫn hiển thị, nhưng không coi là đã lưu trace thành công.
- Artifact/preset đổi trong lúc chạy → job từ chối hoặc cần restart. Không sửa manifest hash chỉ để bỏ qua lỗi.
- Rollback nhanh bằng chọn lại một trong bốn model đơn. Muốn vô hiệu hóa ensemble: bỏ trường `ensemble_profiles` trong comparison config rồi restart an toàn; các ensemble sẽ không khả dụng, model đơn còn nguyên.

## Benchmark offline khi có nhãn được xác nhận

Công cụ `scripts/benchmark_dev_ensemble.py` chỉ đọc dữ liệu, không mở Serial. Mẫu manifest (thay placeholder bằng UUID thật):

```json
{
  "schema": "robonose.ensemble.benchmark.v1",
  "roots": ["../../data/hardware"],
  "split_description": "Mô tả ngày/phiên query, gallery và dữ liệu từng được dùng lựa chọn cấu hình",
  "labels": {"UUID-query": "person-A", "UUID-A": "person-A", "UUID-B": "person-B"},
  "queries": [{"reference_id": "UUID-query", "candidate_ids": ["UUID-A", "UUID-B"]}]
}
```

Đường dẫn roots tương đối với vị trí manifest; ví dụ trên dành cho manifest ở `runtime/ensemble_manifest/manifest.json`. Không suy nhãn từ tên mẫu. Không ghi nhãn vào raw/metadata cũ.

```powershell
.\.venv\Scripts\python.exe -B scripts\benchmark_dev_ensemble.py --manifest runtime\ensemble_manifest\manifest.json
```

Output mới dưới `runtime/ensemble_benchmark/<id>/`: bảng score chung, ba model đơn và E1/E2/E3, micro/macro Top-1, coverage, MRR midrank, double fault, unique correct và oracle Top-1. Query lỗi/abstain giữ trong mẫu số. Cả ba công thức dùng cùng bảng điểm, không chạy lại CNN cho mỗi công thức.

Tool hiện gắn nhãn **EXPLORATORY**; không tự chia train/test, chọn weights, fit scaler hoặc công bố accuracy độc lập. Final evaluation cần các phiên mới và nhãn do người vận hành xác nhận. Fixed Z-score chưa có calibration được phát hành nên không phải option đang chạy; E3 không âm thầm đổi normalization.
