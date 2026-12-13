# Kế hoạch chi tiết tích hợp E1/E2/E3 vào web thu data RoboNose

Ngày: 09/12/2026, Asia/Saigon. Trạng thái: **đề xuất triển khai, chưa sửa chương trình, chưa fit fusion hoặc chạy benchmark mới**.

Căn cứ: [kế hoạch tham khảo](KE_HOACH_TRIEN_KHAI_ENSEMBLE_ROBONOSE.md), [báo cáo ba model](BAO_CAO_CHI_TIET_3_MODEL_ROBONOSE.md), AGENTS.md, configs/project_target.json và source web dev hiện tại. File tham khảo được giữ nguyên; tài liệu này cụ thể hóa thuật toán, hợp đồng dữ liệu và lộ trình kiểm chứng.

## 1. Phương án đề xuất

Thêm đúng ba lựa chọn vào dropdown đối sánh của **web thu data `robonose_s3`**:

| Key dự kiến | Nhãn | Cấu hình khởi đầu |
| --- | --- | --- |
| ensemble_vote | E1 · Bỏ phiếu đa số | Mỗi V3/V4/Features36 một phiếu; cần ít nhất 2/3 |
| ensemble_rank | E2 · Hợp nhất thứ hạng | RRF, k=60, trọng số 1/3 mỗi model |
| ensemble_score | E3 · Hợp nhất điểm | Min-Max theo gallery, trọng số 1/3, gắn nhãn thử nghiệm |

Giữ nguyên bốn option model đơn và giá trị mặc định hiện có. Borda, RRF với k khác, chuẩn hóa cố định và trọng số khác là **preset cấu hình/offline benchmark**, không thêm hàng loạt option vào giao diện. Mỗi option ensemble trỏ tới một preset có version; đổi preset bắt buộc tạo fingerprint mới.

Đích sau đánh giá của E3 là **Z-score cố định từ calibration**, nếu đạt tiêu chí kiểm chứng. E3 Min-Max khởi đầu cho phép thử trực tiếp trước khi có calibration hợp lệ, nhưng không được gọi là bản tối ưu/đã hiệu chuẩn. Không tự đổi từ Min-Max sang Z-score khi artifact xuất hiện; việc phát hành preset mới phải có báo cáo và cấu hình tường minh.

Trọng số ban đầu `[1/3,1/3,1/3]` là mốc đối chứng trung tính, **chưa có căn cứ chọn `[0.5,0.3,0.2]` hoặc bộ nào khác làm tối ưu**. Trọng số 60/20/20 bên trong V4 vẫn giữ nguyên, hoàn toàn khác trọng số fusion ngoài ba model.

## 2. Những điểm cần điều chỉnh từ kế hoạch tham khảo

| Nội dung tham khảo | Phân tích khi đối chiếu source | Quyết định đề xuất |
| --- | --- | --- |
| Bỏ phiếu/xếp hạng danh tính | API compare nhận trial UUID; TrialCatalog có tên mẫu nhưng không có person_id chuẩn | Giai đoạn đầu fusion theo **mẫu**; không suy người từ tên folder/tên mẫu |
| Gộp danh tính | Chưa có hợp đồng nhóm người trong web dev | Chỉ dùng manifest nhãn riêng cho benchmark; không nhập DB Product vào dev |
| E2 có Borda và RRF | Người dùng yêu cầu thêm đúng ba option | Một option E2, RRF mặc định; Borda là preset khảo sát |
| E3 ưu tiên nghiên cứu | Cần chuẩn hóa và calibration; chưa chứng minh tốt hơn E2 | Giữ ưu tiên nghiên cứu E3, triển khai số học/đối chứng E1/E2 trước |
| Bắt đầu trọng số đều rồi chọn trọng số | V3/V4 dùng chung CNN, không độc lập hoàn toàn | Chạy ablation cặp model, đo tương quan lỗi; không tự tăng trọng số CNN |
| Cùng gallery | Worker model đơn hiện có thể bỏ qua ứng viên lỗi riêng lẻ | Ensemble phải có cùng **gallery hữu hiệu** cho cả ba thành phần |
| Tái sử dụng inference | Worker hiện nạp một model/job rồi thoát | Một worker ensemble tạo đủ bảng điểm một lần/job; không gọi HTTP ba lần |
| Lưu kết quả | Event sink hiện gắn phiên đang thu, cache job có giới hạn 128 | Cần result artifact riêng, giới hạn dung lượng, ngoài thư mục raw |

Hai model cùng chọn hai lượt khác nhau của cùng người **chưa được tính là hai phiếu cho cùng người** trong phạm vi mẫu. UI phải ghi “mẫu đứng đầu”, không ghi “danh tính đã xác minh”. Muốn bỏ phiếu theo người trong giai đoạn sau phải có mapping UUID→person_id được duyệt và quy tắc gộp riêng.

## 3. Phạm vi giữ nguyên

- Không đổi raw, metadata thu cũ, checkpoint, source bundle hoặc preprocessing từng model.
- V4 dùng đúng bản web `light3_ma3_replicate_filtered.v1`, không thay bằng CLI V4 không lọc.
- Giữ Features36 pre-exposure/fallback, kể cả WAIT đã có mùi; hiển thị baseline thực tế.
- Không đổi identity predictor/cà phê, Product User/Admin, firmware, timer/phase, PWM/van hoặc owner Serial.
- Không train/fine-tune mạng. Fit thống kê chuẩn hóa/chọn trọng số trên validation là quá trình ước lượng cấu hình, phải công bố, dù không train neural network.
- Chỉ xếp hạng, không thêm ngưỡng cùng người/khác người, Unknown hoặc xác suất giả.

## 4. Hợp đồng đầu vào và tập ứng viên

### 4.1 Một yêu cầu chung

Giữ request ngoài như hiện tại:

```json
{
  "reference_id": "UUID-query",
  "candidate_ids": ["UUID-A", "UUID-B", "UUID-C"],
  "model_key": "ensemble_rank"
}
```

Backend resolve preset từ whitelist. Trình duyệt không được gửi code, đường dẫn artifact, công thức hoặc bộ trọng số tùy ý. Chốt preset, member fingerprints và hashes khi enqueue; đổi dropdown sau đó không đổi job đang chờ/chạy.

### 4.2 Query và gallery hợp lệ

1. Resolve UUID trong permitted roots; COMPLETE, finalized; đọc raw/metadata chỉ đọc, kiểm hashes trước/sau.
2. Chặn query tự đối sánh, UUID trùng hoặc raw hash trùng. Không âm thầm gộp raw sao chép thành ứng viên mới.
3. Query phải qua preprocessing và có vector hữu hạn của cả ba model; một thành phần lỗi thì ensemble không trả kết quả một phần.
4. Với từng ứng viên, cần đủ ba vector/score. Nếu ứng viên lỗi dữ liệu ở bất kỳ pipeline nào, loại ứng viên đó **khỏi cả ba danh sách** và lưu lý do theo model.
5. Lỗi weights, import, runtime nội bộ hoặc hết tài nguyên không được ngụy trang thành QC lỗi từng ứng viên: job lỗi, không loại cả gallery rồi trả thành công.
6. Không còn ứng viên: UNAVAILABLE. Một ứng viên: cho hiển thị nhưng thêm `INSUFFICIENT_COMPETITION`; không diễn giải việc thắng là bằng chứng phân biệt.
7. Snapshot cả `requested_gallery` và `effective_gallery`; fingerprint tập hữu hiệu dựa trên UUID đã sort + raw/metadata hashes. Kết quả so với model đơn phải được tính lại trên cùng tập hữu hiệu.

Không tự giảm từ ba model xuống hai khi một model hỏng. Tổ hợp hai model chỉ dùng preset benchmark riêng, khai báo ngay từ đầu. QC warning hiện hữu không tự nhân hệ số “độ tin cậy”; chưa có công thức đã kiểm chứng cho việc đó.

## 5. Bảng điểm thống nhất

Với query q, ứng viên i và model m:

```text
s3(i) = cosine(V3(q), V3(i))
s4(i) = cosine(V4(q), V4(i))
dF(i) = Euclid(F36(q), F36(i))
sF(i) = -dF(i)
```

Cả ba cột `s` đều **cao hơn tốt hơn**. Vẫn lưu `dF >= 0` để người dùng đọc. Dùng score chưa làm tròn khi tính/rank; float64 ở tầng fusion, giữ nguyên dtype trong model gốc. Không clamp Euclid/Z-score vào [-1,1].

Không ghép embedding64/192/36 hoặc trung bình trực tiếp vector khác ý nghĩa. Không dùng `(cosine+1)/2` rồi cộng `1/(1+d)` và gọi là cùng scale đã chuẩn hóa: hai ánh xạ có thang/phân bố tùy ý, có thể làm lệch đóng góp.

## 6. E1 — bỏ phiếu đa số

Mỗi model có đúng một phiếu khi có Top-1 duy nhất. Nếu có nhiều Top-1 đồng hạng trong dung sai, model đó **abstain**, không chọn UUID nhỏ nhất để lấy phiếu.

```text
votes(i) = sum_m 1[unique_top1_m == i]
vote_score(i) = votes(i) / 3
winner = i nếu votes(i) >= 2
```

- 2/3 hoặc 3/3: `CONSENSUS`, trả winner UUID và số phiếu.
- Ba model chọn ba mẫu khác nhau: `NO_CONSENSUS`, winner=null.
- Một model abstain, hai model còn lại cùng chọn A: A vẫn có đúng 2/3 phiếu.
- Một phiếu A, một phiếu B, một abstain: không đủ đa số.
- Ba model abstain: không đồng thuận; không tự gọi E2 để có winner.

`vote_score=2/3` là tỷ lệ phiếu, không phải xác suất 66.7% cùng người. Ranking theo phiếu chỉ là bảng tóm tắt, không dùng mean cosine để phá hòa ngầm. Lưu số model tham gia/abstain và lựa chọn từng model.

Nếu người dùng chọn nhiều mẫu một người, E1 mẫu có thể không đồng thuận dù các mẫu đứng đầu thuộc cùng người. Đây là giới hạn được công bố của phiên bản sample-level.

## 7. E2 — hợp nhất thứ hạng

### 7.1 Quy tắc đồng hạng dùng chung

Không sử dụng rank tuần tự do worker hiện tại gán sau sort UUID như “rank khoa học” khi score bằng nhau. Tính lại rank từ score gốc.

Đề xuất dung sai số học có version:

```text
close(a,b) := |a-b| <= 1e-7 + 1e-6 * max(|a|,|b|)
```

Sort score giảm dần, tạo từng nhóm dựa vào điểm cao nhất của nhóm, không nối chuỗi gần nhau gây nhóm trôi. Thành viên chiếm vị trí từ a đến b có midrank `(a+b)/2`, rank bắt đầu từ 1. UUID chỉ để sắp hiển thị ổn định trong nhóm, không quyết định winner.

Dung sai là chính sách số học cần kiểm thử độ nhạy, không phải threshold sinh trắc học. Điểm fusion đồng hạng cũng dùng chính sách được version; trả `TIED`, winner=null, danh sách top_tied_ids đầy đủ.

### 7.2 RRF mặc định

```text
RRF(i) = (1/3)/(k+r3(i)) + (1/3)/(k+r4(i)) + (1/3)/(k+rF(i))
k = 60
```

Điểm RRF cao hơn tốt hơn, không phải cosine hoặc xác suất. N ứng viên đầy đủ ở mọi model; không chỉ lấy Top-3 rồi gán điểm 0 cho các mẫu còn lại. Gallery tối đa hiện tại 100, chưa cần truncated ranking.

K=60 là mốc tham chiếu từ nghiên cứu RRF gốc, không phải giá trị đã chứng minh tối ưu cho RoboNose. Tác giả chọn và cố định k trong pilot của bài toán truy hồi tài liệu; kết quả đó không bảo đảm cải thiện cho dữ liệu mùi. [Nguồn RRF](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf).

Khảo sát trước trên validation `k ∈ {1,10,60}`. Với gallery nhỏ, k lớn làm chênh lệch đóng góp giữa rank1/rank2 nhỏ hơn; cần lưu đủ chữ số, không hiển thị mọi điểm thành 0.0164 rồi coi là đồng hạng. Khởi đầu weights đều, không tune cả k và nhiều bộ weights trên vài query.

### 7.3 Borda đối chứng offline

```text
B_m(i) = (N-r_m(i))/(N-1), nếu N>1
Borda(i) = sum_m w_m*B_m(i)
```

Với N=1, quy ước B_m=0, kèm cờ không đủ cạnh tranh. Ties dùng midrank. Model có toàn điểm bằng nhau nhận cùng B_m=0.5 khi N>1, do đó không tạo ưu tiên cho mẫu nào. Không coi “0.5” này là độ tin cậy.

Nếu Borda tốt hơn RRF trên validation, phát hành preset E2 mới có version; không thêm option thứ tám hoặc tự đổi công thức theo query.

## 8. E3 — hợp nhất điểm có trọng số

### 8.1 Bản khởi đầu: Min-Max theo gallery, nhãn EXPERIMENTAL

Với từng model, trên cùng gallery hữu hiệu G:

```text
lo_m = min_i s_m(i)
hi_m = max_i s_m(i)
u_m(i) = (s_m(i)-lo_m)/(hi_m-lo_m)
S(i) = (u3(i)+u4(i)+uF(i))/3
```

Riêng Features36, công thức tương đương `(dmax-d(i))/(dmax-dmin)`. Không đổi nhầm chiều thành “xa hơn tốt hơn”.

Nếu `hi-lo` không lớn hơn dung sai số học, đặt toàn bộ u_m=0, ghi `UNINFORMATIVE_RANGE`; **không chia một số cực nhỏ**, không đổi weights còn lại để bù. Một cột hằng đóng góp hằng 0 nên không ưu tiên mẫu nào. Mọi cột đều hằng: TIED, không có winner. N=1 cũng theo quy tắc này.

Ba điểm u thuộc [0,1], S cũng thuộc [0,1]. UI ghi “điểm fusion tương đối trong tập đã chọn”; không ghi xác suất/độ chính xác phần trăm. Thêm/bớt ứng viên có thể đổi lo/hi và đổi cả winner. Mọi kết quả cần hiển thị số ứng viên và chuẩn hóa `gallery_minmax.v1`.

Đây là bản có thể chạy ngay không cần tập calibration. Nó phù hợp khảo sát, chưa phải đáp án cuối cho yêu cầu ổn định khi người dùng thay gallery.

### 8.2 Đích kiểm chứng: Z-score cố định từ calibration

Từ các query và gallery calibration đã được chốt, thu score đúng chiều của từng model, ước lượng μ_m và σ_m. Sau đó đóng băng artifact:

```text
z_m(i) = (s_m(i)-mu_m)/sigma_m
S(i) = sum_m w_m*z_m(i)
```

Không tính μ/σ lại trên query mới, không fit theo test cuối. S có thể âm hoặc lớn hơn 1. Tránh thêm sigmoid/clip tùy ý: đây vẫn là điểm xếp hạng, không phải xác suất. Nếu nghiên cứu winsorize/clip sau này phải là preset khác và benchmark riêng.

Để tập calibration không bị một query có gallery lớn thống trị, đặt trọng số mỗi query bằng nhau, mỗi candidate trong query chia đều:

```text
a(q,i) = 1/(Q*N_q)
mu_m = sum_(q,i) a(q,i)*s_m(q,i)
sigma_m = sqrt(sum_(q,i) a(q,i)*(s_m(q,i)-mu_m)^2)
```

Manifest mô tả Q, N_q, người/ngày/phiên và thành phần gallery. Khi làm benchmark danh tính dùng số reference/người cân bằng và cùng gallery cho mọi model. Các cặp dùng chung query không phải quan sát độc lập để tự báo khoảng tin cậy cực nhỏ.

σ không hữu hạn/quá nhỏ theo chính sách kiểm tra artifact → preset không khả dụng; không thay σ=1 rồi tiếp tục dưới cùng tên chuẩn hóa. Fingerprints model, V4 smoothing, đơn vị điểm, định nghĩa candidate và chính sách gộp phải khớp artifact. Thiếu/sai calibration → khóa preset fixed_zscore; không âm thầm chạy Min-Max.

Biến đổi cố định giúp điểm của một cặp query-candidate không đổi chỉ vì thêm ứng viên khác; winner có thể đổi khi ứng viên mới tốt hơn. Điều này không tự bảo đảm bất biến với domain shift, thay số reference/người hoặc không có người thật trong gallery.

### 8.3 Min-Max cố định và Z-score theo gallery

Chỉ là cấu hình đối chứng offline, không mở thêm điều khiển phức tạp trên web:

- Fixed Min-Max: dùng min/max của calibration. Giá trị ngoài khoảng fit được phép ra ngoài [0,1], tránh clip mất phân biệt; phải ghi chính sách này trong version.
- Gallery Z-score: dùng mean/std score trong job, có rủi ro phụ thuộc gallery tương tự Min-Max; xử lý std gần 0 như cột không cung cấp phân biệt.

Nghiên cứu score normalization chỉ ra sự cần thiết của việc chuẩn hóa khi fusion các matcher khác thang và khảo sát nhiều cách chuẩn hóa; kết quả của hệ sinh trắc khác không thay cho benchmark RoboNose. [Jain, Nandakumar & Ross, 2005](https://www.sciencedirect.com/science/article/pii/S0031320305000592).

## 9. Chọn trọng số thế nào?

### 9.1 Những trọng số phải tách biệt

1. V4 nội bộ: 0.6/0.2/0.2, đã thuộc artifact, không sửa.
2. Ensemble ngoài: w3/w4/wF, tổng bằng 1, không âm.
3. Trọng số thống kê calibration: a(q,i), chỉ để fit scaler công bằng, không phải w model.

Không lấy accuracy từng model trong bảng bàn giao rồi chia tổng làm weights: nhóm dữ liệu/giao thức khác nhau, mẫu số nhỏ, V4 đang chạy MA3 khác pipeline benchmark cũ, và tương quan lỗi chưa được tính.

### 9.2 Danh sách khảo sát nhỏ, công bố trước

Thứ tự vector luôn là `[V3,V4,Features36]`:

| Preset khảo sát | Weights | Mục đích |
| --- | --- | --- |
| Equal | [1/3,1/3,1/3] | Đối chứng mặc định |
| V3 emphasis | [0.5,0.25,0.25] | Khảo sát tăng V3 |
| V4 emphasis | [0.25,0.5,0.25] | Khảo sát tăng V4 |
| F36 emphasis | [0.25,0.25,0.5] | Khảo sát tăng nhánh thống kê |
| Pair V3/V4 | [0.5,0.5,0] | Ablation cặp |
| Pair V3/F36 | [0.5,0,0.5] | Ablation cặp |
| Pair V4/F36 | [0,0.5,0.5] | Ablation cặp |

Đây là cấu hình nghiên cứu, không phải bảy model đã chọn. E1 vẫn phiếu đều, không biến thành weighted voting. Ban đầu E2 dùng đều, ưu tiên khảo sát weights ở E3 để tránh bùng nổ số phép chọn. Chỉ mở grid rộng hơn nếu đã có đủ phiên độc lập và thiết kế validation lồng nhau.

Chọn theo **macro Top-1 khác phiên/ngày** trên validation; tính từng người rồi trung bình để người nhiều mẫu không thống trị. Bên cạnh đó báo query-micro accuracy, MRR và từng fold. Tie không có winner duy nhất tính Top-1 sai; không thưởng chọn UUID vô tình đúng. Nếu cấu hình ngang nhau hoặc độ bất định lớn, ưu tiên equal weights, rồi cấu hình đơn giản hơn/ít phụ thuộc calibration hơn. Chốt tiêu chí trước khi xem kết quả.

Không đổi weights theo query hoặc theo mức đồng thuận/QC trong phiên bản đầu; đó là thuật toán adaptive khác cần đánh giá riêng.

## 10. Ví dụ tính toán kiểm tra chiều điểm

Ví dụ minh họa số học, không phải kết quả đo:

| Ứng viên | Cosine V3 | Cosine V4 | Khoảng cách F36 |
| --- | ---: | ---: | ---: |
| A | 0.8 | 0.6 | 6 |
| B | 0.7 | 0.9 | 2 |
| C | 0.2 | 0.3 | 10 |

- E1: V3 chọn A, V4 chọn B, F36 chọn B → B có 2/3 phiếu.
- E2: rank A=[1,2,2], B=[2,1,1], C=[3,3,3]. Với k=60: S(A)≈0.01621717; S(B)≈0.01630531; S(C)≈0.01587302 → B.
- E3 gallery Min-Max: u(A)=[1,0.5,0.5], u(B)=[5/6,1,1], u(C)=[0,0,0]. S(A)=2/3; S(B)=17/18; S(C)=0 → B.

Không suy từ ví dụ này rằng ba phương án luôn cùng winner. Bộ test phải chứa trường hợp chúng khác winner hoặc không có winner.

## 11. Thiết kế tích hợp phần mềm

### 11.1 Luồng xử lý

```mermaid
flowchart TD
    UI[Dropdown 7 lựa chọn] --> API[POST compare hiện tại]
    API --> Q[Queue có giới hạn và snapshot preset]
    Q --> W[Worker riêng, không sở hữu Serial]
    W --> INPUT[Resolve và snapshot query/gallery]
    INPUT --> M[Chạy V3, V4 MA3, Features36]
    M --> COMMON[Gallery hữu hiệu và bảng điểm chung]
    COMMON --> F[Fusion E1 hoặc E2 hoặc E3]
    F --> OUT[JSON kết quả + artifact trace]
    OUT --> VIEW[Renderer theo metric]
```

### 11.2 Cách tái sử dụng

- Tách phần encode/score model đơn thành helper nội bộ có thể dùng lại, giữ test parity model đơn. Không copy công thức preprocessing sang ensemble.
- Một worker ensemble import bundle đã xác thực, nạp model thành phần một lần/job, encode từng trial một lần/pipeline. Không tạo ba job con qua HTTP hoặc chiếm queue lồng nhau.
- Bảng điểm chung đủ để tính cả ba công thức E1/E2/E3 không chạy lại neural network. Web chỉ trả phương án đã chọn; benchmark có thể yêu cầu cả ba từ cùng bảng điểm.
- Nếu tái sử dụng encoder giữa V3/V4 trong cùng worker, chỉ chia sẻ module `.eval()` bất biến; kiểm hash encoder bằng nhau và chứng minh score parity. Có thể khởi đầu hai instance CNN nhỏ để giảm rủi ro refactor; không bắt buộc tối ưu trước khi đo latency.
- Không tự dùng embedding cũ của model đơn khác hoặc cache chỉ theo trial UUID. Cache ban đầu chỉ trong job. Cache xuyên job là tối ưu giai đoạn sau, cần key gồm raw+metadata hash, pipeline/member fingerprints, smoothing và dtype.
- Giai đoạn đầu giữ process riêng và torch threads=1. Không chạy ba model song song chiếm CPU ngoài kiểm soát khi acquisition đang hoạt động.

### 11.3 File dự kiến tác động khi được triển khai

| File | Thay đổi dự kiến |
| --- | --- |
| robonose_s3/comparison_models.py | Whitelist 7 keys; member dependency status; ensemble fingerprint; timeout theo preset |
| robonose_s3/comparison_worker.py | Dispatch ensemble; helper chuẩn bị/score; common gallery; immutable snapshots |
| robonose_s3/ensemble.py (mới) | Hàm thuần fusion/tie/normalization; không import Serial hoặc UI |
| robonose_s3/inference.py | Chốt preset/dependencies trong payload, giữ queue và identity predictor |
| robonose_s3/web_server.py | Registry/API tương thích; trace sink riêng không chặn thu |
| robonose_s3/web/app.js | optgroup, renderer ensemble; bỏ giả định mọi metric còn lại là cosine |
| robonose_s3/web/index.html, styles.css | Chỉ vùng option/kết quả/chi tiết, không redesign toàn web |
| configs/dev_ensemble_profiles.json (mới) | Preset/version/weights/tie policy/normalization/dependencies |
| configs/dev_comparison_models.json | Tham chiếu preset và giới hạn ensemble, giữ model đơn |
| scripts/benchmark_dev_ensemble.py (mới) | Offline manifest/split/score matrix/evaluation |
| tests/test_ensemble.py, test_ensemble_worker.py (mới) | Số học, parity, worker, dữ liệu bất biến |

Không sửa bundle để thêm ensemble. Calibration/preset phát hành ở `models/ensemble/<version>/`; kết quả khảo sát ở `runtime/ensemble/<run_id>/`. Không ghi NPZ/scaler/result vào folder lượt thu.

### 11.4 Timeout và lỗi

Model đơn hiện timeout 60s/100 ứng viên. Ensemble nhiều pipeline nên không mặc định thừa nhận 60s là đủ. Đề xuất ngân sách job ensemble ban đầu **180s**, giới hạn tối đa 100 ứng viên, nhưng phải đo trên máy đích rồi điều chỉnh có căn cứ; không coi 180s là latency đã kiểm chứng.

Timeout kill/reap child, đóng web thu hồi process. Không retry/fallback model âm thầm. Member hỏng chỉ làm ba ensemble phụ thuộc nó không khả dụng; các model đơn còn tốt vẫn hoạt động. Không đánh dấu READY chỉ vì preset parse được; phân biệt AVAILABLE_UNLOADED/READY/UNAVAILABLE theo registry hiện có.

## 12. Output và UI

### 12.1 Hợp đồng kết quả đề xuất

Schema ensemble riêng `robonose.comparison.ensemble.v1`, giữ `task=reference_comparison` để tái sử dụng polling. Các trường:

- job/preset ID, model_key, fusion_method, normalization_scope, weights, k nếu có.
- pipeline_fingerprint tổng; từng member fingerprint/configuration/environment/smoothing provenance.
- reference UUID/hash; requested/effective gallery UUID+hash; requested/used/skipped counts.
- ranking: candidate_id, fusion_score, display_position, shared rank/tie_group, raw scores/distances, normalized scores hoặc ranks, contribution từng model, votes nếu E1.
- winner_id hoặc null; top_tied_ids; trạng thái CONSENSUS/NO_CONSENSUS/RANKED/TIED/UNAVAILABLE; abstentions.
- QC/baseline/fallback theo **từng model × từng mẫu**, không gộp thành một baseline_reference gây hiểu sai.
- `calibrated=false` cho xác minh danh tính; `normalization_fitted=true/false` riêng để phân biệt scaler đã fit với threshold sinh trắc đã hiệu chuẩn.
- manifest/hash chuẩn hóa, times, warnings, `synthetic_prediction=false` chỉ khi thực sự dùng weights thật, nhãn nguồn HARDWARE/SIMULATION/EMULATION giữ đúng.

Không khai báo ensemble là embedding64/192 hoặc gán `vector_dims=0` để lách renderer. Dùng `vector_dims=null`, type `late_fusion`, metadata thành phần nêu dimensions tương ứng.

### 12.2 Giao diện gọn

Trong selector có hai optgroup “Model đơn” và “Ensemble”. Chỉ thêm ba option. Vùng dưới selector ghi preset đang dùng, weights và phạm vi chuẩn hóa; không cần thêm trang quản trị.

Kết quả chính:

- E1: mẫu đạt đa số hoặc “Chưa đồng thuận”; số phiếu, không dùng thanh cosine.
- E2: điểm RRF/Borda, rank chung và cảnh báo tie; không gắn thang [-1,1].
- E3: điểm fusion, weights, nhãn “Min-Max theo gallery — thử nghiệm” hoặc tên calibration cố định; không gắn dấu %.
- Bảng gọn theo ứng viên: kết quả tổng + V3/V4/F36. Các điểm gốc, contribution, QC và hashes để trong phần mở rộng.
- Kết quả cũ giữ nhãn preset của chính job đó khi đổi dropdown, không cập nhật thành tên model mới.

E3 fixed_zscore thiếu artifact thì disabled với lý do; không lấy gallery Min-Max thay thế dưới cùng tên. Nếu chỉ có preset thử nghiệm, UI ghi rõ ngay khi chọn, không giấu cảnh báo trong JSON.

### 12.3 Tái lập và lưu trữ

Ghi JSON/manifest kết quả ở runtime riêng, atomic write, queue ghi trace hữu hạn, không dùng writer raw. Event log thu chỉ ghi summary/job_id/path thay vì nhét bảng ba model rất lớn vào đường thu. Giới hạn số file/bytes và dọn chỉ trace runtime theo chính sách được cấu hình; không chạm raw. Nếu lưu trace lỗi, trả trạng thái `trace_saved=false` và thông báo; không giả vờ kết quả đã có bằng chứng tái lập trên đĩa.

## 13. Benchmark và chọn cấu hình không rò rỉ

### 13.1 Manifest nhãn

Tạo file manifest khảo sát riêng: trial_uuid, person_id do người vận hành xác nhận, session/day, raw/metadata hashes, role query/reference, mapping fold. Không tách “Tài” từ tên `Tai_xacminh_01` bằng heuristic rồi coi là ground truth.

Web vẫn sample-level. Khi benchmark identity, **cùng một mapping và quy tắc** cho model đơn và ensemble; khởi đầu cân bằng số reference/người, gộp score người bằng mean của các reference hợp lệ trước ranking/fusion. Sau khi chuẩn hóa cố định affine, mean có thể giao hoán; với Min-Max theo gallery không tự đổi thứ tự bước. Chốt rõ `identity_mean_then_normalize.v1` cho benchmark identity. Không đem kết quả identity-level quảng cáo thành parity sample-level trên web.

Hai loại đánh giá phải báo riêng: (a) truy hồi mẫu trên web, đúng nếu mẫu Top-1 mang nhãn cùng người; (b) fusion danh tính offline đã gộp trước. Không âm thầm thay công thức web thành (b).

### 13.2 Split

- Encoder cũ đã train dữ liệu tháng 11; các nhóm tháng 12 ngày 1–4 đã được dùng chọn pipeline. Những lượt đó dùng khảo sát, không gọi là test hoàn toàn độc lập.
- Development/calibration: fit thống kê μ/σ; validation: chọn preset/k/weights; final test: ngày/phiên mới chưa dùng để chọn bất kỳ cấu hình nào.
- Ít dữ liệu: group cross-validation theo session/day, không random split cặp có cùng raw ở hai phía. Ở mỗi fold, chỉ fit scaler trên phần train/calibration của fold, không trên held-out query. Muốn đồng thời tune nhiều cấu hình và báo CV thì cần vòng chọn bên trong, hoặc để nguyên equal weights và công bố là phân tích khám phá.
- Cố định enrollment gallery trước; reference đã biết có thể dùng lại khi mô phỏng enrollment cố định, nhưng held-out query không được lọt vào scaler/weight selection. Nếu đánh giá khái quát sang người mới, cần split người riêng và ghi rõ đó là giao thức khác.
- Cấm duplicate raw/query-self-match. Không tính nhiều cửa sổ của một lượt là các phép đo độc lập.

Nếu chưa đủ người/phiên để làm split đáng tin cậy, triển khai ba option ở trạng thái nghiên cứu và **không phát hành weights tối ưu hoặc kết luận accuracy sản phẩm**. Đây không phải lý do ngừng phần engine/UI không phụ thuộc nhãn.

### 13.3 Chỉ số

- Macro/micro Top-1, Top-k với chính sách tie công bố, MRR; báo theo người/phiên/ngày và N.
- E1: coverage số query có consensus/tổng query; accuracy trên consensus và trên **toàn bộ query**, abstention tính sai ở chỉ số toàn bộ. Tie E2/E3 cũng báo riêng.
- Oracle Top-1 = tỷ lệ query có ít nhất một thành phần Top-1 đúng; chỉ là giới hạn cho bộ chọn giữa các Top-1 sẵn có. E2/E3 có thể đưa ứng viên rank2 lên đầu nên oracle này không phải upper bound toán học của mọi fusion.
- Double Fault cặp = mean(1[model a sai và model b sai]); Unique Correct = query chỉ một model đúng; agreement và tương quan score/rank. Chung encoder khiến cần kiểm tính bổ trợ bằng dữ liệu thay vì đếm ba tên model.
- Ensemble gain so model đơn tốt nhất được chọn từ validation rồi khóa trước test; thêm bảng đầy đủ model đơn trên cùng test nhưng không chọn champion theo test để quay lại tune.
- Báo tỷ lệ QC loại, lỗi worker, runtime timeout và effective gallery; kết quả end-to-end tính cả failure/abstention. Chỉ số trên common-valid subset là bảng phụ có ghi coverage.
- Latency cold/warm, p50/p95 nếu đủ jobs, peak RAM; fixture/emulator chứng minh không ảnh hưởng acquisition/heartbeat trong phạm vi mô phỏng.

Không dùng mô hình Bernoulli độc lập cho hàng trăm cặp dùng chung vài người/phiên. Nếu báo khoảng bất định, dùng resampling theo session/person phù hợp giao thức, ghi giới hạn khi chỉ có ít nhóm. Không công bố số cải thiện dự kiến trước khi chạy.

## 14. Lộ trình triển khai và nghiệm thu

| Bước | Công việc | Điều kiện hoàn thành |
| --- | --- | --- |
| 0 | Chốt sample-level/preset/tie/failure policy theo tài liệu này | Không còn ý nghĩa điểm mơ hồ |
| 1 | Engine hàm thuần E1/E2/E3 + test số học | Ví dụ tính tay, tie/hằng/N=1/NaN/Euclid đúng chiều đều qua |
| 2 | Worker bảng điểm ba model + common gallery | Score thành phần khớp model đơn, raw/model hashes không đổi |
| 3 | Registry, snapshot, fingerprint và trace | Ba key mới; dependency hỏng cô lập; config đổi không sửa queued job |
| 4 | Dropdown/renderer desktop/mobile | Đúng 7 lựa chọn, không giả metric, không mất search/clear/selection |
| 5 | Offline complementarity + khảo sát preset | Manifest nhãn/split hợp lệ, bảng model đơn/E1/E2/E3 cùng protocol |
| 6 | Fit/freeze preset E3 fixed nếu đủ dữ liệu | Artifact version/hash, calibration riêng, validation selection report |
| 7 | Khóa cấu hình và final test mới | Báo cáo thật; không nâng trạng thái từ nghiên cứu nếu chưa đủ bằng chứng |

Bước 1–4 có thể hoàn thành bằng fixture/tín hiệu tổng hợp/model thật không cần COM. Bước 5–7 đòi dữ liệu có nhãn và protocol phù hợp; không được dùng test tích hợp làm accuracy mùi thật.

### Test bắt buộc khi triển khai

1. So sánh công thức với bảng tính tay; E1 3/3,2/3,1/1/1, abstain; E2 midrank/RRF/Borda; E3 âm distance, range/std0, cực nhỏ, ngoài khoảng fit.
2. Hoán vị candidate input không đổi score/winner/tie groups. Không round trước khi fuse.
3. Thêm ứng viên cho gallery Min-Max chứng minh có thể đổi điểm; fixed Z-score chứng minh score cặp cũ bất biến khi calibration không đổi.
4. Lỗi candidate ở một model loại trên cả ba; lỗi query/member fail toàn job. Chặn duplicate UUID/hash, root escape, chưa finalized và raw đổi giữa job.
5. V3/Features36/V4 MA3 thành phần khớp đường model đơn trong cùng môi trường với tolerance hiện dùng; V4 filtered-only không đổi. Không lấy CLI V4 không lọc làm oracle.
6. Hash/fingerprint thay weights/preset/tie/calibration làm invalidation; .venv-product và Product không thay đổi.
7. Timeout kill/reap, close khi queue còn việc, không deadlock và không fallback mock; CPU/queue có giới hạn.
8. Browser bảy option; hiển thị E1 no consensus, E2 tie, E3 experimental/calibration missing, lỗi/skipped, truy vết đúng job. Kiểm escape HTML/names, mobile và số dài không overflow.
9. Chạy regression dev/core và scripts browser trong môi trường cô lập. Không mở cổng COM, không restart web đang thu, không nạp firmware hoặc bật tải khi triển khai phần mềm.

### Hồ sơ bàn giao sau triển khai

- Run guide/rollback (quay dropdown về model đơn, tắt ensemble config nếu cần).
- Báo cáo lệnh test thật, kết quả, ảnh desktop/mobile; phân biệt fixture với mùi thật.
- Benchmark manifest/split, score matrices, configs, kết quả/coverage và hashes nếu đã chạy.
- Danh sách chưa nghiệm thu: phần cứng thực, accuracy thực/Unknown/threshold và calibration chưa có.

## 15. Kết luận lựa chọn kỹ thuật tại thời điểm lập kế hoạch

Có thể thêm E1/E2/E3 vào dropdown hiện tại mà không đụng quy trình thu. Điểm cần làm trước UI là xây bảng điểm chung có cùng gallery, quy tắc tie/lỗi rõ ràng và preset có version. Chọn **equal weights** làm baseline; **RRF k60** làm E2 tham chiếu; **gallery Min-Max có nhãn thử nghiệm** để E3 chạy ngay; hướng E3 ổn định hơn là **fixed Z-score được fit/kiểm chứng rồi đóng băng**. Chưa có căn cứ khẳng định E3 hoặc bộ trọng số cụ thể sẽ thắng trên dữ liệu RoboNose.

## 16. Nguồn đã đối chiếu

- [Kế hoạch ensemble tham khảo](KE_HOACH_TRIEN_KHAI_ENSEMBLE_ROBONOSE.md).
- [Báo cáo V3/V4/Features36](BAO_CAO_CHI_TIET_3_MODEL_ROBONOSE.md).
- [Registry hiện tại](../robonose_s3/comparison_models.py), [worker hiện tại](../robonose_s3/comparison_worker.py), [queue inference](../robonose_s3/inference.py).
- [API/TrialCatalog/event sink](../robonose_s3/web_server.py), [renderer hiện tại](../robonose_s3/web/app.js), [cấu hình](../configs/dev_comparison_models.json).
- [Test model hiện tại](../tests/test_comparison_models.py), [báo cáo triển khai bốn model](DEV_FOUR_MODELS_REPORT.md).
- Cormack, Clarke & Büttcher (2009), [bài RRF gốc](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf): cơ sở công thức rank fusion, không phải kết quả thử RoboNose.
- Jain, Nandakumar & Ross (2005), [Score normalization in multimodal biometric systems](https://www.sciencedirect.com/science/article/pii/S0031320305000592): cơ sở khảo sát normalization/score fusion, không xác nhận weights hoặc accuracy cho hệ này.
