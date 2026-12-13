# Kiến trúc Gallery Z + BME và Fixed Z + BME

Hai pipeline dùng chung ba model **V3, V4 và Features36** để xếp hạng mẫu đăng ký theo UUID. **Gallery Z + BME** cân điểm theo gallery hiện tại với trọng số **15/57/28**. **Fixed Z + BME** dùng tham số cân điểm đã lưu từ tháng 11 với trọng số **8/66/26**. Cả hai dùng cùng quy tắc kiểm tra chéo BME để quyết định có nâng một ứng viên lên đầu hay giữ nguyên thứ hạng gộp.

## 1. Ảnh kiến trúc

### Gallery Z + BME

![Gallery Z qua ba model, cân điểm trên gallery rồi kiểm tra chéo BME](docs/ensemble/gallery_z_bme.png)

### Fixed Z + BME

![Fixed Z qua ba model, cân điểm bằng tham số tháng 11 rồi kiểm tra chéo BME](docs/ensemble/fixed_z_bme.png)

## 2. Dữ liệu và tiền xử lý

Mỗi lượt có **6 kênh** gồm A0, A1, A2, A3, BME gas và RH. Mỗi kênh có **60 điểm BASELINE** và **120 điểm EXPOSURE**. Gọi \(B_{c,i}\) và \(E_{c,t}\) lần lượt là điểm nền và điểm phơi mẫu của kênh \(c\). Query và từng UUID trong gallery đi qua cùng phiên bản tiền xử lý, encoder và scaler tương ứng.

| Nhánh | Mốc nền \(b_c\) | Biến đổi exposure | Đầu ra dùng để đối sánh |
| --- | --- | --- | --- |
| V3 | Trung bình 30 điểm cuối BASELINE | Log tỷ số ở A0/A2/A3 và BME gas. Trừ nền ở A1 và RH. | MLP hiệu chỉnh → ResCNN64 → cosine |
| V4 | Trung vị 60 điểm BASELINE | Trừ nền ở điện áp/RH, log tỷ số ở BME gas, rồi chia cho độ lệch chuẩn nền theo kênh | ResCNN64 trên ba phiên bản tín hiệu → cosine gộp **60/20/20** |
| Features36 | Trung vị cửa sổ 30 giây sát EXPOSURE. Khi cửa sổ thiếu dữ liệu hợp lệ, lấy trung vị 30 điểm cuối BASELINE. | Công thức trừ/log và chia độ lệch chuẩn như V4 | 36 thống kê → chuẩn hóa → âm khoảng cách Euclid |
| CNN kiểm tra BME | Cùng mốc và cùng tensor tiền xử lý với Features36 | Công thức như V4 | ResCNN64 đi thẳng → cosine |

Cấu hình đã chấm dùng V3 và V4 bàn giao **tắt lọc**. Cửa sổ sát exposure có thể lấy điểm BASELINE hoặc WAIT_EXPOSURE, cần **ít nhất 24 điểm hợp lệ trong 30 giây** và cùng đường khí với EXPOSURE. Điểm gộp vẫn tính khi Features36 phải dùng mốc dự phòng. Kiểm tra BME chỉ xét các lượt có cửa sổ sát exposure hợp lệ.

V3 tính \(r_{c,t}=\ln(E_{c,t}/b_c)\) ở bốn kênh nêu trên và \(r_{c,t}=E_{c,t}-b_c\) ở A1/RH. Với ba nhánh còn lại, đặt \(g_c(x)=\ln x\) cho BME gas và \(g_c(x)=x\) cho điện áp và RH:

$$
r_{c,t}=
\frac{g_c(E_{c,t})-g_c(b_c)}
{\max\{\operatorname{std}_{i=1}^{60}[g_c(B_{c,i})],\,\epsilon_c\}}
$$

Sàn \(\epsilon_c\) là **0,000375 V** cho A0–A3, **0,001** trên thang log cho BME gas và **0,05 điểm phần trăm** cho RH. Kể cả khi tử số lấy mốc sát exposure, mẫu số vẫn dùng 60 điểm BASELINE.

Trước encoder hoặc trích đặc trưng, benchmark căn trung vị và IQR của từng kênh về thang tham chiếu rồi áp dụng center/scale của artifact ResCNN64. Phần căn thang được fit trên archive đến hết **10/11/2026**. \(M\) là trung vị và \(Q_{75}-Q_{25}\) là IQR.

$$
y_{c,t}=M^{\mathrm{ref}}_c+
(r_{c,t}-M^{\mathrm{src}}_c)\frac{\operatorname{IQR}^{\mathrm{ref}}_c}{\operatorname{IQR}^{\mathrm{src}}_c},
\qquad
X_{c,t}=\frac{y_{c,t}-\mathrm{center}_c}{\mathrm{scale}_c}
$$

Khi IQR nguồn không vượt \(10^{-10}\), code đặt tỷ lệ IQR bằng 0. Tensor \(X\) có kích thước **6 × 120**. [Biến đổi và căn thang](scripts/benchmark_baseline_v5.py) · [Cách dựng tensor và điểm](scripts/benchmark_learned_ensemble.py)

## 3. Ba điểm đầu vào

- **V3.** MLP lấy 36 trung bình cửa sổ từ 60 điểm nền, chạy **Linear 36 → 16 → Tanh → Linear 16 → 12**. Sáu đầu ra đầu là offset, sáu đầu ra sau là slope. Với \(p=0{,}5\tanh(a_2)\), tách \(p=(o,h)\) và cộng \(0{,}5(o_c+h_c\tau_t)\) vào \(X_{c,t}\), với \(\tau_t\) chạy từ −1 đến 1. ResCNN64 dùng Conv1D, ba khối residual, mean/max pooling và head **256 → 128 → 64**. Embedding được chuẩn hóa L2 trước khi chấm cosine \(s_3(q,j)=e_q^\top e_j\).
- **V4.** Chạy cùng ResCNN64 trên ba đầu vào: tín hiệu đi thẳng, tín hiệu qua MLP riêng của V4, và tín hiệu qua MLP có trọng số giống V3. Với \(c_i(q,j)\) là cosine của nhánh \(i\), điểm cuối là \(s_4(q,j)=0{,}60c_1+0{,}20c_2+0{,}20c_3\).
- **Features36.** Mỗi kênh tạo 4 trung vị của 4 đoạn liên tiếp, \(P_{90}-P_{10}\), và slope \(\sum_t X_{c,t}\tau_t/\sum_t\tau_t^2\). Nối sáu kênh thành 36 số, rồi chuẩn hóa từng chiều \(z_i=(f_i-\operatorname{median}_{\mathrm{train}}(f_i))/\max(\operatorname{IQR}_{\mathrm{train}}(f_i)/1{,}349,\,0{,}05)\). Điểm cuối \(s_F(q,j)=-\lVert z_q-z_j\rVert_2\). [MLP](models_v2/learned.py) · [ResCNN64](robonose_s3/rescnn64.py) · [Ghép điểm V4](models_v4/identity.py) · [Hàm rút 36 đặc trưng](models_v5/benchmark_head_features.py)

## 4. Hai công thức gộp

Với model \(m\in\{3,4,F\}\), \(s_m(q,j)\) là điểm của query \(q\) với ứng viên \(j\). Thứ tự ứng viên được tính theo chiều **điểm cao hơn đứng trước**.

### Gallery Z

Với gallery \(G(q)\) có \(N\) ứng viên, lấy mean và độ lệch chuẩn riêng trên **cột điểm của mỗi model**:

$$
\mu_m(q)=\frac1N\sum_{j\in G(q)}s_m(q,j),
\qquad
\sigma_m(q)=\sqrt{\frac1N\sum_{j\in G(q)}[s_m(q,j)-\mu_m(q)]^2}
$$

$$
z_m^{G}(q,j)=\frac{s_m(q,j)-\mu_m(q)}{\sigma_m(q)},
\qquad
S_G=0{,}15z_3^G+0{,}57z_4^G+0{,}28z_F^G
$$

Code cho cột gần hằng đóng góp 0. Thêm hoặc bỏ ứng viên có thể đổi mean/std và làm đổi điểm gộp của các UUID còn lại.

### Fixed Z

Với mỗi query archive tháng 11, chỉ lấy các cặp khác ngày và khác phiên. Mean cố định là trung bình của các mean theo query. Phương sai cố định là trung bình của bình phương độ lệch quanh mean cố định, cũng cho mỗi query trọng số như nhau.

$$
z_m^{F}(q,j)=\frac{s_m(q,j)-\mu_m^{\mathrm{Nov}}}{\sigma_m^{\mathrm{Nov}}},
\qquad
S_F=0{,}08z_3^F+0{,}66z_4^F+0{,}26z_F^F
$$

| Model | Mean cố định | Độ lệch chuẩn cố định |
| --- | ---: | ---: |
| V3 | 0,074051 | 0,288300 |
| V4 | 0,184353 | 0,328805 |
| Features36 | −11,830222 | 4,674226 |

Bảng làm tròn sáu chữ số để đọc. Code dùng số đầy đủ trong bundle. Một cặp query–UUID giữ cùng điểm chuẩn hóa khi thêm hoặc bỏ ứng viên khác. Trọng số **60/20/20 của V4** thuộc tầng tạo điểm V4. Trọng số **15/57/28 hoặc 8/66/26** thuộc tầng gộp ba model. [Chuẩn hóa điểm](robonose_s3/ensemble.py) · [Fit Fixed Z](scripts/benchmark_three_model_ensemble.py)

## 5. Quy tắc kiểm tra chéo BME

1. Lấy tối thiểu hai ứng viên có nền sát exposure hợp lệ, với query cũng đủ điều kiện. Chấm cosine từ **CNN đi thẳng** trên tensor gần exposure.
2. Tính đóng góp của từng kênh trong Features36 đã chuẩn hóa. Với sáu đặc trưng mỗi kênh, \(D_c(q,j)=\sum_{k=1}^{6}(z_{q,c,k}-z_{j,c,k})^2\). Hai phép xếp hạng Euclid dùng \(D_{\mathrm{all}}=\sum_c D_c\) và \(D_{-\mathrm{BME}}=\sum_{c\ne\mathrm{BME}}D_c\), chọn giá trị nhỏ nhất.
3. Chỉ nâng ứng viên khi **CNN và \(D_{\mathrm{all}}\) cùng có một Top-1 duy nhất theo UUID**, đồng thời **\(D_{-\mathrm{BME}}\) có một Top-1 duy nhất khác UUID đó**. Đây là phép kiểm tra BME có quyết định thứ hạng Features36 ở lượt này hay không.
4. Khi đủ điều kiện và UUID đồng thuận chưa đứng đầu, nâng điểm của nó lên \(\max(S)+10^{-5}\max(1,|\max(S)|)\). Các UUID khác giữ điểm và thứ tự. Nếu hòa ở bước dự phòng, thiếu cửa sổ hợp lệ hoặc các nhánh bất đồng, giữ nguyên kết quả gộp.

Ví dụ trên \(711\mathrm{de}148\), dịch mốc về gần exposure làm đáp ứng trung bình BME gas ở hai nửa pha đổi từ **+1,97/+0,98** thành **−1,47/−2,46** theo đơn vị độ lệch chuẩn nền. Cả CNN lẫn Features36 lúc đó chọn đúng lượt Tài `72e8f501`. Khi bỏ riêng BME, Features36 đổi ứng viên dẫn đầu. [Code kiểm tra BME và nâng hạng](scripts/benchmark_robust_ensemble.py) · [Chẩn đoán điểm gốc](runtime/ensemble/three_model_diagnostics.json)

## 6. Kết quả đã chạy

Mỗi ô ghi **Top-1 · MRR**, với MRR là trung bình nghịch đảo hạng của mẫu đúng người đứng cao nhất.

| Cấu hình | Hardware tháng 11 | Khác phiên 1–4/12 | Xác minh đăng ký ngày 4/12 |
| --- | ---: | ---: | ---: |
| Gallery Z 15/57/28 | 10/13 · 0,8462 | 9/18 · 0,6026 | 4/4 · 1,0000 |
| **Gallery Z + BME** | **10/13 · 0,8462** | **11/18 · 0,7048** | **4/4 · 1,0000** |
| Fixed Z 8/66/26 | 7/13 · 0,7205 | 10/18 · 0,6263 | 4/4 · 1,0000 |
| **Fixed Z + BME** | **7/13 · 0,7205** | **12/18 · 0,7288** | **4/4 · 1,0000** |

| Ngày | Gallery Z + BME | Fixed Z + BME |
| --- | ---: | ---: |
| 01/12 | 4/7 | 4/7 |
| 02/12 | 1/2 | 2/2 |
| 03/12 | 2/2 | 2/2 |
| 04/12 | 4/7 | 4/7 |
| **Tổng** | **11/18 · 61,1%** | **12/18 · 66,7%** |

Hai pipeline sửa đúng cùng hai lượt **Tài `711de148` từ Sơn sang Tài** và **Tài `72e8f501` từ Huy sang Tài**. Hai lượt chọn nhau làm mẫu tham chiếu. Mỗi cấu hình giữ nguyên UUID thắng của preset tương ứng ở 16 lượt tháng 12 còn lại, 13 lượt hardware tháng 11 và 4 lượt xác minh. Chênh một lượt giữa hai pipeline đến từ Toàn `1c4ca369` ngày 2/12, vốn đã được Fixed Z xếp đúng trước bước BME.

Fixed Z + BME đạt Top-1 cao hơn trên tháng 12. Gallery Z + BME đạt Top-1 cao hơn trên hardware tháng 11. Quy tắc BME được thiết kế từ các ca đã phân tích trong 18 lượt, nên các số tháng 12 là kết quả khảo sát. Số **4/4** là xếp hạng trên gallery đăng ký có người đúng. Nó chưa đo khả năng phát hiện người ngoài gallery hoặc hiệu chuẩn xác suất. [Kết quả từng UUID](models/ensemble/gallery_fixed_bme/results.json)

## 7. Chạy trên mẫu mới và chạy lại benchmark

File `.pt` của mỗi pipeline chứa cấu hình hợp nhất và tham số tiền xử lý đã fit. Khi đưa **raw** vào, cần chạy tiền xử lý và các encoder nền trước bước gộp. Hai file dưới đây tự thực hiện trọn luồng từ raw tới xếp hạng. Chạy từ **thư mục gốc dự án**.

| Pipeline | Checkpoint riêng | Điểm vào để chạy |
| --- | --- | --- |
| Gallery Z + BME | [gallery_z_bme.pt](models/ensemble/gallery_fixed_bme/gallery_z_bme.pt) | [preprocess_gallery_z_bme.py](models/ensemble/gallery_fixed_bme/preprocess_gallery_z_bme.py) |
| Fixed Z + BME | [fixed_z_bme.pt](models/ensemble/gallery_fixed_bme/fixed_z_bme.pt) | [preprocess_fixed_z_bme.py](models/ensemble/gallery_fixed_bme/preprocess_fixed_z_bme.py) |

Mỗi tham số trỏ vào **thư mục một lượt đo đã chốt**, có `raw.csv` và `metadata.json`. Truyền một query và ít nhất hai lượt đăng ký khác nhau. Điểm vào tự kiểm tra phiên bản artifact, đọc các pha, áp dụng scaler đã lưu, chạy V3/V4/Features36 và xếp hạng. Khi chạy mẫu mới chỉ cần query, gallery và các checkpoint. Archive tháng 11 chỉ dùng lúc fit hoặc chạy lại benchmark.

~~~powershell
$trials = 'data/2026-12-04/Phien_125145_2026-12-04_7e9733b94a50/trials'
$query = (Get-ChildItem -LiteralPath $trials -Directory -Filter 'Tai_xacminh_01_*').FullName
$gallery = (Get-ChildItem -LiteralPath $trials -Directory -Filter '*_dangky_*').FullName

& 'D:/PBL6/.venv/Scripts/python.exe' -B -m models.ensemble.gallery_fixed_bme.preprocess_gallery_z_bme --query $query --gallery $gallery
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m models.ensemble.gallery_fixed_bme.preprocess_fixed_z_bme --query $query --gallery $gallery
~~~

Đầu ra là JSON gồm UUID thắng, thứ hạng và điểm của từng ứng viên, trạng thái cảnh báo và tính hợp lệ của nền sát exposure. Nếu hòa ở hạng đầu thì trả `TIED`. Với app Python, gọi `compare_trials(checkpoint, query_folder, gallery_folders)` trong [điểm vào dùng chung](scripts/compare_ensemble_trials.py). Cần giữ [thư mục ResCNN64](models/rescnn64/20261119_053351_6b8717), [MLP V3](models_v3/identity_corrector.pt) và [checkpoint V4](models_v4/identity_ensemble.pt) đúng phiên bản. Các điểm vào này chạy offline.

### Chạy lại bộ benchmark

Bundle thử nghiệm chạy cả hai pipeline và các đối chứng gate/A1. Xem `gallery_bme` và `fixed_bme` trong JSON trả về.

~~~powershell
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_robust_ensemble --evaluate models/ensemble/gallery_fixed_bme/checkpoint.pt
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m unittest discover -s tests -p test_robust_ensemble.py -v
~~~

Đã chạy 4 bài unittest cho các điều kiện BME, chặn A1, nâng hạng và giới hạn gate. Nạp lại bundle tái lập Top-1, số lượt và MRR của cả ba giao thức. [Bundle thử nghiệm](models/ensemble/gallery_fixed_bme/checkpoint.pt) · [Code benchmark](scripts/benchmark_robust_ensemble.py) · [Báo cáo tổng hợp](KE_HOACH_TICH_HOP_3_ENSEMBLE_WEB_DEV.md)
