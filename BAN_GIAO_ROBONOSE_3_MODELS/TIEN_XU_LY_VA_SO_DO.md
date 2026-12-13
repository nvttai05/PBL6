# Tiền xử lý và suy luận cho ba cấu hình RoboNose

Tài liệu mô tả pipeline được đóng gói cùng V3, V4 và Features36 + Euclid. Có thể chạy tiền xử lý riêng để kiểm tra từng bước, hoặc đưa thẳng thư mục lượt đo vào chương trình đối sánh. Cả hai cách gọi cùng một module [preprocess.py](preprocess.py). Thư mục bàn giao có sẵn checkpoint và tham số cân thang. Partner chỉ cần Python, các thư viện trong [requirements.txt](requirements.txt) và dữ liệu muốn chấm.

![Sơ đồ tổng quan từ lượt đo đến điểm đối sánh](SO_DO_PIPELINE.png)

## 1. Đầu vào và kiểm tra chất lượng

Đầu vào là thư mục của **một lượt đã lưu**, gồm `raw.csv` và `metadata.json`. Metadata phải có trạng thái `COMPLETE`, schema `robonose.dataset.v1`, UUID lượt, UUID phiên, thời điểm bắt đầu và cấu hình tương thích với [manifest thiết bị](shared_rescnn64/bundle_artifact.json). Cấu hình trong gói dùng PWM 80%, ADS1115 hệ số 0,0001875 V/count, hệ số chia 1 và profile BME688 300 °C/100 ms với oversampling T×2, H×2, P×4.

Chương trình lấy các cột theo thứ tự cố định dưới đây. Các giá trị điện áp dùng trực tiếp từ raw.

| Thứ tự | Kênh | Cột trong CSV | Đơn vị raw |
| ---: | --- | --- | --- |
| 1 | A0 · TGS2602 | `tgs2602_voltage_v` | V |
| 2 | A1 · MQ3 #1 | `mq3_1_voltage_v` | V |
| 3 | A2 · MQ135 #2 | `mq135_2_voltage_v` | V |
| 4 | A3 · MQ3 #2 | `mq3_2_voltage_v` | V |
| 5 | BME688 gas | `gas_resistance_ohm` | Ω |
| 6 | BME688 RH | `humidity_pct` | %RH |

Quy trình QC trong [handoff_core/core.py](handoff_core/core.py) gồm các bước sau.

1. **Tách pha.** BASELINE có đúng 60 dòng, EXPOSURE có đúng 120 dòng. `mono_s` phải tăng trên toàn bộ lượt. Hai dòng liền nhau trong mỗi pha chính cách nhau 1 giây với sai số tối đa 0,1 giây.
2. **Kiểm tra điểm đo.** Mỗi điểm dùng trong hai pha chính phải hữu hạn, có trạng thái `OK` và cờ `fresh`, `valid` hợp lệ. Gas còn cần `new_data`, `gas_valid`, `heater_stable`. Điện áp và điện trở gas phải dương. RH nằm trong 0–100%. Nếu một kênh trong năm kênh điện áp/gas đứng yên suốt EXPOSURE hoặc có điểm lỗi bắt buộc, lượt bị loại. Chương trình không điền 0 hay nội suy để ép đủ điểm.
3. **Ghi cảnh báo.** QC đo drift của năm kênh điện áp/gas ở 30 điểm cuối BASELINE và cửa sổ sát EXPOSURE nếu có ít nhất 24 dòng BASELINE hoặc WAIT_EXPOSURE. Chỉ số dùng giá trị lớn hơn giữa biên độ đỉnh–đỉnh và độ dốc tuyệt đối quy đổi theo phút, rồi chia cho trung vị. Mốc cảnh báo là 5%. QC còn ghi biến động mức nền và cờ đo vắt qua thời điểm đổi pha. Cấu hình trong gói cho phép tiếp tục với cảnh báo drift.

`RECOVERY`, nhiệt độ, áp suất và các pha chờ khác nằm ngoài tensor đầu vào. Cửa sổ `WAIT_EXPOSURE` chỉ hỗ trợ QC và mốc nền của Features36.

## 2. Chọn mốc nền và biến đổi EXPOSURE

Gọi `x` là một điểm EXPOSURE, `b` là mốc nền của cùng kênh, và `B` là toàn bộ 60 điểm BASELINE. Tính độc lập theo từng kênh.

| Cấu hình | Mốc nền `b` | Phép biến đổi | Chia theo độ dao động |
| --- | --- | --- | --- |
| **V3** | Trung bình 30 điểm cuối BASELINE | A0, A2, A3, gas dùng `ln(x/b)`. A1 và RH dùng `x − b`. | Giữ đáp ứng sau phép biến đổi. |
| **V4** | Trung vị cả 60 điểm BASELINE | A0–A3 và RH dùng `x − b`. Gas dùng `ln(x/b)`. | Chia cho độ lệch chuẩn nền của từng kênh. |
| **Features36 + Euclid** | Trung vị trong 30 giây ngay trước điểm EXPOSURE đầu tiên | Công thức giống V4. | Tính độ lệch chuẩn trên **60 điểm BASELINE**, kể cả khi mốc nền lấy sát EXPOSURE. |

Với V4 và Features36, độ lệch chuẩn dùng mẫu số `N = 60` (`ddof=0`). Gas tính trên `ln(B)`. Đáp ứng được chia cho `max(std, floor)`. Sàn lần lượt là **0,000375 V** cho A0–A3, **0,001** cho gas trong miền log và **0,05 điểm %RH** cho độ ẩm.

Với Features36, cửa sổ sát EXPOSURE lấy các dòng BASELINE hoặc WAIT_EXPOSURE trong khoảng `[t_exp − 30 s, t_exp)`. Cần ít nhất 24 điểm, cả sáu kênh hợp lệ và các dòng có cùng đường khí theo lệnh với EXPOSURE. Nếu thiếu điều kiện, dùng trung vị 30 điểm cuối BASELINE và ghi chế độ fallback trong `baseline_reference`. Khi kiểm chứng ngoài thực tế, cần bảo đảm cửa sổ sát EXPOSURE vẫn là nền sạch trước khi đưa mẫu.

## 3. Cân thang và chuẩn hóa tensor

Sau bước 2 thu được ma trận đáp ứng `r[6,120]`. Cân thang theo từng kênh về thang của dữ liệu đầu vào ResCNN64 gốc.

```text
aligned = (r − source_median) × gain + target_median
model_input = float32((aligned − center) / scale)
```

`source_median`, `gain`, `target_median` nằm trong `parameters.json` của từng cấu hình. Hệ số `gain` là tỷ số IQR của đáp ứng tham chiếu trên IQR của đáp ứng đang dùng. Các tham số đã được fit trên **9 lượt archive tháng 11 đến ngày 10/11**. `center`, `scale` lấy từ [model.json](shared_rescnn64/model.json). Suy luận dùng các tham số cố định. Bản bàn giao tắt bộ lọc trên cả ba cấu hình.

## 4. Từ tensor đã chuẩn hóa đến điểm đối sánh

### V3 và V4

Tạo `baseline_context[36]` từ BASELINE raw. Chia mỗi kênh thành **6 cửa sổ 10 điểm** rồi lấy trung bình. Gas dùng `ln(B)` trước khi tính các trung bình. Vector xếp theo kênh rồi theo cửa sổ. MLP chuẩn hóa vector theo buffer trong checkpoint và chặn đặc trưng chuẩn hóa trong khoảng −4 đến 4.

MLP **36 → 16 → 12** dùng Tanh ở lớp ẩn. Đầu ra đi qua Tanh và nhân 0,5, rồi tách thành 6 offset và 6 slope. Đường hiệu chỉnh cho từng kênh là `0,5 × (offset + slope × τ)`, với `τ` chạy đều từ −1 đến 1 trên 120 điểm. Cộng đường hiệu chỉnh vào tensor chuẩn hóa. Hệ số ngoài ngoặc là `gain` lưu trong checkpoint của các cấu hình bàn giao.

ResCNN64 dùng stem Conv1D, ba block residual, pooling trung bình và cực đại theo thời gian, rồi head **256 → 128 → 64**. Đầu ra 64 chiều được chuẩn L2. Với V4, các nhánh dùng cùng bộ encoder và hai MLP riêng. Nhân các vector nhánh với căn bậc hai trọng số **0,60 / 0,20 / 0,20** rồi nối thành vector 192 chiều. Tích vô hướng giữa hai vector 192 chiều bằng tổng cosine có trọng số của ba nhánh.

```mermaid
flowchart LR
    B["BASELINE 6 × 60"] --> F["6 trung bình mỗi kênh → context 36"]
    X["Tensor EXPOSURE V3 6 × 120"] --> C3["Cộng đường hiệu chỉnh"]
    F --> M3["MLP của V3"]
    M3 --> C3 --> R3["ResCNN64 → vector 64 của V3"]
    Y["Tensor EXPOSURE V4 6 × 120"] --> A["Nhánh trực tiếp → ResCNN64"]
    Y --> C1["Cộng đường hiệu chỉnh nhánh 2"]
    Y --> C2["Cộng đường hiệu chỉnh nhánh 3"]
    F --> M1["MLP nhánh 2"]
    F --> M2["MLP nhánh 3"]
    M1 --> C1 --> R1["ResCNN64 nhánh 2"]
    M2 --> C2 --> R2["ResCNN64 nhánh 3"]
    A --> W["V4 gộp cosine 60 / 20 / 20"]
    R1 --> W
    R2 --> W
```

V3 dùng [checkpoint bộ hiệu chỉnh](01_V3/identity_corrector.pt). V4 dùng [checkpoint chứa hai bộ hiệu chỉnh và trọng số gộp](02_V4/identity_ensemble.pt). [Trọng số ResCNN64](shared_rescnn64/model.pt) dùng chung.

### Features36 + Euclid

Chia mỗi kênh trong tensor chuẩn hóa thành **4 cửa sổ 30 điểm**. Lấy 4 trung vị, khoảng `P90 − P10` của toàn EXPOSURE và hệ số dốc tuyến tính theo tọa độ thời gian từ −1 đến 1. Ghép 6 số mỗi kênh thành vector 36 chiều. Chuẩn hóa từng đặc trưng bằng trung vị và độ phân tán `max(IQR/1,349, 0,05)` fit trên **68 lượt archive tháng 11**. Cả hai tham số nằm trong [parameters.json](03_Features36_Euclid/parameters.json).

```mermaid
flowchart LR
    X["Tensor EXPOSURE 6 × 120"] --> F["4 median + P90−P10 + slope mỗi kênh"]
    F --> Z["Chuẩn hóa vector 36 chiều"]
    Z --> D["Euclid giữa hai lượt"]
    D --> R["Xếp hạng theo khoảng cách tăng dần"]
```

Lệnh đối sánh trả **âm khoảng cách Euclid** cho Features36 để cả ba cấu hình đều có thể xếp điểm cao trước. Điểm giữa các cấu hình thuộc các thang khác nhau. Gói chưa có ngưỡng từ chối người lạ.

## 5. Xuất từng bước và chạy suy luận

Từ thư mục bàn giao, tạo một tệp NPZ cho lượt muốn kiểm tra. Đổi `v4` thành `v3` hoặc `features36` để chọn công thức. Tệp đích phải là đường dẫn mới.

```powershell
python -B preprocess.py --model v4 --trial "D:/samples/query" --output "query_v4.npz"
python -B predict.py --model v4 --query "D:/samples/query" --candidate "D:/samples/ref1" "D:/samples/ref2"
```

| Trường trong NPZ | Kích thước | Nội dung |
| --- | --- | --- |
| `baseline_raw`, `exposure_raw` | 6×60, 6×120 | Giá trị raw đã qua QC, theo thứ tự kênh ghi trong metadata. |
| `baseline_reference` | 6 | Mốc nền được chọn cho từng kênh. |
| `baseline_time_s`, `exposure_time_s` | 60, 120 | Trục thời gian theo giây, lấy điểm EXPOSURE đầu tiên làm mốc 0. |
| `baseline_std`, `response_denominator` | 6, 6 | Độ lệch chuẩn nền và mẫu số sau khi áp dụng sàn. Chỉ có ở V4 và Features36. |
| `delta`, `response` | 6×120 mỗi trường | Đáp ứng sau phép trừ hoặc log tỷ số và sau bước chia. Hai trường trùng ở V3. |
| `aligned`, `model_input` | 6×120 mỗi trường | Đáp ứng đã cân thang và tensor đầu vào sau chuẩn hóa. |
| `baseline_context` | 36 | Đặc trưng BASELINE cho MLP. Chỉ có ở V3 và V4. |
| `features36_raw`, `features36` | 36 mỗi trường | Đặc trưng EXPOSURE trước và sau scaler. Chỉ có ở Features36. |
| `metadata_json` | Chuỗi JSON | Mã cấu hình, thứ tự kênh, UUID, SHA-256 raw, mốc nền thực tế và cảnh báo QC. |

Có thể đọc NPZ bằng NumPy và truyền các mảng đã xử lý vào model. Chọn đúng model đã dùng khi xuất NPZ.

```python
import numpy as np
from predict import TrialModel

model = TrialModel("v4")
with np.load("query_v4.npz", allow_pickle=False) as prepared:
    vector = model.encode_prepared(prepared)
print(vector.shape)  # torch.Size([192])
```

File raw gốc được mở để đọc. NPZ chứa tín hiệu của lượt mà partner cung cấp, nên lưu và chia sẻ nó theo cùng quy tắc với dữ liệu đo của dự án.
