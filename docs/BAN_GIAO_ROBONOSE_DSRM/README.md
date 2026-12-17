# Bàn giao RoboNose DSRM · D1, D3 và F2

Gói đối sánh offline theo quy trình **ba người đăng ký × một mẫu mỗi người, một lượt query**. Ba cấu hình cùng dùng Response720 và negative RMS. **F2** được bàn giao để kiểm chứng tổng thể, **D3** để kiểm chứng khác phiên và **D1** làm đối chứng cùng phiên. Cả ba trả điểm từng cặp và ứng viên A/B/C. Trạng thái hiện tại là **`RESEARCH_ONLY_UNCALIBRATED`** và kết quả `decision` luôn là `null` cho đến khi có bộ quyết định người lạ đã kiểm chứng độc lập.

| File model | Kiến trúc riêng | Cách chạy test riêng | Kết quả chính |
| --- | --- | --- | --- |
| [D1.json](models/D1.json) | Mean30 BASELINE → Response720 → negative RMS | `python -B run.py demo --method D1` | Top-1 demo **4/4**; OSCR khác phiên **0,2310** |
| [D3.json](models/D3.json) | Median Pre30 trước EXPOSURE → Response720 → negative RMS | `python -B run.py demo --method D3` | OSCR khác phiên **0,3950**, cao nhất trong ba model |
| [F2.json](models/F2.json) | Midpoint của mốc D1 và D3 → Response720 → negative RMS | `python -B run.py demo --method F2` | OSCR demo **0,6429**; Top-1 khác phiên **12/20** |

Ba file trong `models/` được runtime đọc khi chọn model. Đây là ba bộ đối sánh tín hiệu, mỗi bộ gồm cấu hình mốc nền riêng, mã xử lý và sáu hệ số scale dùng chung. Gửi **cả thư mục bàn giao** để giữ đủ các thành phần và demo kiểm chứng.

## 1. Mở lên và chạy

Cần **Python 3.10 trở lên**. Gói chỉ dùng thư viện chuẩn Python, chạy offline và không cần cài thêm package. Mở PowerShell trong thư mục này và chạy:

```powershell
python -B run.py
```

Kết quả mẫu là `DEMO_PASS`, đối chiếu **99 điểm cặp** từ ba mẫu đăng ký và 11 lượt query thực nghiệm. Bốn lượt thuộc gallery, bảy lượt ngoài gallery đều từ cùng một người. Các thư mục `demo/A`, `demo/B`, `demo/C`, `demo/query_01` đến `demo/query_11` dùng tín hiệu đo thật đã rút gọn cột và thay UUID bằng ID demo. So với bản ghi đầy đủ, các giá trị dùng để tính điểm được giữ nguyên.

Ba lệnh test riêng ở bảng đầu mỗi lệnh kiểm **33 điểm cặp** và 11 ứng viên với [điểm đối chứng](demo/expected_scores.csv). Khi chạy `match`, dùng `--method D1`, `--method D3` hoặc `--method F2` để chọn đúng file model. Bỏ tuỳ chọn để lấy kết quả cả ba trong cùng một lần chạy.

Đối sánh thử một lượt bằng F2 hoặc bỏ `--method F2` để chạy cả ba:

```powershell
python -B run.py match --query demo/query_03 --a demo/A --b demo/B --c demo/C --method F2
```

Đưa dữ liệu riêng vào lệnh bằng cách thay bốn đường dẫn bằng bốn thư mục lượt đo chứa `raw.csv` và `metadata.json`. A, B, C là nhãn do người tích hợp ánh xạ với ba người khác nhau. Ví dụ với đường dẫn có dấu cách:

```powershell
python -B run.py match --query "D:/Thu mau/Query" --a "D:/Thu mau/Dang ky A" --b "D:/Thu mau/Dang ky B" --c "D:/Thu mau/Dang ky C"
```

Các lệnh `match` xuất JSON qua stdout. Với dữ liệu đầu vào hợp lệ, mã thoát là `0`. Lỗi file, schema và chất lượng pha chính trả mã `2` kèm lời giải thích trên stderr. Nếu máy dùng Python Launcher, có thể thay `python` bằng `py -3`. Khi cần gọi từ ngoài thư mục, dùng đường dẫn đầy đủ đến `run.py`.

## 2. Kiến trúc và tiền xử lý

```mermaid
flowchart LR
    A[Raw CSV và metadata mỗi lượt] --> B[Kiểm tra pha, cadence, cờ tín hiệu và đường khí]
    B --> C[6 kênh, chỉ ln BME gas]
    C --> D[D1: mean 30 BASELINE cuối]
    C --> E[D3: median 30 trước EXPOSURE]
    D --> F[F2: midpoint hai mốc]
    E --> F
    D --> G[EXPOSURE trừ mốc tương ứng rồi chia scale khóa]
    E --> G
    F --> G
    G --> H[Response720: 6 × 120 cho mỗi lượt và mỗi cấu hình]
    H --> I[Negative RMS độc lập với từng mẫu đăng ký A, B, C]
    I --> J[Ba điểm cặp, ứng viên Top-1, margin và trạng thái]
```

| Kênh | Cột CSV | Miền tính toán |
| --- | --- | --- |
| A0 · TGS2602 | `tgs2602_voltage_v` | V |
| A1 · MQ3 #1 | `mq3_1_voltage_v` | V |
| A2 · MQ135 #2 | `mq135_2_voltage_v` | V |
| A3 · MQ3 #2 | `mq3_2_voltage_v` | V |
| BME688 gas | `gas_resistance_ohm` | ln(Ω) |
| BME688 RH | `humidity_pct` | %RH |

1. Đọc export `robonose.dataset.v1` có `metadata.status = COMPLETE`, `metadata.trial_id` là UUID và các dòng raw cùng schema/UUID. `raw_sha256` trong metadata là tùy chọn. Khi có trường này, chương trình kiểm tra hash trước khi xử lý. Query và ba reference phải có UUID cùng hash riêng biệt.
2. Giữ đúng `BASELINE` **60** điểm và `EXPOSURE` **120** điểm, kiểm `mono_s` với bước 1 giây ± 0,1 giây trong từng pha. Cả hai pha phải có `air_path_commanded = SAMPLE` và BASELINE kết thúc trước EXPOSURE. Mỗi kênh phải có trạng thái `OK`, `fresh`, `valid`; BME gas cần thêm `gas_valid`, `heater_stable`, `new_data`. Cờ `NEGATIVE` hoặc `ADC_LIMIT`, nếu xuất hiện trong cột quality tương ứng, làm kênh mất hợp lệ. Giá trị phải hữu hạn, bốn điện áp và gas phải dương, RH trong `[0, 100]`.
3. Gọi \(g_c(x)\) là tín hiệu miền tính toán. Với BME gas, \(g_c(x)=\ln x\), nên **lấy log trước khi tính mốc và trước khi trừ mốc**. Các kênh khác giữ tuyến tính. `RECOVERY`, nhiệt độ, áp suất và các pha chờ khác nằm ngoài vector. Pipeline tính trực tiếp trên lưới 1 Hz, không có smoothing, MLP Guard, PCA hay CNN.
4. Tính mốc nền cho từng lượt và từng kênh như bảng bên dưới. Cửa sổ D3 lấy tối đa 30 điểm cuối từ `BASELINE` và `WAIT_EXPOSURE` trong 30 giây trước mẫu `EXPOSURE` đầu tiên. Cần đủ 30 điểm hợp lệ, cùng đường khí `SAMPLE`, cadence 1 giây ± 0,1 giây và điểm cuối cách EXPOSURE 1 giây ± 0,1 giây. Nếu cửa sổ không đạt, D3 dùng median của 30 điểm BASELINE cuối và API ghi lý do vào `pre30_fallback`. F2 sử dụng mốc D3 sau fallback. D1 dùng riêng BASELINE.
5. Tạo `Response720` từ 120 điểm EXPOSURE của sáu kênh. Với trial \(i\), cấu hình \(m\), kênh \(c\) và thời điểm \(t\), công thức là \(R_{m,i,c,t}=[g_c(x_{i,c,t})-a_{m,i,c}]/\sigma_c\). Scale \(\sigma_c\) được khóa từ 68 mẫu archive theo `max(IQR / 1.349, floor)` trên EXPOSURE trong miền tính toán. Floor theo thứ tự kênh là `[0.000375, 0.000375, 0.000375, 0.000375, 0.001, 0.05]`. Gói dùng sáu hệ số đã lưu trong [artifact](artifacts/response720.json).

| Cấu hình | Mốc nền \(a_{m,i,c}\) | Vai trò |
| --- | --- | --- |
| **D1 Mean30** | Mean của 30 điểm BASELINE cuối đã chuyển miền | Đối chứng cơ sở cùng phiên; độc lập với cửa sổ WAIT_EXPOSURE |
| **D3 Pre30** | Median của 30 điểm ngay trước EXPOSURE đã chuyển miền; fallback như bước 4 | Đối chứng chính khác phiên |
| **F2 Midpoint Anchor** | \((a_{D1,i,c}+a_{D3,i,c})/2\) trên từng lượt và kênh | Kết hợp hai mốc nền trước khi so khớp |

Mỗi cấu hình so query \(q\) với từng reference \(r\) theo \(s(q,r)=-\sqrt{\sum_{c,t}(R_{q,c,t}-R_{r,c,t})^2/720}\). Giá trị gần 0 hơn thể hiện hai tensor gần hơn. F2 tính RMS trên tensor midpoint, dùng chung scale của D1/D3. Đây là fusion ở mốc nền. Thêm hoặc thay một reference có thể đổi hạng ứng viên, nhưng điểm của cặp query–reference còn nguyên sẽ giữ nguyên. Cấu hình DSRM được thể hiện đầy đủ bằng mã nguồn và artifact scale; cả ba chạy trực tiếp từ dữ liệu mẫu.

## 3. Đọc kết quả và tích hợp

| Trường JSON | Ý nghĩa |
| --- | --- |
| `status` / `decision` | Chế độ nghiên cứu chưa hiệu chuẩn; `null` nghĩa là chưa có quyết định danh tính hay người lạ |
| `methods.D1`, `methods.D3`, `methods.F2` | Kết quả độc lập của từng cấu hình được yêu cầu |
| `ranking` | Ba dòng `slot`, `reference_id`, `score`, từ điểm cao đến thấp |
| `candidate` | Ứng viên Top-1; `null` nếu hai điểm đầu bằng nhau trong dung sai số `1e-7 + 1e-6 × max(abs(s1), abs(s2))` |
| `maximum`, `margin` | Điểm cao nhất và hiệu với điểm nhì để chẩn đoán; chưa dùng làm ngưỡng vận hành |
| `methods.<model>.model_sha256` | SHA-256 của file model riêng đã nạp |
| `pre30_fallback` | Lý do fallback từng lượt query/A/B/C; `null` nghĩa là cửa sổ trước EXPOSURE đạt QC |
| `artifact_sha256` | Hash cấu hình scale để tái lập lần chạy |

Điểm là negative RMS trên từng cặp. Đọc `−0,21` là gần hơn `−0,31` trong cùng cấu hình và cùng artifact; các điểm này chưa hiệu chuẩn thành xác suất hay phần trăm nhận dạng. Khi tích hợp UI, hiển thị `candidate` là **ứng viên gần nhất**, lấy `decision` để điều khiển trạng thái xác minh. Với gói này, `decision = null` nên hiển thị trạng thái chưa xác minh.

Từ mã Python chạy trong thư mục bàn giao:

```python
from dsrm import Matcher

matcher = Matcher()
result = matcher.match(
    "demo/query_03",
    {"A": "demo/A", "B": "demo/B", "C": "demo/C"},
    methods=("F2",),
)
print(result["methods"]["F2"]["ranking"])
```

Khi chạy nhiều query với cùng gallery, dùng `load_trial` cho ba reference một lần rồi truyền các đối tượng đã đọc vào `Matcher.rank(query_trial, reference_trials, method)`. Nếu đổi reference hoặc artifact, nạp lại trước khi chạy. Người tích hợp cần đối chiếu cấu hình thiết bị với nguồn benchmark (A0 TGS2602, A1 MQ3 #1, A2 MQ135 #2, A3 MQ3 #2, BME688, 1 Hz). Gói xác thực tín hiệu/schema và đường khí ghi trong raw; độ tương thích của một cấu hình thiết bị khác cần kiểm chứng riêng.

## 4. Kết quả thực nghiệm

| Phương pháp | Top-1 demo | OSCR demo | Quen đúng ở 0/7 Huy | Top-1 khác phiên | Pair AUC khác phiên | Gallery AUROC khác phiên | OSCR khác phiên | Quen đúng ở FPIR ≤ 10% khác phiên |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D1 | 4/4 | 0,6071 | 2/4 | 9/20 | 0,7031 | 0,5371 | 0,2310 | 0/20 |
| D3 | 2/4 | 0,4286 | 0/4 | 11/20 | 0,6953 | **0,6794** | **0,3950** | 0/20 |
| F2 | 4/4 | **0,6429** | 2/4 | **12/20** | **0,7813** | 0,6460 | 0,3780 | 0/20 |

D3 tốt nhất khác phiên theo OSCR và Gallery AUROC. F2 có OSCR demo cao nhất, nhưng vẫn chỉ có hai lượt quen vượt điểm của cả bảy lượt Huy như D1. Khác phiên cả ba đều không có lượt quen đúng ở vùng FPIR thấp. Hai mươi tình huống quen khác phiên lặp từ hai lượt đo thật của một người; bảy lượt ngoài gallery trong demo cũng là một người. Các số này là benchmark hồi cứu, chưa đủ để hiệu chuẩn người lạ. [Số liệu từng tập và kiểm tra tương đương](artifacts/benchmark.json)

Đối chiếu mã bàn giao với artifact nghiên cứu trên **46 episode, 44 raw, 1.179 dòng chấm gallery, 3.537 điểm cặp** cho sai số tuyệt đối tối đa khoảng **4,26 × 10⁻¹⁴** và trùng toàn bộ ứng viên Top-1. Tập đầy đủ dùng để đối chiếu tại dự án; demo mang theo 14 trial rút gọn để người nhận chạy lại 99 điểm cặp bằng `python -B run.py demo`.

Đã chạy thử bản sao của thư mục bàn giao ngoài repo. Demo riêng của D1, D3 và F2 đều qua **33/33** điểm; demo chung qua **99/99**. Lệnh `match` đã trả đúng hash file model được chọn và đủ ba điểm ứng với A, B, C.

## 5. Cấu trúc bàn giao

| Đường dẫn | Nội dung |
| --- | --- |
| [run.py](run.py) | CLI demo và đối sánh một lượt |
| [D1.json](models/D1.json), [D3.json](models/D3.json), [F2.json](models/F2.json) | Ba file model mà CLI/API nạp riêng theo cấu hình được chọn |
| [dsrm/preprocessing.py](dsrm/preprocessing.py) | Adapter raw, QC, mốc nền và Response720 |
| [dsrm/__init__.py](dsrm/__init__.py) | Nạp artifact, negative RMS, xếp hạng A/B/C và API |
| [artifacts/response720.json](artifacts/response720.json) | Cấu hình sáu kênh và scale cố định |
| [artifacts/benchmark.json](artifacts/benchmark.json) | Số liệu gốc rút gọn và kết quả đối chiếu bản đóng gói |
| [demo/](demo/) | Dữ liệu mẫu, metadata và điểm đối chứng |
