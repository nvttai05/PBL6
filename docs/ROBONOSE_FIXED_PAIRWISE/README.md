# RoboNose Fixed Z · Đối sánh từng cặp

`model/fixed_z_pairwise.pt` chứa trọng số gộp 8/66/26, chuẩn hóa điểm và các tham số tiền xử lý đã khóa. Bộ mã hóa ResCNN64 và checkpoint V3/V4 nằm trong `_engine`. Giữ nguyên cấu trúc thư mục khi chuyển sang máy khác.

Một mẫu tham chiếu và năm ứng viên tạo ra năm dòng theo thứ tự đầu vào. Mỗi lần gọi model chỉ dùng đúng hai lượt của cặp đó. Kết quả gồm `score` Fixed Z và ba điểm thành phần V3, V4, Features36. Điểm cao hơn biểu thị độ khớp cao hơn trên thang Fixed Z. Điểm có thể âm hoặc lớn hơn 1.

## Cài đặt và chạy

Dùng Python 3.11. Gói đã kiểm tra với PyTorch CPU 2.15.0, NumPy 2.4.6 và Matplotlib 3.11.2.

```powershell
python -m pip install -r requirements.txt
python .\compare_pairs.py --reference "C:\Trials\Tai_xacminh" --candidates "C:\Trials\Mau_1" "C:\Trials\Mau_2" "C:\Trials\Mau_3" "C:\Trials\Mau_4" "C:\Trials\Mau_5" --csv .\ket_qua.csv
```

Mỗi đầu vào là thư mục lượt đo hoàn chỉnh có `metadata.json` và `raw.csv`, hoặc đường dẫn thẳng đến `raw.csv`. Công cụ đọc bản export RoboNose dataset-v1 với 60 điểm baseline và 120 điểm exposure. Mẫu phải thỏa cấu hình và kiểm tra chất lượng của checkpoint. JSON được in ra terminal. `--csv` là tùy chọn và ghi thêm một bảng mở được bằng Excel. Mẫu bị bỏ qua có lý do trong `skipped_candidates` của JSON.

`SHA256SUMS.json` ghi mã kiểm tra của model và mã nguồn được đóng gói. Thư mục gói chỉ chứa code và artifact model.
