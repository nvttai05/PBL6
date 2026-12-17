# Phân tích ba gói mới và hướng phân biệt người lạ

Ngày17/12/2026, Asia/Saigon. Chỉ đọc source/artifact và kiểm chạy offline; **chưa cài dependency, train, sửa gói hoặc tích hợp web**. Không mở COM. Các kết luận benchmark bên dưới lấy từ tài liệu/artifact bàn giao; không coi là nghiệm thu accuracy mới.

## 1. Kết luận chính

Ba thư mục chứa ba nhóm giải pháp khác nhau:

| Gói | Nội dung chính | Có kết luận người lạ sẵn chưa? |
| --- | --- | --- |
| BAN_GIAO_ROBONOSE_DSRM | D1, D3, F2: so tín hiệu Response720 bằng khoảng cách RMS, khác nhau ở mốc nền | **Chưa**. `decision=null`, `RESEARCH_ONLY_UNCALIBRATED` |
| ROBONOSE_FIXED_PAIRWISE | V3/V4/Features36 + Fixed Z-score, trọng số8/66/26, từng cặp độc lập | **Chưa**. Trả điểm cặp, không có threshold hay bộ quyết định người lạ |
| robonose_coffee_top3 | Ba bộ phân loại cà phê V6A/V5/V4, có quyết định và vùng chưa chắc | **Không làm nhiệm vụ danh tính**. Không cà phê không có nghĩa người quen/người lạ |

Điểm tiến bộ cho mục tiêu mới là DSRM và Fixed Pairwise có thang điểm cặp cố định: thêm người vào gallery không đổi điểm của một cặp giữ nguyên dữ liệu. Tuy nhiên ứng viên đứng đầu vẫn có thể đổi vì có người mới gần hơn. Số người tăng cũng làm cơ hội nhận nhầm tăng; điểm cố định không tự giải quyết hiệu chuẩn quyết định trên cả gallery.

Gallery Z+BME đang dùng chỉ xếp hạng người giống nhất và chuẩn hóa theo gallery hiện hành. Không nên dùng ngưỡng tùy ý trên điểm Gallery Z hiện tại để tuyên bố người lạ.

## 2. DSRM: ba bộ so khớp tín hiệu

### Có gì trong gói?

- README, CLI `run.py`, thư viện `dsrm/preprocessing.py` và `dsrm/__init__.py`.
- Ba file cấu hình model `models/D1.json`, `D3.json`, `F2.json`.
- `artifacts/response720.json`: sáu scale cố định từ68 mẫu archive; `benchmark.json`: số liệu nghiên cứu và đối chiếu.
- Demo14 lượt: A/B/C làm đăng ký,11 query; `expected_scores.csv` đối chiếu99 điểm cặp của ba phương pháp.

Đây là các bộ so khớp xác định bằng công thức và scale đã khóa, không phải ba CNN mới. Tên DSRM không được mở rộng thành một tên tiếng Anh suy đoán vì gói không định nghĩa rõ tên đầy đủ.

### Tiền xử lý và điểm

Sáu kênh: A0 TGS2602, A1 MQ3 #1, A2 MQ135 #2, A3 MQ3 #2, BME gas và RH. Chỉ gas chuyển `ln(Ω)` **trước** tính mốc nền; điện áp và RH giữ tuyến tính.

| Phương pháp | Mốc nền mỗi kênh |
| --- | --- |
| D1 | Mean30: trung bình30 điểm BASELINE cuối |
| D3 | Pre30: trung vị30 điểm ngay trước EXPOSURE, từ BASELINE/WAIT_EXPOSURE; nếu không đạt thì median30 BASELINE và ghi lý do fallback |
| F2 | Trung điểm của hai mốc D1 và D3, tính trước khi tạo vector |

Mỗi lượt thành6×120=720 giá trị: `R=(tín hiệu exposure − mốc nền)/scale_cố_định`. Không CNN, PCA, smoothing hoặc chỉnh sửa đỉnh. Không đưa nhiệt độ/áp suất/recovery vào vector. RH có tham gia.

Điểm một cặp:

`s(q,r) = −sqrt(mean((R_q − R_r)^2))`

Điểm cao hơn/gần0 hơn là gần hơn; không phải xác suất hoặc phần trăm. F2 là kết hợp mốc nền, không phải trung bình điểm D1 và D3.

QC yêu cầu đủ60 BASELINE và120 EXPOSURE, cadence1Hz±0,1s, các cờ sensor hợp lệ, đường SAMPLE, điện áp/gas dương và RH trong0–100. Pre30 cần đủ30 điểm hợp lệ, sát exposure; strict hơn rule near của một số bundle cũ. Do đó không được thay preprocessing cũ vào rồi giữ tên DSRM. Tình huống đã đặt mẫu trong WAIT là đúng dữ liệu được pipeline đọc; không được gọi mốc này là không khí sạch.

Source hiện kiểm COMPLETE/schema/UUID/hash nếu metadata cung cấp, nhưng không kiểm `export_finalized`, mode và toàn bộ profile/PWM như boundary Product. Khi tích hợp phải giữ thêm kiểm export/quyền/hash/profile ở adapter của hệ thống, không mặc định CLI đã kiểm đủ.

API hiện **bắt buộc đúng ba slot A/B/C**, một reference mỗi slot; query và ba reference phải khác UUID/hash. Không thể đưa gallery tùy số người vào nguyên API này mà không viết adapter mở rộng và kiểm tương đương. A/B/C phải ánh xạ person_id, không suy danh tính từ tên folder.

### Benchmark liên quan người lạ

| Chỉ số khác phiên | D1 | D3 | F2 |
| --- | ---: | ---: | ---: |
| Top1 đúng | 9/20 | 11/20 | 12/20 |
| Pair AUC | 0,7031 | 0,6953 | 0,7813 |
| Gallery AUROC | 0,5371 | 0,6794 | 0,6460 |
| OSCR AUC | 0,2310 | 0,3950 | 0,3780 |
| Người quen nhận đúng ở FPIR≤10% | 0/20 | 0/20 | 0/20 |

Pair AUC đo phân biệt cặp cùng/khác người; Gallery AUROC đo tách query quen/lạ theo điểm trên gallery; OSCR đánh giá đồng thời nhận đúng danh tính quen và từ chối người ngoài gallery. Chúng không phải các cách viết khác của accuracy.

D3 tốt nhất trong ba cấu hình về OSCR và Gallery AUROC khác phiên; F2 tốt nhất về Top1 và Pair AUC. Chưa có một phương pháp thắng mọi tiêu chí.

Quan trọng:20 tình huống quen khác phiên chỉ từ **hai raw query của một người**, còn200 tình huống lạ từ11 query, không phải200 người độc lập. Demo có4 query quen và7 query ngoài gallery; bảy query ngoài gallery đều của một người. F2 demo Top1=4/4 chỉ nói xếp đúng bốn query quen, không chứng minh từ chối được người lạ. Tại mốc không nhận nhầm7 query lạ demo, F2/D1 chỉ còn nhận đúng2/4 query quen.

Vì thế gói cố ý giữ `decision=null`. Không được đổi null thành KNOWN/UNKNOWN bằng một threshold tự chọn rồi gọi là đã kiểm chứng.

## 3. Fixed Pairwise: ba model nền và chuẩn hóa khóa

### Có gì mới so với gói trước?

- `compare_pairs.py`: nhận query/reference và một hoặc nhiều candidate, output theo **thứ tự đầu vào**, không phải ranking có sẵn.
- `model/fixed_z_pairwise.pt`: schema1, front/scaler, hash model nền, archive manifest, preset và thống kê Fixed Z.
- `_engine`: encoder ResCNN64, corrector V3/V4, feature/benchmark modules và `scripts/compare_ensemble_trials.py` — những source quan trọng trước đây còn thiếu ở gói wrapper mới nay đã có trong thư mục này.
- `requirements.txt`, `SHA256SUMS.json` cho46 file. Không có demo/raw hoặc báo cáo benchmark open-set đi kèm.

Sự xuất hiện của source có thể giúp nghiên cứu lại các pipeline trước đây bị khóa, nhưng chưa đủ để tự mở tất cả learned head: cần kiểm từng checkpoint/front/schema và test parity riêng. Ngoài phạm vi phân tích lần này.

### Công thức thực đọc được

Điểm thành phần là V3 cosine, V4 fusion cosine và Features36 negative Euclidean. Front khác nhau theo nhánh: V3 mean30/log_a023; V4 median60/std_base; Features36 pre30/std_base, alignment/scaler lấy từ checkpoint. Context baseline được chuyển log ở gas. V4 trong `FusionInputs.matrices` **không lọc**, không gọi MA3 dù `_engine` có module smoothing phục vụ đường code khác.

Chuẩn hóa khóa trong checkpoint:

- Mean: `[0.07405074865530448, 0.18435337108213481, -11.830222425021418]`.
- Std: `[0.2883000818826442, 0.3288047988131934, 4.674226207832313]`.
- `S = 0.08×Z_V3 + 0.66×Z_V4 + 0.26×Z_F36`.

Tên preset nội bộ là `fixed_bme`, nhưng đường thực thi **compare_fixed_pairs không gọi rule nâng hạng BME theo gallery**: chỉ chuẩn bị hai lượt, tính ba score và fixed fusion. Không đánh đồng với Fixed Z+BME thử nghiệm hiện có trên dev.

Gói trả `SCORED`/`UNAVAILABLE`, `pairs`, thành phần và lý do candidate bị bỏ; không có decision người lạ, threshold hay xác suất. Từng cặp cần phân tích thêm để đánh giá open-set trên dữ liệu mới. Thống kê chuẩn hóa điểm trong checkpoint không phải ngưỡng chấp nhận danh tính.

### Kiểm chạy trên dữ liệu hiện có, chỉ đọc

Query `Tai_xacminh_01`, ba candidate đăng ký hiện có:

| Candidate | Điểm Fixed Pairwise |
| --- | ---: |
| Tai_dangky_01 | 1,2792219960624944 |
| Duong_dangky_01 | 1,2789835725101386 |
| Phuc_dangky_01 | 0,8512012023069543 |

Chạy lại chỉ còn cặp query–Tài: điểm vẫn **1,2792219960624944**. Đây là kiểm chứng trực tiếp tính độc lập gallery cho cặp này, không phải accuracy validation. Tài chỉ hơn Dương khoảng **0,00023842**; chưa có ngưỡng margin để kết luận chắc chắn Tài hoặc người lạ.

Kiểm checksum46/46 file khớp. Môi trường `.venv-product` chạy CLI bị thiếu `matplotlib` vì engine import dây chuyền cả module báo cáo; **chưa cài thêm**. Dùng `.venv` dev sẵn có chạy được CLI để kiểm chỉ đọc, không thay môi trường hoặc file dữ liệu. Khi tích hợp Product cần xử lý dependency/import trong worker riêng, không chèn `_engine/robonose_s3` lên sys.path của server đang sở hữu thiết bị. CLI hiện đổi cwd và import tên module trùng dự án; không nên gọi nó trực tiếp cùng process backend.

## 4. Coffee Top3: ba bản model cà phê

“Top3” ở đây là ba phiên bản model **V6A, V5, V4**, không phải Top3 người hoặc ba loại cà phê. V6A mặc định. Có CLI chạy một/all model, verify, smoke, evaluate bằng labels.csv; code nghiên cứu huấn luyện/fold và artifact cố định được cung cấp.

| Model | Kiến trúc | Kết quả recall archive giữ ngày/phiên |
| --- | --- | --- |
| V6A | Logistic L2,7 feature:5 peak theo cửa sổ +2 độ chênh liên cảm biến ở cửa sổ đồng thuận | 11/13,11/13 |
| V5 | Logistic L2,5 peak theo cửa sổ | 11/13,11/13 |
| V4 | Logistic L2,16 feature đáp ứng/shape/log gas/độ chênh | 10/13,10/13 |

Baseline dùng median; analog `100×(x−b)/abs(b)`, gas `100×ln(G/G_baseline)`. V5/V6A xét6 cửa sổ `[0,15),[15,35),[35,55),[55,75),[75,95),[95,115)`; feature/scaler/weights khóa. RH/T không vào logit ba bản. Đầu vào HARDWARE, profile `s3_bringup_300_100_t2h2p4.v1`, PWM80 và cờ cảm biến phù hợp; không nhận mọi CSV chỉ có điện áp rút gọn.

Logit>0 trả COFFEE. Với logit≤0, mặc định có guard: cả A0 tăng và BME giảm đạt SNR*≥6 thì UNCERTAIN, còn lại NO_COFFEE. QC lỗi trả UNAVAILABLE. `--binary` bỏ guard; không nên tự bật binary khi chưa chốt chính sách. Logit chưa là xác suất.

Archive90 lượt chỉ có13 positive,77 negative, trong đó68 âm quy ước mang tên người và9 không khí. V6A false positive nhóm tên người1/68 giữ ngày,2/68 giữ phiên; cả ba0/9 không khí. Nhãn nhóm người chưa xác minh đầy đủ. Tập lịch sử ngày07/11 cả ba chỉ bắt1/9 positive; guard chuyển thêm6/9 sang chưa chắc nhưng vẫn2/9 âm. Không suy recall84,6% archive thành bảo đảm ngày mới.

Vai trò với bài toán người lạ: có thể ghi nhận/cảnh báo tín hiệu có cà phê để phân tích yếu tố gây nhiễu, **không dùng COFFEE hay NO_COFFEE làm nhãn người lạ**, không tự bỏ mẫu của người có cà phê khỏi danh tính. Bộ quyết định identity và coffee cần tách độc lập.

## 5. Hướng nghiên cứu người lạ phù hợp

Mục tiêu là nhận diện mở: query có thể thuộc một người chưa đăng ký. Một thuật toán luôn trả Top1 vẫn luôn có tên kể cả query của người lạ. Cần một lớp quyết định chấp nhận/từ chối riêng, dựa trên score đã kiểm chứng và chất lượng dữ liệu.

Trình tự đề xuất, **chưa triển khai**:

1. Giữ hệ đang chạy; đánh giá offline Fixed Pairwise làm đối chứng learned có điểm ổn định, cùng D3/F2 là đối chứng tín hiệu. D1 giữ đối chứng baseline. Không tự thay default Product.
2. Thu/chuẩn bị tập đa người, đa phiên/ngày. Với mỗi gallery, có query người đã đăng ký và người thật sự ngoài gallery. Người quen khác phiên là trường hợp bắt buộc; không chỉ so người lạ với mẫu quen cùng phiên.
3. Tách development, calibration và test độc lập theo **người/ngày/phiên/raw UUID**. Các người lạ trong test không được dùng chọn phương pháp hoặc ngưỡng. Những lượt Huy/demo hiện có dùng thăm dò, không tái gọi là test mù độc lập.
4. Giữ gallery calibration/test theo cùng quy mô triển khai; đánh giá thêm khi số người tăng. Nếu dùng nhiều reference mỗi người phải chốt cách gộp theo person trước khi chọn threshold. Không âm thầm suy nhãn từ folder.
5. Chốt trước mức chấp nhận nhận nhầm người lạ phù hợp mục tiêu thử nghiệm. Đánh giá phân bố điểm genuine/impostor và score cao nhất của query ngoài gallery; thử chính sách điểm cao nhất kết hợp margin nếu cần. **Chưa gán giá trị threshold hoặc margin bằng các con số trong ví dụ trên.**
6. Báo cáo FPIR (người lạ bị nhận thành người quen), tỷ lệ người quen nhận đúng ở cùng FPIR, người quen bị từ chối, OSCR, coverage/chưa chắc/QC lỗi và độ biến thiên theo người/ngày. Đếm unique raw và unique người; không phóng số episode lặp thành số người thử.
7. Chỉ sau test độc lập đạt yêu cầu mới tích hợp decision vào UI: “Phù hợp hồ sơ [Tên]”, “Không khớp hồ sơ đã đăng ký”, “Chưa đủ chắc chắn” và “Dữ liệu chưa đủ điều kiện” tách nhau. QC lỗi hoặc model chưa hiệu chuẩn không được biến thành kết luận người lạ. Phần chi tiết vẫn có ứng viên gần nhất/Top3 để phân tích.

Hiện chưa có cơ sở nói D3, F2 hoặc Fixed Pairwise phân biệt người lạ tốt nhất trong triển khai. D3 có số open-set khác phiên tốt hơn trong bộ DSRM nhưng mức tuyệt đối còn hạn chế; Fixed Pairwise có lợi thế ổn định score nhưng chưa có benchmark open-set bàn giao. Cần so chúng trên cùng protocol/dữ liệu trước khi chọn.

## 6. Các kiểm tra thực hiện trong lần phân tích

- DSRM demo: **99/99 điểm**, max_abs_error `2.8699265186560297e-14`; D1/F2 Top1 quen4/4, D3=2/4; vẫn RESEARCH_ONLY_UNCALIBRATED.
- Coffee `--verify`:34 file VERIFIED; `--smoke`:ba bản chạy được trên dữ liệu giả, trả NO_COFFEE. Đây chỉ là kiểm runner, không phải thử accuracy.
- Fixed Pairwise checksum46 file khớp; đọc checkpoint bằng `torch.load(weights_only=True)`; chạy chỉ đọc query thật lưu sẵn với3 candidate và1 candidate, điểm cặp Tài không đổi.
- Không chạy train/evaluate lại archive, không sửa threshold, không cài dependency, không ghi CSV kết quả vào thư mục dữ liệu; gọi Python `-B` để không tạo pycache trong gói. Không chạm backend đang chạy hoặc Serial.

Nguồn chính: README và source trong từng gói, DSRM `artifacts/benchmark.json`, Coffee `results/ranking.json`/research, Fixed `model/fixed_z_pairwise.pt` và `_engine/scripts/compare_ensemble_trials.py`. Số benchmark lớn/parity nghiên cứu được trích từ bàn giao, chưa tự tái lập toàn tập vì raw nghiên cứu đầy đủ không nằm trong ba gói.
