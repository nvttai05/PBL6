# RoboNose Coffee — Top 3 bản bàn giao

Giải nén, mở terminal trong thư mục có `run.py` và dùng **Python 3.11 trở lên**. Suy luận dùng thư viện chuẩn, không cần cài thư viện hoặc huấn luyện lại. V6A là mặc định.

```powershell
python -B run.py --verify
python -B run.py --smoke
python -B run.py "D:\du-lieu\raw.csv"
python -B run.py --model all "D:\du-lieu\raw.csv"
```

`--smoke` dùng dữ liệu giả để kiểm tra bộ chạy. `--model v6a`, `--model v5` và `--model v4` chọn một bản. Thêm `--binary` để nhận có/không cà phê với đầu vào hợp lệ. Có thể dùng `py -3.11` thay cho `python` nếu máy dùng Python Launcher.

## 1. Xếp hạng

Xếp ba bản độc lập V6A, V5 và V4. V6A đại diện nhánh V6 vì các biến thể V6B/V6E đạt cùng số đếm nhưng dùng thêm đặc trưng hoặc bước căn chỉnh. Ưu tiên **recall cà phê**, so TP khi giữ riêng ngày, rồi giữ riêng phiên. Nếu bằng nhau, ưu tiên ít báo dương hơn trong hai cách chia, xét riêng không khí đối chứng và nhóm mang tên người. Bảng dùng chế độ nhị phân ngưỡng logit 0 và **cùng 90 lượt archive**. Mỗi fold fit lại model trên phần train, không chấm lại các lượt đã fit trong fold đó.

| Hạng | Model | Recall giữ ngày | Recall giữ phiên | Báo dương nhóm tên người, ngày / phiên | Balanced accuracy, ngày / phiên |
| ---: | --- | ---: | ---: | ---: | ---: |
| **1** | **V6A** | **11/13 (84,6%)** | **11/13 (84,6%)** | **1/68 · 2/68** | **91,7% · 91,0%** |
| 2 | V5 | 11/13 (84,6%) | 11/13 (84,6%) | 3/68 · 4/68 | 90,4% · 89,7% |
| 3 | V4 | 10/13 (76,9%) | 10/13 (76,9%) | 1/68 · 3/68 | 87,8% · 86,5% |

Cả ba có **0/9** báo dương trên mẫu không khí. Nhóm mang tên người là âm quy ước, chưa xác nhận hết điều kiện thu. V6A và V5 cùng bắt 7/8 cà phê riêng và 4/5 người có cà phê. V4 bắt lần lượt 7/8 và 3/5. Ở tập lịch sử 07/11 gồm 9 mẫu dương và 7 lượt không có nhãn nhị phân, cả ba chỉ bắt **1/9**. Ở chế độ có rà lại, cả ba chuyển thêm 6/9 sang chưa chắc và chấm âm 2/9. Trên archive ở chế độ có rà lại với cùng quy tắc SNR* cố định, số lượt chưa chắc giữ ngày/phiên là **12/11 với V6A, 10/9 với V5 và 13/13 với V4**. Lượt chưa chắc vẫn nằm trong mẫu số recall.

Kết quả trên archive dùng để xếp ứng viên. Mốc 70–80% trên ngày thu mới còn chờ xác nhận. [Bảng đầy đủ và kết quả stress test](results/ranking.json) · [CSV chỉ số](results/metrics.csv)

## 2. Kiến trúc và file trọng số

| Model | Dữ liệu đưa vào Logistic L2 | Vai trò trong gói |
| --- | --- | --- |
| **V6A, 7 đặc trưng** | 5 peak trung vị V5. Tìm cửa sổ A3 tăng và BME giảm đồng thuận nhất sau chuẩn hóa. Thêm hai độ chênh `max(0, 0.5*A0-A3)` và `max(0, 1.5*A0+BME)` tại cửa sổ đó. Scale của bước chọn cửa sổ được fit trên train. Công thức BME dùng dấu giảm ở bước chọn cửa sổ và giá trị log có dấu khi tính độ chênh. | Bản ưu tiên recall với ít báo dương hơn V5. [Trọng số V6A](coffee/experiments/v6/fixed_model_v6.json) |
| **V5, 5 đặc trưng** | Tính trung vị đáp ứng ở 6 cửa sổ exposure của A0, A1, A2, A3 và BME. Giữ đáp ứng trung vị mạnh nhất theo hướng tăng cho các kênh analog và hướng giảm cho BME. | Đối chứng dùng peak theo cửa sổ. [Trọng số V5](coffee/fixed_model_v5.json) |
| **V4, 16 đặc trưng** | 10 đặc trưng đáp ứng toàn pha của A2/A3, 3 log-tỷ số BME theo cửa sổ, độ lớn đáp ứng A2 và 2 độ chênh A0 với A3/BME tính từ trung vị toàn exposure. | Đối chứng toàn pha, ít báo dương theo ngày và bỏ sót thêm một lượt dương. [Trọng số V4](coffee/fixed_model_v4.json) |

Pipeline chung đi từ **một `raw.csv` → QC → chuẩn hóa theo trung vị baseline → đặc trưng → scaler cố định → Logistic → quyết định**. Analog dùng thay đổi tương đối theo phần trăm. BME688 dùng `100 × ln(G/G_nền)`. V5/V6A dùng các cửa sổ `[0,15)`, `[15,35)`, `[35,55)`, `[55,75)`, `[75,95)`, `[95,115)` giây. Tất cả dùng logit > 0 để xác nhận dương. Khi logit ≤ 0, chế độ mặc định trả `UNCERTAIN` nếu cả A0 tăng và BME giảm đạt SNR* ≥ 6. RH và nhiệt độ có thể nằm trong raw, không tham gia tính logit ba model. [Sơ đồ V6A và chi tiết QC](research/01_ARCHITECTURE.txt) · [Tiền xử lý](research/02_PREPROCESSING.txt)

**Đầu vào** cần đúng một `trial_id`, schema `robonose.dataset.v1`, mode `HARDWARE`, pha `BASELINE` và `EXPOSURE`, profile `s3_bringup_300_100_t2h2p4.v1`, PWM 80% và cột trạng thái cảm biến theo raw gốc. CSV chỉ có các cột điện áp đã rút gọn có thể thiếu dữ liệu để chấm.

| `decision` | Kết quả | Mã thoát khi chấm một mẫu |
| --- | --- | ---: |
| `COFFEE` | `has_coffee: true` | 0 |
| `NO_COFFEE` | `has_coffee: false` | 0 |
| `UNCERTAIN` | `has_coffee: null`. Nên kiểm tra lại mẫu | 3 |
| `UNAVAILABLE` | `has_coffee: null`. Xem lý do lỗi đầu vào | 2 |

Khi chạy cả ba, lỗi đầu vào có ưu tiên mã thoát 2, tiếp theo chưa chắc là 3, cả ba xác nhận nhị phân là 0. `logit` là điểm quyết định, chưa phải xác suất.

## 3. Chấm tập thu mới

Tạo file `labels.csv` từ điều kiện thu đã xác nhận. Đường dẫn tương đối tính từ vị trí file nhãn.

```csv
raw_path,has_coffee
s_data/co_ca_phe/raw.csv,true
s_data/khong_ca_phe/raw.csv,false
```

```powershell
python -B run.py --evaluate "D:\du-lieu\labels.csv"
```

Mặc định lệnh chấm cả 3 model. Kết quả có recall, tỷ lệ báo dương sai, độ phủ, hash artifact và quyết định từng lượt. Recall tính trên tất cả lượt dương, kể cả chưa chắc và lỗi đầu vào có UUID hợp lệ. Công cụ yêu cầu cả hai lớp và từ chối UUID hoặc hash raw trùng với bộ phát triển hay với lượt khác trong file nhãn. Nên giữ ngày thu thử độc lập trước khi mở kết quả.

## 4. Tái lập huấn luyện và benchmark

Gói chứa code trích đặc trưng, kiểm tra chất lượng, fit scaler, Logistic L2, chấm từng fold ngày/phiên, stress test hai ngày dương, cùng manifest và ba artifact cố định. Bản bàn giao dùng artifact có sẵn. Tái huấn luyện chỉ dành cho người muốn tái lập nghiên cứu, cần kho raw/metadata gốc khớp hash trong `coffee/manifest.json` và NumPy 2.3.5. Gói không mang kèm các lượt đo gốc.

Chạy trong **bản sao riêng** của gói để giữ checksum của bản bàn giao. Các script V4/V5 và V6 có thể ghi kết quả huấn luyện mới vào bản sao.

```powershell
python -B -m coffee.benchmark_v4 --data-root "D:\robonose\data"
python -B -m coffee.benchmark_v5 --data-root "D:\robonose\data"
python -B -m coffee.benchmark_v6 --data-root "D:\robonose\data"
python -B -m coffee.analyze_errors_v6
```

Để so cả ba trên cùng giao thức, xem CSV V6 tạo ở `coffee/experiments/v6/03_BENCHMARK_RESULTS.csv`. Mục tiêu của stress test là xem model còn bắt được bao nhiêu khi thiếu đa dạng ngày dương trong train. [Quy trình tái lập](research/12_REPRODUCE.txt) · [Kết luận nghiên cứu](research/10_FINAL_REPORT.txt)
