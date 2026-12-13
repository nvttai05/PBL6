# BÁO CÁO KỸ THUẬT: V3, V4 VÀ FEATURES36 + EUCLID CỦA ROBONOSE

**Ngày lập:** 08/12/2026 — Asia/Saigon.  
**Phạm vi:** ba pipeline mới trong `BAN_GIAO_ROBONOSE_3_MODELS` và cách chúng đang được dùng trên web thu data cũ. Model ResCNN64 cũ được nhắc tới để giải thích phần dùng chung, không tính thành model thứ tư trong phạm vi báo cáo này.

**Căn cứ:** đọc source preprocessing/inference, JSON cấu hình, metadata và tensor shapes trong checkpoint; đối chiếu tài liệu bàn giao và adapter web. Không train, sửa trọng số, sửa dữ liệu hoặc thực hiện phép đo phần cứng để lập báo cáo.

## 1. Tóm tắt để hiểu nhanh

Ba tên V3, V4 và Features36 là **ba cách biến một lượt đo mùi thành vector rồi so với lượt khác**. Chúng không phải ba mạng CNN hoàn toàn độc lập.

- **V3:** xử lý đáp ứng cảm biến theo một cách riêng, dùng một MLP đọc thông tin nền để hiệu chỉnh tín hiệu, rồi dùng ResCNN64 tạo vector 64 chiều. Hai vector được so bằng cosine.
- **V4:** xử lý/chuẩn hóa theo độ dao động nền, chạy ba nhánh dùng chung một ResCNN64, hai nhánh có MLP hiệu chỉnh riêng. Ghép các vector theo trọng số 60/20/20 thành vector 192 chiều và so bằng cosine.
- **Features36 + Euclid:** dùng các thống kê được thiết kế rõ ràng để rút tín hiệu thành 36 đặc trưng. Không chạy CNN/MLP để tạo vector; dùng khoảng cách Euclid sau chuẩn hóa đặc trưng.

Một lượt đầu vào có dữ liệu BASELINE và EXPOSURE. Muốn đối sánh phải xử lý **cả mẫu cần kiểm tra và các mẫu ứng viên bằng cùng một pipeline/version**. Không so trực tiếp vector V3 với vector V4 hoặc Features36.

Hệ hiện tại thực hiện **truy hồi/xếp hạng mẫu giống nhất trong một tập được cung cấp**. Chưa có ngưỡng hiệu chuẩn để bảo đảm xác minh danh tính đúng/sai hoặc kết luận người lạ. Điểm cosine không phải xác suất; khoảng cách Euclid cũng không phải phần trăm khác biệt.

## 2. Bảng so sánh tổng thể

| Tiêu chí | V3 | V4 | Features36 + Euclid |
| --- | --- | --- | --- |
| Bản chất | Biểu diễn học bằng CNN, có MLP hiệu chỉnh | Ensemble ba biểu diễn CNN | Đặc trưng thống kê + metric |
| Đầu vào chính | BASELINE 6×60 và EXPOSURE 6×120 | Như V3 | Như V3; có thể dùng WAIT để chọn nền |
| Mốc nền | Mean 30 điểm cuối BASELINE | Median toàn bộ 60 điểm BASELINE | Median 30 giây sát EXPOSURE; có fallback |
| A0/A2/A3 | Log tỷ số so nền | Hiệu so nền | Hiệu so nền |
| A1 | Hiệu so nền | Hiệu so nền | Hiệu so nền |
| Gas BME | Log tỷ số | Log tỷ số | Log tỷ số |
| RH | Hiệu so nền | Hiệu so nền | Hiệu so nền |
| Chia theo std nền | Không | Có, với floor | Có, với floor |
| Alignment theo kênh | Có | Có | Có |
| Chuẩn hóa center/scale dùng chung | Có | Có | Có, trước trích đặc trưng |
| MLP đọc nền | Một | Hai bộ trọng số riêng | Không |
| Số lượt chạy CNN/mẫu | Một | Ba, dùng chung weights | Không |
| Vector cuối | 64 chiều, chuẩn L2 | 192 chiều, chuẩn L2 theo cấu trúc ghép | 36 chiều đã scale, không chuẩn L2 |
| Metric | Cosine | Cosine gộp trọng số | Euclid |
| Hướng tốt hơn | Điểm cao hơn | Điểm cao hơn | Khoảng cách thấp hơn |
| Lọc trong CLI bàn giao | Không | Không | Không |
| Lọc đang dùng trên web | Không | MA3 chỉ nhánh filtered, phiên bản riêng | Không |
| Phụ thuộc model.pt CNN | Có | Có | Không dùng weights CNN |
| Phụ thuộc model.json/scaler chung | Có | Có | Có |
| Dependencies của code bàn giao | NumPy + Torch | NumPy + Torch | NumPy + Torch, dù không chạy CNN |
| Threshold xác nhận/Unknown | Chưa có | Chưa có | Chưa có |

## 3. Dữ liệu đầu vào và ý nghĩa vật lý

### 3.1 Sáu kênh được dùng

Hệ có năm cảm biến vật lý và có thể vẽ tám giá trị. Model chỉ lấy sáu kênh sau, theo đúng thứ tự:

| Chỉ số | Kênh | Cột CSV | Đơn vị trước preprocessing |
| ---: | --- | --- | --- |
| 0 | TGS2602, A0 | tgs2602_voltage_v | V |
| 1 | MQ3 #1, A1 | mq3_1_voltage_v | V |
| 2 | MQ135 #2, A2 | mq135_2_voltage_v | V |
| 3 | MQ3 #2, A3 | mq3_2_voltage_v | V |
| 4 | Gas BME688 | gas_resistance_ohm | Ω |
| 5 | Độ ẩm BME688 | humidity_pct | %RH |

Nhiệt độ và áp suất không nằm trong vector đầu vào của ba pipeline này. RH có tham gia model, do đó thay đổi độ ẩm có thể ảnh hưởng kết quả. Không được nói model hoàn toàn độc lập với điều kiện môi trường.

Gas phải dùng Ω từ raw, không dùng số kΩ đã đổi để hiển thị trên biểu đồ. Điện áp dùng trực tiếp, không nhân đôi. Không quy đổi TGS thành ppm/Rs trong pipeline này.

### 3.2 Cấu trúc lượt đo

Một thư mục lượt có `raw.csv` và `metadata.json`. Code kiểm:

- Schema `robonose.dataset.v1`, trạng thái COMPLETE, trial_id, session_id và started_at có dữ liệu.
- Đúng 60 dòng BASELINE và 120 dòng EXPOSURE.
- Trong từng pha chính, khoảng cách mono_s là 1 giây, sai số tối đa 0.1 giây; mono_s toàn lượt tăng nghiêm ngặt.
- Web tích hợp còn yêu cầu export_finalized trước khi dùng mẫu. COMPLETE chỉ là trạng thái quy trình, không tự đồng nghĩa chất lượng tốt.

WAIT không bị cộng thành EXPOSURE; RECOVERY không đi vào tensor. Thời gian WAIT có thể dài, nhưng Features36 chỉ xem cửa sổ sát exposure được mô tả ở mục 9.

### 3.3 Hợp đồng thiết bị

Manifest yêu cầu PWM80, 1Hz, map A0=TGS2602/A1=MQ3 #1/A2=MQ135 #2/A3=MQ3 #2, ADS LSB=0.0001875V/count, divider=1. BME profile S3: 300°C/100ms, oversampling T2/H2/P4, profile_id `s3_bringup_300_100_t2h2p4.v1`.

Đây là thông số **phải khớp dữ liệu**, không phải tham số mạng học được. Dữ liệu Pi/profile khác không tự trở thành tương thích chỉ vì có đủ tên cột.

## 4. Kiểm tra chất lượng chung trước model

### 4.1 Điều kiện từ chối

- Giá trị thiếu, NaN/Inf hoặc cờ hợp lệ không đủ trong hai pha chính.
- Status không OK; fresh/valid không hợp lệ. Gas còn cần gas_valid, heater_stable, new_data.
- Điện áp/gas không dương, RH ngoài 0–100%.
- Một trong năm kênh điện áp/gas hằng suốt EXPOSURE.
- Sai số dòng, timing, schema hoặc cấu hình thiết bị.

Không nội suy, fill 0, forward-fill hoặc xóa đỉnh để ép mẫu qua QC. Việc từ chối kênh hằng là chính sách QC hiện có, không phải bằng chứng mọi đường gần phẳng đều hỏng; “hằng tuyệt đối” khác “dao động nhỏ”.

### 4.2 Cảnh báo drift

QC kiểm 30 điểm cuối BASELINE và có thể kiểm đoạn sát EXPOSURE. Chỉ số drift cho năm kênh điện áp/gas:

```text
drift_pct = 100 × max(|slope| × 60, peak_to_peak) / median
```

Mốc cảnh báo là 5%. Các cảnh báo khác gồm nền thay đổi trước exposure hoặc dòng straddle thời điểm đổi pha. Settings hiện đặt baseline_warn=true: một số drift chỉ cảnh báo, không tự loại mẫu.

Các phép QC trong handoff_core phần lớn tương đương code legacy đã kiểm tra, nhưng **tensor cuối được tính lại theo từng model**. Việc gọi core.prepare_trial ở đầu không có nghĩa cả ba đang dùng tiền xử lý legacy làm biểu diễn cuối.

## 5. Ký hiệu và các phép chuẩn hóa dùng chung

Gọi B là ma trận BASELINE 6×60; E là EXPOSURE 6×120; b là vector nền 6; r là đáp ứng sau biến đổi; z là tensor đã chuẩn hóa đưa vào bước tiếp theo. Tính độc lập theo kênh.

### 5.1 Alignment

Mỗi cấu hình có ba vector sáu phần tử đã fit: source_median, gain_alignment, target_median.

```text
aligned[c,t] = (r[c,t] − source_median[c]) × gain_alignment[c] + target_median[c]
z[c,t] = float32((aligned[c,t] − center[c]) / scale[c])
```

Theo tài liệu, gain_alignment là tỷ số IQR để cân đáp ứng về thang tham chiếu; fit_scope ghi 9 lượt archive đến 10/11/2026. Không fit lại những giá trị này trên query hoặc tập ứng viên khi suy luận.

Center/scale cuối lấy từ model.json encoder chung. Tài liệu tích hợp cũ mô tả chúng là median/IQR. Những vector số này xác định ánh xạ mà mạng đã sử dụng; không thay bằng mean/std mới tùy ý.

Alignment là phép affine theo kênh, không phải chuẩn hóa từng mẫu thành phân bố có trung bình 0/phương sai 1. Ba pipeline có alignment khác nhau, dù dùng chung center/scale cuối.

### 5.2 Chuẩn hóa theo std của V4/Features36

Đặt L=B, riêng kênh gas dùng ln(B_gas). Tính std theo 60 điểm BASELINE với ddof=0:

```text
sigma[c] = sqrt(mean((L[c] − mean(L[c]))²))
denominator[c] = max(sigma[c], floor[c])
floor = [0.000375, 0.000375, 0.000375, 0.000375, 0.001, 0.05]
```

Floor bốn kênh đầu có đơn vị V; gas trong miền log; RH là điểm %RH. Floor tránh chia cho 0 hoặc độ dao động quá nhỏ. Nó không tự bảo đảm dữ liệu đã được hiệu chuẩn cảm biến.

## 6. ResCNN64 dùng chung của V3 và V4

### 6.1 Đây là encoder gì?

ResCNN64 là CNN một chiều có residual connection, biến chuỗi sáu kênh/120 điểm thành embedding 64 chiều. V3 và V4 dùng **cùng bộ weights** ở shared_rescnn64/model.pt, có SHA giống model ResCNN64 cũ của hệ thống.

“64” là số chiều embedding, không phải số cảm biến, số người hoặc số giây. Embedding là biểu diễn số học do mạng tạo ra; không thể mặc định gán từng chiều cho một hợp chất mùi hoặc danh tính cụ thể.

### 6.2 Kiến trúc theo source

| Khối | Thành phần | Shape với một mẫu |
| --- | --- | --- |
| Đầu vào | Tensor batch×channel×time | 1×6×120 |
| Stem | Conv1d 6→32, k7/s1/p3, không bias; GroupNorm8; GELU | 1×32×120 |
| Residual 1 | Conv32→32 k5/s1 + GN/GELU; Conv32→32 k5/s1 + GN; skip identity; GELU sau cộng | 1×32×120 |
| Residual 2 | Conv32→64 k5/s2; Conv64→64 k5/s1; GN/GELU; skip Conv1×1 stride2 | 1×64×60 |
| Residual 3 | Conv64→128 k3/s2; Conv128→128 k3/s1; GN/GELU; skip Conv1×1 stride2 | 1×128×30 |
| Pooling | Mean và max theo thời gian, nối theo kênh | 1×256 |
| Embedding head | Linear256→128; GELU; Dropout0.2; Linear128→64 | 1×64 |
| Chuẩn hóa | L2 normalize | 1×64, norm xấp xỉ 1 |

Các convolution trong residual không bias. GroupNorm có tám nhóm. Dropout có trong kiến trúc nhưng `.eval()` tắt nó khi suy luận; không phải mỗi lần đối sánh lại bỏ ngẫu nhiên 20% vector.

Classifier còn được nạp trong checkpoint: Linear64→9, không bias. Hàm forward có thể tạo logit bằng 12×cosine với trọng số classifier đã normalize. **Luồng đối sánh gọi encode(), không dùng classifier để ép query thành một trong chín tên và không gọi softmax để tạo xác suất.** Loss/optimizer train thực tế không suy ra đầy đủ chỉ từ hàm forward này.

### 6.3 Số tham số được kiểm trực tiếp

| Phần | Số phần tử tham số |
| --- | ---: |
| Feature extractor | 127232 |
| Embedding head | 41152 |
| Encoder dùng khi encode | **168384** |
| Classifier 9 nhãn, không tham gia compare | 576 |
| Tổng state weights mạng | **168960** |

Checkpoint còn có key gallery là tensor float32 **9×64**, không thuộc số weights mạng trên. Runtime TrialModel của bundle chỉ lấy base_state['weights'], không dùng gallery này để đối sánh query với ứng viên được chọn.

README nói kho tham chiếu/embedding người dùng không nằm trong gói: cần hiểu là không có raw/kho mẫu tham chiếu chi tiết đi kèm. Không nên diễn đạt thành “checkpoint hoàn toàn không chứa vector gallery”, vì đọc checkpoint thực tế cho thấy có tensor đó. Không đủ metadata để khẳng định chính xác cách tạo gallery; báo cáo không tự coi nó là các mẫu đăng ký trên web.

## 7. Model V3: một nhánh MLP + ResCNN64

### 7.1 Tiền xử lý V3

```text
b[c] = mean(B[c,30:60])
r[c,t] = ln(E[c,t]/b[c])  với c thuộc A0, A2, A3, gas
r[c,t] = E[c,t] − b[c]    với c thuộc A1, RH
```

V3 không chia theo std nền. Sau đó chạy alignment/scaler ở mục 5. Log tỷ số biểu diễn thay đổi tương đối; chẳng hạn tăng 10% cho ln(1.1)≈0.09531, không có đơn vị V. A1 và RH vẫn dùng chênh lệch theo đơn vị gốc trước alignment.

Đây là lựa chọn riêng của artifact, không phải kết luận vật lý rằng A0/A2/A3 luôn nên log còn A1 không nên log cho mọi dataset.

### 7.2 Context nền 36 chiều

Chia mỗi kênh BASELINE thành sáu đoạn 10 điểm, lấy mean từng đoạn. Gas dùng ln(B) trước khi lấy mean. Ghép theo kênh rồi theo đoạn:

```text
context[c,j] = mean(L[c,10j:10(j+1)]), j=0…5
context_flat.shape = [36]
```

RH và điện áp không log trong context này, kể cả A0/A2/A3 vốn dùng log ở nhánh đáp ứng exposure. Cần phân biệt hai phép xử lý.

### 7.3 MLP BaselineCorrector

Kiến trúc 36→16→12, Tanh ở tầng ẩn; 796 tham số network. Buffers gồm center36, scale36, time120; tổng 192 số buffer, không tính là 796 weights/bias được học.

Với context f và buffer μ_f/s_f:

```text
u = clamp((f − μ_f)/s_f, −4, 4)
h = tanh(W1u+b1)
a = 0.5 × tanh(W2h+b2)
o = a[0:6]; s = a[6:12]
tau = linspace(−1,1,120)
z_corrected[c,t] = z[c,t] + gain_corrector × (o[c] + s[c]×tau[t])
```

Options thực tế: gain_corrector=0.5, relative_context=false, sensor_limit mặc định 0. Không có sensor-gain học thêm trong những checkpoint này.

Chú ý có **hai hệ số 0.5 khác nhau**: một hệ số chặn đầu ra network, một gain_corrector nhân đường hiệu chỉnh. Với cấu hình hiện có, độ lớn hiệu chỉnh mỗi điểm được chặn tối đa 0.5 đơn vị tensor chuẩn hóa. Không nhầm gain_corrector với vector gain_alignment ở mục 5.

MLP không trực tiếp trả danh tính; nó tạo offset/slope điều chỉnh tín hiệu. Không có bằng chứng để nói mọi hiệu chỉnh đều là loại drift đúng về mặt vật lý.

### 7.4 Embedding và cosine

```text
v = L2Normalize(ResCNN64(z_corrected)), v có 64 phần tử
score(X,A) = dot(v_X,v_A)
```

Do vector đã L2 normalize, tích vô hướng là cosine; code clamp sai số số học về −1…1. Xếp hạng giảm dần. Cosine cao hơn không tự chứng minh cùng người nếu chưa có ngưỡng và đánh giá độc lập.

### 7.5 Điểm mạnh và giới hạn về cấu trúc

- Một lượt CNN/mẫu; ít nhánh hơn V4.
- Context nền cho phép hiệu chỉnh phụ thuộc trạng thái nền, không chỉ trừ một hằng số.
- Mean30 có thể bị ảnh hưởng bởi điểm bất thường; log yêu cầu giá trị dương.
- Không chia std nên độ dao động/scale giữa phiên được xử lý khác V4.
- Có thể nhạy với lệch phân bố môi trường, context hoặc cách thu; lợi ích thực tế phải đo, không suy chỉ từ kiến trúc.

**Metadata cần lưu ý:** checkpoint ghi `version='v3-smoothed-light3'`, trong khi parameters `/none` và source runtime không áp dụng lọc. Đây là thông tin nguồn cần xác nhận thêm, không phải bằng chứng V3 hiện đang lọc. Web giữ V3 theo runtime bàn giao; không tự đổi V3 vì tên checkpoint.

## 8. Model V4: ensemble ba nhánh dùng chung CNN

### 8.1 Tiền xử lý V4

```text
b[c] = median(B[c,0:60])
delta[c,t] = E[c,t] − b[c]       với A0…A3 và RH
delta[gas,t] = ln(E[gas,t]/b[gas])
r[c,t] = delta[c,t] / denominator[c]
```

Denominator dùng std/floor mục 5.2. Tiếp theo là alignment V4 và center/scale chung. Median60 khác mean30 của V3 ở cả thống kê và khoảng thời gian lấy nền.

### 8.2 Ba nhánh

| Nhánh | Đầu vào CNN | Trọng số điểm |
| --- | --- | ---: |
| Direct | z không qua corrector | 0.60 |
| Corrected | Corrector1(context,z) | 0.20 |
| Filtered | Corrector2(context,phi(z)) | 0.20 |

Hai corrector có cùng kiến trúc/options nhưng hai bộ weights riêng. Context vẫn tạo từ toàn BASELINE như V3. CNN chỉ có một bộ weights dùng lại cho cả ba nhánh; **V4 không lưu ba ResCNN được train độc lập**.

Mỗi nhánh cho vector đơn vị 64 chiều v0,v1,v2. Vector cuối:

```text
v_V4 = concat(sqrt(0.6)×v0, sqrt(0.2)×v1, sqrt(0.2)×v2)
```

Vì norm mỗi nhánh bằng 1 và tổng trọng số bằng 1, norm vector ghép bằng 1 trong sai số số học. Hai mẫu có:

```text
dot(v_X,v_A) = 0.6×cos(v0_X,v0_A)
             +0.2×cos(v1_X,v1_A)
             +0.2×cos(v2_X,v2_A)
```

Không lấy mean đều ba điểm; không cộng ba vector rồi normalize để thay phép nối. Vector cuối có 192 chiều.

### 8.3 V4 bàn giao và V4 trên web là hai cấu hình khác nhau

| Nội dung | CLI bàn giao | Web hiện tại |
| --- | --- | --- |
| Parameters source | V4/median60/std_base/none | Giữ nguyên file source |
| Metadata checkpoint | smoothing=light3 | Giữ nguyên checkpoint |
| phi(z) ở nhánh filtered | Chính z, không lọc | MA3 đệm lặp biên |
| Nhánh direct/corrected | Không lọc | Không lọc |
| Context | Không lọc | Không lọc |
| Phiên bản hiệu lực | /none | light3_ma3_replicate_filtered.v1 |

Theo phê duyệt người dùng, với t=0…119:

```text
phi(z)[c,t] = (z[c,max(t−1,0)] + z[c,t] + z[c,min(t+1,119)]) / 3
```

Ví dụ chuỗi [1,2,9] cho [4/3,4,20/3]. Biên được lặp lại, không pad zero, không làm ngắn chuỗi. Phép lọc diễn ra sau chuẩn hóa z và trước corrector2.

Tên light3 trong checkpoint không chứa kernel/cách pad/vị trí lọc gốc. Vì vậy cách MA3 này là **cấu hình được người dùng duyệt**, chưa chứng minh giống smoothing khi train. Benchmark V4 bàn giao ở mục 12 không được tự gán cho V4 MA3 trên web.

### 8.4 Số tham số và chi phí

- Hai corrector: 2×796=1592 tham số network; 2×192 buffer.
- Tham số tham gia encoder/corrector: 168384+1592=169976, dùng chung CNN.
- Tổng weights model nạp, kể classifier không dùng: 168960+1592=170552.
- Một mẫu chạy CNN ba lần; không đồng nghĩa chính xác chậm gấp ba trên mọi máy. Cold-start, CSV/QC và thư viện cũng ảnh hưởng thời gian.
- Ghép nhiều nhánh có thể bổ sung cách nhìn tín hiệu nhưng nhánh dùng chung encoder không độc lập hoàn toàn. Chưa có chứng cứ ensemble luôn tốt hơn V3 cho mọi nhóm dữ liệu.

## 9. Features36 + Euclid: đặc trưng thống kê

### 9.1 Chọn nền sát exposure

Đặt t0 là mono_s của dòng EXPOSURE đầu tiên. Lấy các dòng BASELINE/WAIT_EXPOSURE trong [t0−30,t0). Nếu có ít nhất 24 dòng, sáu kênh hợp lệ, và tất cả có air_path_commanded giống dòng exposure đầu tiên, dùng median của đoạn này.

Nếu không đủ điều kiện thì dùng median 30 điểm cuối BASELINE. Nhãn kết quả:

- `median_30_seconds_before_exposure`.
- `median_last_30_baseline_fallback`.

Nếu WAIT dài hai hoặc ba phút, pipeline không dùng toàn WAIT làm nền; chỉ cửa sổ 30 giây cuối trước exposure. Các mẫu khác nhau có thể chọn hai mốc nền khác nhau và cần ghi rõ.

### 9.2 WAIT đã có mùi trong thực tế hệ thống

Người dùng xác nhận thường đặt mẫu từ ít nhất một phút trước khi expose để đợi ổn định. Như vậy b_pre có thể phản ánh tín hiệu **đã có mùi**, không phải khí sạch.

Hệ đang giữ đúng lựa chọn này. Về toán học, các đặc trưng khi đó mô tả thay đổi EXPOSURE so với mức có thể đã chứa mùi. Nếu tín hiệu đã gần plateau, đáp ứng sau trừ nền có thể nhỏ. Đây là giải thích tác động của phép lấy nền, không phải kết luận model chắc chắn tốt/xấu trong trường hợp đó.

Cùng route theo lệnh không chứng minh khí sạch hoặc thời điểm mùi thực sự tới cảm biến; hệ không có đo lưu lượng/phản hồi vị trí van. Phải ghi thời điểm thao tác người đo và giữ protocol nhất quán khi đánh giá.

### 9.3 Chuẩn hóa và trích 36 đặc trưng

Biến đổi delta/log gas và chia std giống V4. **Std vẫn tính trên toàn 60 điểm BASELINE gốc**, không chuyển sang đoạn pre-exposure. Sau alignment/center/scale, thu z[6,120].

Mỗi kênh rút sáu số:

1. Quantile 0.5 của z[0:30].
2. Quantile 0.5 của z[30:60].
3. Quantile 0.5 của z[60:90].
4. Quantile 0.5 của z[90:120].
5. P90(z)−P10(z) trên toàn 120 điểm.
6. Slope trên tọa độ tau=linspace(−1,1,120): sum(z×tau)/sum(tau²).

Tau có mean0, nên công thức slope tương ứng bình phương tối thiểu theo trục đó. **Đây không phải slope đơn vị mỗi giây/phút**. Nếu đổi trục thời gian, giá trị slope/scaler sẽ khác.

Thứ tự ghép theo kênh; mỗi kênh đủ sáu thống kê, tổng 6×6=36. Dùng quantile 0.5 trong code, không tự thay bằng hàm median có quy tắc khác đối với cửa sổ chẵn.

### 9.4 Scaler và Euclid

Theo tài liệu, feature_center là median trên 68 lượt archive, feature_scale=max(IQR/1.349,0.05). Khi suy luận chỉ đọc 36 center và 36 scale đã lưu:

```text
f_norm[j] = (f_raw[j] − feature_center[j])/feature_scale[j]
d(X,A) = sqrt(sum((f_norm_X[j] − f_norm_A[j])²))
score(X,A) = −d(X,A)
```

Không chuẩn L2 sau bước này. d thuộc [0,+∞), không bị giới hạn ở 1. Ví dụ d=2 gần hơn d=10; score tương ứng −2 cao hơn −10. Không thể so d=2 với cosine0.8 để kết luận model nào tốt hơn.

### 9.5 Đặc điểm và giới hạn

- Có thể giải thích từng đặc trưng/cửa sổ; không có weights CNN/MLP tham gia vector.
- Vẫn có các tham số fit: alignment, center/scale chung, feature scaler. Không phải phương pháp “không học/tham số gì cả”.
- Tóm tắt thống kê làm mất một phần chi tiết của chuỗi. Hai dạng tín hiệu khác nhau vẫn có thể có 36 thống kê gần nhau.
- Nhạy với cách lấy nền và scale đặc trưng. Không có cơ sở để nói Euclid mặc nhiên kém/tốt hơn CNN cho mọi phiên.
- Code bàn giao vẫn cần Torch cho quantile/tensor/metric; thiếu Torch thì không chạy được chỉ vì không có CNN.

## 10. Sơ đồ luồng toàn bộ

```mermaid
flowchart TB
    RAW[raw.csv + metadata.json] --> QC[QC, schema, profile, 60 baseline + 120 exposure]
    QC --> P3[V3: mean30, log/delta, alignment, scaler]
    QC --> P4[V4: median60, delta/log, std, alignment, scaler]
    QC --> PF[Features36: pre30/fallback, delta/log, std, alignment, scaler]
    QC --> CT[Context36 từ BASELINE]
    CT --> M3[Corrector V3]
    P3 --> M3 --> C3[CNN chung: vector64]
    P4 --> D[CNN trực tiếp]
    P4 --> M1[Corrector1 rồi CNN]
    P4 --> SM[Web: MA3 nhánh filtered]
    CT --> M1
    CT --> M2[Corrector2 rồi CNN]
    SM --> M2
    D --> CAT[Nối vector theo sqrt trọng số: 192]
    M1 --> CAT
    M2 --> CAT
    PF --> F36[36 thống kê và scaler đặc trưng]
    C3 --> COS[Cosine với ứng viên cùng pipeline]
    CAT --> COS
    F36 --> EU[Euclid với ứng viên cùng pipeline]
```

Sơ đồ trên thể hiện V4 **đang dùng trên web**, khác sơ đồ bundle ở bước lọc. [Sơ đồ PNG gốc của bộ bàn giao](../BAN_GIAO_ROBONOSE_3_MODELS/SO_DO_PIPELINE.png) mô tả phiên bản không lọc.

## 11. Thông tin fit/train có thể xác nhận

### 11.1 Alignment và scaler mới

| Thành phần | Thông tin có trong gói |
| --- | --- |
| Alignment ba pipeline | 9 lượt archive tháng11, ngày cuối 10/11/2026 |
| Feature scaler36 | 68 lượt archive tháng11 |
| Corrector V3 | Weights, context buffers, architecture/options; không có đầy đủ log train |
| Corrector corrected/filtered V4 | Hai bộ weights/buffers, options, fusion, smoothing tag |

Không có đầy đủ ID raw của 9/68 lượt để tự chứng minh overlap/split. Không mặc định chúng là các tập độc lập hoặc không có giao nhau với benchmark.

### 11.2 Encoder chung và báo cáo cũ

Do weights/settings encoder chung giống byte model cũ, có thể đối chiếu report.json cũ làm thông tin nguồn encoder: mode=full_fit, 77 lượt train của 9 nhãn, 40 epochs, seed 42, test_groups rỗng, heldout_top1=null và threshold=null. Các ngày train ghi 06/07/09/10/16/17/18 tháng11/2026.

| Nhãn trong model cũ | Lượt train ghi trong report |
| --- | ---: |
| Dương | 13 |
| Phúc | 6 |
| Tài | 14 |
| chau | 7 |
| lam | 5 |
| son | 10 |
| tan | 12 |
| toan | 5 |
| tuan | 5 |
| Tổng | 77 |

Đó là thông tin encoder chung, **không phải bằng chứng các corrector V3/V4 cũng train 40 epochs với cùng split/seed**. Tên chín nhãn không giới hạn danh sách ứng viên web vào chín người đó; web encode các mẫu được chọn, nhưng khả năng tổng quát hóa sang người/phiên mới cần kiểm chứng.

### 11.3 Thông tin chưa thể khẳng định

Gói chưa cung cấp đủ loss, optimizer, learning rate, lịch train/early stopping của corrector, danh sách raw/split chi tiết, quy trình chọn checkpoint, công thức light3 gốc hoặc dữ liệu benchmark để tự tái lập toàn bộ. Không suy những phần đó từ tên file hoặc kiến trúc.

## 12. Benchmark được ghi trong bàn giao

**Nguồn số đếm: README của bundle; phần trăm dưới đây chỉ là phép chia lại số đếm, không phải đánh giá mới.** Tiêu chí “đúng”/giao thức gallery của từng nhóm chưa được mô tả đủ để quy tất cả thành cùng một bài toán xác minh sinh trắc học.

| Nhóm | V3 | V4 trong bàn giao | Features36 |
| --- | --- | --- | --- |
| Tháng11 archive | 17/24 ≈70.83% | 9/24=37.50% | 2/24≈8.33% |
| Tháng11 hardware | 9/13≈69.23% | 5/13≈38.46% | 4/13≈30.77% |
| Tháng12 khác phiên | 5/18≈27.78% | 7/18≈38.89% | 8/18≈44.44% |
| Tháng12 nhóm gọi là xác minh | 1/4=25% | 3/4=75% | 2/4=50% |

README ghi V3 đứng đầu điểm tổng **52.5%**. Công thức tổng hợp/trọng số chưa có đủ trong gói. Cộng cơ học các số đếm V3 ở bốn hàng cho 32/59≈54.24%, không bằng52.5%; phép kiểm này chỉ cho thấy chưa thể tái lập công thức tổng hợp, **không chứng minh59 mẫu độc lập hoặc tạo ra accuracy tổng mới**.

### Cách diễn giải đúng

- V3 có kết quả ghi nhận tốt hơn ở hai nhóm tháng11; Features36 tốt hơn trong số đếm nhóm khác phiên tháng12; V4 tốt hơn trong nhóm4 lượt gọi là xác minh.
- Mẫu số4 rất nhỏ. Không dùng3/4 để tuyên bố hệ có độ tin cậy75% cho mọi người/phiên.
- Các lượt tháng12 ngày1–4 đã được dùng để lựa chọn/so cấu hình, chưa phải test cuối trên phiên mới chưa từng xem.
- Chưa có threshold, nên không thể suy FAR/FRR/EER hoặc khả năng từ chối người lạ từ bảng này.
- Benchmark V4 của bundle không tự chuyển sang V4 MA3 trên web. Cấu hình lọc mới cần đo lại.
- Chưa có bằng chứng một model luôn tốt nhất. Kết quả khác nhau theo phiên có thể phản ánh domain shift, cách thu/nền/environment; nguyên nhân cụ thể cần thí nghiệm, không kết luận từ bảng đơn lẻ.

## 13. Đối sánh mẫu, nhận diện và xác minh khác nhau thế nào?

- **Đối sánh:** tính score X với các mẫu A/B/C, xếp hạng. Đây là chức năng đang triển khai rõ nhất.
- **Nhận diện1:N:** ánh xạ các mẫu ứng viên sang danh tính và tìm người gần nhất. Muốn kết luận người lạ cần cơ chế/ngưỡng đã đánh giá.
- **Xác minh1:1:** kiểm giả thuyết X thuộc một người đã chọn. Muốn trả chấp nhận/từ chối cần threshold, protocol và kiểm lỗi riêng.

Điểm cao nhất trong một tập vẫn có thể là người khác nếu toàn bộ tập không chứa người thật. Không có tên đúng trong gallery thì model xếp hạng vẫn phải có ứng viên đứng đầu; điều đó không tự làm ứng viên thành danh tính đúng.

X không được là chính bản ghi ứng viên hoặc bản sao raw. Hai lần đo khác nhau của cùng người mới là phép đối sánh có ý nghĩa để khảo sát lặp lại. Dùng chính raw đã đăng ký làm query sẽ tạo self-match hoặc bị backend từ chối.

## 14. Khác biệt với model ResCNN64 cũ

Model cũ lấy median30 cuối BASELINE, delta cho bốn điện áp/RH, log gas, center/scale chung, rồi encode64; không có corrector mới.

- V3 khác cả mean/log một số kênh/alignment và MLP, dù dùng chung CNN.
- V4 khác median60, std/floor/alignment, hai corrector và cách ghép ba nhánh; web thêm MA3 có version riêng.
- Features36 không dùng CNN tạo vector, thay bằng thống kê/scaler/Euclid và pre-exposure baseline.

Vì vậy không dùng embedding/cache legacy 64 thay vector V3, kể cả khi cùng số chiều64. Không cắt vector V4 thành64 rồi coi tương đương. Không lấy cùng encoder hash làm căn cứ rằng cả ba pipeline giống nhau.

## 15. Tình trạng tích hợp và kiểm chứng trên hệ hiện tại

Web dev có bốn lựa chọn gồm model cũ. Các model mới chạy qua worker riêng, không sở hữu Serial, weights/source bundle giữ nguyên. Registry ghim nguồn/parameters/weights; job giữ model_key, metric, fingerprint, raw hash, baseline_reference và cảnh báo.

Đã có kiểm thử phần mềm bằng fixture tổng hợp:

- V3/Features36 khớp score/thứ tự với CLI bàn giao, dung sai rtol=1e-6/atol=1e-7.
- V4 kiểm kernel/biên/chỉ nhánh filtered bằng phép tính NumPy độc lập và chạy model thật ra vector 192 hợp lệ.
- Cả bốn đã chạy qua trình duyệt; Euclid và cosine có renderer khác nhau; identity predictor không bị đổi theo dropdown.
- Raw/metadata fixture bất biến, có kiểm malformed/fallback/duplicate, worker timeout và hash.

Những kiểm thử này chứng minh đường tích hợp hoạt động trong điều kiện thử, không thay thế accuracy mùi thật. Xem [báo cáo triển khai](DEV_FOUR_MODELS_REPORT.md) để có lệnh, số test và ảnh. Lượt lập báo cáo hiện tại chỉ đọc lại source/checkpoint, không chạy đo hoặc benchmark accuracy mới.

## 16. Đề xuất đánh giá khoa học tiếp theo

Đây là phương án đánh giá, không phải kết quả đã có:

1. Cố định phiên bản pipeline, kernel MA3, profile, timing và cách đặt mẫu trong WAIT; ghi thời điểm thao tác và điều kiện môi trường.
2. Thu nhiều lượt/người và nhiều phiên/ngày mới. Tách reference/query theo lượt; đánh giá riêng cùng phiên và khác phiên.
3. Cho cùng query/candidate gallery qua cả ba model. Giữ cùng số lượng/thành phần ứng viên để so công bằng.
4. Ghi Top1/Topk cho bài toán xếp hạng danh tính; phân bố điểm cùng người/khác người, theo từng phiên. Nếu mỗi người có nhiều reference, phải chốt cách gộp và ghi version.
5. Nếu muốn xác minh đúng/sai, có calibration split riêng để chọn ngưỡng và test cuối độc lập. Đưa cả người không có trong gallery vào đánh giá người lạ; không tự dùng một threshold cho mọi model/task.
6. Tách kết quả V4 bundle-không-lọc với V4 web-MA3. Không gộp score/các bảng accuracy hai phiên bản.
7. Phân tích theo baseline_reference/fallback, WAIT có mùi, QC/drift và profile; không xóa mẫu khó chỉ để tăng điểm.
8. Đo latency/CPU/RAM trên máy thực, tách cold-start và suy luận. Không dùng số nhánh CNN để thay benchmark thời gian.

Báo cáo không đề xuất ngưỡng số, không train/hiệu chuẩn mới và không tự thay một model làm mặc định vì chưa có đánh giá độc lập đủ mạnh.

## 17. Tài liệu và nguồn đối chiếu

| Nguồn | Thông tin hỗ trợ |
| --- | --- |
| [README bundle](../BAN_GIAO_ROBONOSE_3_MODELS/README.md) | Tổng quan/benchmark/môi trường/cách chạy |
| [Tiền xử lý và sơ đồ](../BAN_GIAO_ROBONOSE_3_MODELS/TIEN_XU_LY_VA_SO_DO.md) | Công thức, fit scope, mảng trung gian |
| [preprocess.py](../BAN_GIAO_ROBONOSE_3_MODELS/preprocess.py) | Baseline/std/alignment/context/feature scaler thực thi |
| [predict.py](../BAN_GIAO_ROBONOSE_3_MODELS/predict.py) | Nạp model, ensemble, metric, ranking CLI |
| [handoff_core/core.py](../BAN_GIAO_ROBONOSE_3_MODELS/handoff_core/core.py) | QC, CNN, Corrector, features36 |
| [handoff_core/signals.py](../BAN_GIAO_ROBONOSE_3_MODELS/handoff_core/signals.py) | Validity/flag/kênh |
| [V3 parameters](../BAN_GIAO_ROBONOSE_3_MODELS/01_V3/parameters.json) | Alignment/configuration/hash/options nguồn |
| [V4 parameters](../BAN_GIAO_ROBONOSE_3_MODELS/02_V4/parameters.json) | Alignment/configuration nguồn |
| [Features36 parameters](../BAN_GIAO_ROBONOSE_3_MODELS/03_Features36_Euclid/parameters.json) | Alignment và 72 số scaler đặc trưng |
| [Settings encoder](../BAN_GIAO_ROBONOSE_3_MODELS/shared_rescnn64/model.json) | Thứ tự kênh/center/scale/labels |
| [Manifest encoder](../BAN_GIAO_ROBONOSE_3_MODELS/shared_rescnn64/bundle_artifact.json) | Compatibility và checksum |
| [Báo cáo encoder cũ](../models/rescnn64/20261119_053351_6b8717/report.json) | Full-fit/train scope của encoder cùng hash |
| [Adapter web](../robonose_s3/comparison_worker.py) | MA3 được duyệt và đường suy luận hiện tại |
| [Cấu hình web](../configs/dev_comparison_models.json) | Phiên bản lọc/worker/limits đang chọn |

## 18. Những điều có thể và chưa thể kết luận

**Đã xác nhận từ source/artifact:** kiến trúc, shapes, số tham số, công thức preprocessing, metric, hash, metadata/version và hành vi V4 đang chạy trên web.

**Theo tài liệu bàn giao nhưng chưa tái lập độc lập:** dữ liệu9/68 lượt dùng fit scaler/alignment, ý nghĩa điểm tổng52.5%, số đếm benchmark và quy trình train corrector.

**Chưa có căn cứ:** một model tốt nhất cho mọi phiên, accuracy thực tế của V4-MA3, ngưỡng xác nhận/Unknown, công thức light3 gốc, FAR/FRR/EER hoặc khả năng nhận diện ổn định mọi người mới.

Các phụ lục dưới đây liệt kê tham số số học và định danh artifact để tra cứu. Số trình bày được làm tròn cho dễ đọc; suy luận phải tiếp tục dùng JSON/checkpoint gốc, không chép ngược các số làm tròn từ báo cáo.

## Phụ lục A. Center/scale chung (6 kênh)

| Channel | Center | Scale |
| --- | ---: | ---: |
| tgs2602_voltage_v | 0.002062499989 | 0.002343749977 |
| mq3_1_voltage_v | 0.001500000013 | 0.004124999919 |
| mq135_2_voltage_v | 0.0005624999758 | 0.001124999952 |
| mq3_2_voltage_v | 0.008156250231 | 0.01298437483 |
| gas_resistance_ohm | -0.0144673828 | 0.03074663831 |
| humidity_pct | 0.2083587646 | 0.5513305664 |

## Phụ lục B. Alignment của từng pipeline

| Pipeline | Channel | source_median | gain | target_median |
| --- | --- | ---: | ---: | ---: |
| V3 | tgs2602_voltage_v | 0.04068748648 | 0.1559249195 | 0.0061875 |
| V3 | mq3_1_voltage_v | 0.00415625 | 0.9944751381 | 0.004125 |
| V3 | mq135_2_voltage_v | 0.003758176197 | 0.2949434072 | 0.001125 |
| V3 | mq3_2_voltage_v | 0.01849561014 | 0.6547712914 | 0.012421875 |
| V3 | gas_resistance_ohm | -0.05632163342 | 1.002096704 | -0.05611194245 |
| V3 | humidity_pct | 0.1955705007 | 1.00307734 | 0.1915435793 |
| V4 | tgs2602_voltage_v | 15 | 0.0003733727674 | 0.0061875 |
| V4 | mq3_1_voltage_v | 9.950590839 | 0.0005270716953 | 0.004125 |
| V4 | mq135_2_voltage_v | 3 | 0.000375 | 0.001125 |
| V4 | mq3_2_voltage_v | 6.224304169 | 0.001376024715 | 0.012421875 |
| V4 | gas_resistance_ohm | -18.59416624 | 0.00255883524 | -0.05611194245 |
| V4 | humidity_pct | 2.220487735 | 0.06699341406 | 0.1915435793 |
| Features36 | tgs2602_voltage_v | 1.5 | 0.0013875 | 0.0061875 |
| Features36 | mq3_1_voltage_v | 1 | 0.002033204268 | 0.004125 |
| Features36 | mq135_2_voltage_v | 0.5 | 0.0003125 | 0.001125 |
| Features36 | mq3_2_voltage_v | 0.5796380256 | 0.004518481852 | 0.012421875 |
| Features36 | gas_resistance_ohm | -2.837728759 | 0.01087097733 | -0.05611194245 |
| Features36 | humidity_pct | -0.7823549364 | 0.07251293561 | 0.1915435793 |

## Phụ lục C. Scaler 36 đặc trưng

Chỉ số bắt đầu từ 0; window1–4 tương ứng bốn đoạn 30 điểm liên tiếp. Các giá trị ở đây là scaler sau trích đặc trưng, khác scaler 6 kênh ở phụ lục A.

| Index | Channel | Feature | Center | Scale |
| ---: | --- | --- | ---: | ---: |
| 0 | tgs2602_voltage_v | window1_quantile0.5 | 0.94599998 | 0.6582654119 |
| 1 | tgs2602_voltage_v | window2_quantile0.5 | 1.167999983 | 0.7954039574 |
| 2 | tgs2602_voltage_v | window3_quantile0.5 | 1.167999983 | 1.003561616 |
| 3 | tgs2602_voltage_v | window4_quantile0.5 | 1.167999983 | 0.9886251688 |
| 4 | tgs2602_voltage_v | P90-P10 | 1.184000015 | 0.8776872158 |
| 5 | tgs2602_voltage_v | slope_tau | 0.2978346944 | 0.5727404356 |
| 6 | mq3_1_voltage_v | window1_quantile0.5 | 0.1882693321 | 0.5063918829 |
| 7 | mq3_1_voltage_v | window2_quantile0.5 | 0.1434656233 | 0.8467582464 |
| 8 | mq3_1_voltage_v | window3_quantile0.5 | 0.1284978688 | 1.295413136 |
| 9 | mq3_1_voltage_v | window4_quantile0.5 | 0.1562524587 | 1.583323121 |
| 10 | mq3_1_voltage_v | P90-P10 | 1.478693962 | 0.9886408448 |
| 11 | mq3_1_voltage_v | slope_tau | -0.04014288634 | 0.8354776502 |
| 12 | mq135_2_voltage_v | window1_quantile0.5 | 0.3611111343 | 0.2702619433 |
| 13 | mq135_2_voltage_v | window2_quantile0.5 | 0.2222222537 | 0.3217404187 |
| 14 | mq135_2_voltage_v | window3_quantile0.5 | 0.2222222537 | 0.2831315398 |
| 15 | mq135_2_voltage_v | window4_quantile0.5 | 0.2222222537 | 0.3346100152 |
| 16 | mq135_2_voltage_v | P90-P10 | 0.5694440603 | 0.3114446104 |
| 17 | mq135_2_voltage_v | slope_tau | -0.05754992366 | 0.2045364827 |
| 18 | mq3_2_voltage_v | window1_quantile0.5 | 0.06048411131 | 1.09715414 |
| 19 | mq3_2_voltage_v | window2_quantile0.5 | -0.06854015589 | 1.521909952 |
| 20 | mq3_2_voltage_v | window3_quantile0.5 | 0.3155234456 | 1.673267603 |
| 21 | mq3_2_voltage_v | window4_quantile0.5 | 0.1363869607 | 2.485018253 |
| 22 | mq3_2_voltage_v | P90-P10 | 2.19135046 | 2.018609047 |
| 23 | mq3_2_voltage_v | slope_tau | -0.01953965798 | 1.147992492 |
| 24 | gas_resistance_ohm | window1_quantile0.5 | -0.4308591485 | 0.6341273785 |
| 25 | gas_resistance_ohm | window2_quantile0.5 | -0.156730935 | 0.82213974 |
| 26 | gas_resistance_ohm | window3_quantile0.5 | -0.2494945675 | 0.9744383097 |
| 27 | gas_resistance_ohm | window4_quantile0.5 | -0.3736881614 | 1.230234742 |
| 28 | gas_resistance_ohm | P90-P10 | 1.462078094 | 1.061271787 |
| 29 | gas_resistance_ohm | slope_tau | -0.02237079665 | 0.6602351665 |
| 30 | humidity_pct | window1_quantile0.5 | 0.0311722625 | 0.3505900204 |
| 31 | humidity_pct | window2_quantile0.5 | -0.1504837871 | 0.4907804132 |
| 32 | humidity_pct | window3_quantile0.5 | -0.2070304751 | 0.5846131444 |
| 33 | humidity_pct | window4_quantile0.5 | -0.1989845783 | 0.7712432146 |
| 34 | humidity_pct | P90-P10 | 0.8961666822 | 0.391584307 |
| 35 | humidity_pct | slope_tau | -0.1748989075 | 0.3520400822 |

## Phụ lục D. Danh mục artifact và SHA-256

Hash được tính trực tiếp trên byte file khi lập báo cáo. Thay newline/encoding cũng làm hash thay đổi; không dùng bảng này để tự sửa artifact.

| File trong bundle | Bytes | SHA-256 |
| --- | ---: | --- |
| 01_V3/identity_corrector.pt | 7584 | `0f85f09bfdbdef47947bd1b59c16e6437ade6ab7efcf6a642b605371c43c6ac9` |
| 01_V3/parameters.json | 909 | `0a6068a515f97a82803a173162877283e0316daa848737d1138af930df5235be` |
| 02_V4/identity_ensemble.pt | 13505 | `a5ef8daf128044452a07a2d351b00411ce22586414d8e23f471b2557123031a8` |
| 02_V4/parameters.json | 908 | `968ea4e677fcc46f6fca338000dad84dea012cf1e27bbbebca2b9dd82d33c499` |
| 03_Features36_Euclid/parameters.json | 2701 | `d157a102fcbe27526daf2deba76d8422574c96049c1b51a33986d89fd1dbffa8` |
| handoff_core/__init__.py | 56 | `34b26202f39f28764f849a2cff83fb72fed142b05bdf909639a1976617283bf1` |
| handoff_core/core.py | 11150 | `b6714e1b49132fd6ae79999995abbdb560fe0c91ae9d228f106ee2743bf527b0` |
| handoff_core/signals.py | 2389 | `af6d43ff9092fa294f478150c91f83a5143008ea1247f89a1f49ca8735a252a7` |
| predict.py | 5242 | `ff807690929ab96caf54bd836ad50f3948f4fa05e3226602341127b9fb398d06` |
| preprocess.py | 6764 | `baa4295e97d215c0dc3f240aea32bd5626759935561c0f1c958be35faafc9cad` |
| README.md | 4931 | `ee7071b0328fc109152edf812d35932197c8e8f8fdd57a6fde8407040165f896` |
| requirements.txt | 29 | `a852d6a6bc6e644739e011264e2c9b8c39f0e13173dafd2fda726f4971546ed8` |
| shared_rescnn64/bundle_artifact.json | 724 | `c062d5495abbd89d3443ca4d0b86cbc813eb005d0b74c2f4db067860a7c30449` |
| shared_rescnn64/model.json | 745 | `d5674a73901b1662f8e19cc9fb8c227d74153625966daae9146dc5f1a78ed064` |
| shared_rescnn64/model.pt | 686598 | `50e0d6ee1c2a3edd3c0b1f2cd794e83adffe6202395789190d7bb5a3c3d2ea4a` |
| SO_DO_PIPELINE.png | 251899 | `9f750b20803de0ff9ce09c414477ff3ab18f464f02e116d12e92a88ff616c6d7` |
| TIEN_XU_LY_VA_SO_DO.md | 11199 | `9d5013afd029099ea0cacdb36e4c0b9f4c6dd112fe6cf9db8e8edc5421b70882` |
