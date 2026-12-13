# Kiến trúc hợp nhất đa mô hình cho RoboNose

## Khung chung và nguyên tắc thiết kế

Ba model hiện tại không thất bại theo cùng một cách. V3 mạnh ở một số lượt nhờ cách biểu diễn đầu vào kiểu V3; V4 có lợi thế nhờ giữ nhánh CNN đi thẳng và gộp ba phiên bản tín hiệu; Features36 lại khai thác thống kê theo đoạn và có mốc nền sát exposure. Trên 18 lượt đã phân tích, V3 đúng 5, V4 đúng 7, Features36 đúng 8, ensemble trọng số cố định tốt nhất đúng 10, trong khi hợp của ba tập dự đoán đúng là 13/18.

Điều này tạo ra hai bài toán hoàn toàn khác nhau. Bài toán thứ nhất là **chọn đúng chuyên gia** trong số V3/V4/F36. Đây là Dynamic Model Selection. Bài toán thứ hai là **không chọn chuyên gia nào cả, mà học cách tổng hợp bằng chứng của cả ba để xếp lại danh tính**. Đây là Mixture of Experts và Candidate Reranking.

Dynamic selection trong tài liệu chuẩn cũng xuất phát từ ý tưởng rằng một classifier không nhất thiết giỏi trên mọi vùng của không gian dữ liệu; thay vì dùng một classifier cố định, hệ thống ước lượng “competence” của từng classifier cho mẫu đang xét rồi mới lựa chọn. META-DES mở rộng ý tưởng này bằng meta-learning, dùng nhiều nhóm meta-feature để dự đoán classifier nào đáng tin trên từng query. citeturn430030search0turn430030search3

Với RoboNose, tôi đề nghị coi ba model hiện tại là ba **expert**, nhưng không truyền trực tiếp các score thô sang tầng trên vì cosine của CNN và khoảng cách Euclid của F36 không cùng thang đo. Khi cần trộn score, trước hết phải hiệu chuẩn hoặc biến đổi chúng sang các đại lượng có ý nghĩa tương đương. Các kỹ thuật calibration như sigmoid/Platt scaling và isotonic regression được dùng chính vì score phân loại không mặc nhiên là xác suất đã hiệu chuẩn. citeturn989955search4turn989955search1

Luồng nền tảng chung nên như sau:

```mermaid
flowchart LR
    Q["Query
Baseline 6×60
Exposure 6×120"]

    G["Gallery
N mẫu đăng ký"]

    V3["V3
Preprocess V3
MLP
ResCNN64"]

    V4["V4
Preprocess V4
3 nhánh ResCNN64"]

    F["Features36
Preprocess near-baseline
36 features"]

    S3["score_V3[j]
rank_V3[j]"]
    S4["score_V4[j]
rank_V4[j]"]
    SF["score_F36[j]
rank_F36[j]"]

    META["Fusion layer
DMS / MoE / Reranker"]

    Y["Danh tính cuối"]

    Q --> V3
    Q --> V4
    Q --> F

    G --> V3
    G --> V4
    G --> F

    V3 --> S3
    V4 --> S4
    F --> SF

    S3 --> META
    S4 --> META
    SF --> META

    META --> Y
```

Điểm quan trọng nhất là tầng fusion **không được chỉ nhìn ba Top-1**. Nên giữ score/rank đối với nhiều ứng viên cùng với các tín hiệu reliability như baseline shift, mức chi phối từng kênh, độ nhạy khi bật/tắt MLP và độ ổn định khi đổi preprocessing.

## Dynamic Model Selection

Dynamic Model Selection là phương án dễ triển khai nhất và sát với hiện trạng nhất. Nó không sửa ba model. Nó chỉ xây thêm một “bộ chọn model”.

### Kiến trúc

```mermaid
flowchart TB
    Q["Query
6×60 baseline
6×120 exposure"]

    subgraph EXP["Ba expert cố định"]
        E1["V3"]
        E2["V4"]
        E3["Features36"]
    end

    Q --> E1
    Q --> E2
    Q --> E3

    E1 --> O1["Top-k, scores,
margin V3"]
    E2 --> O2["Top-k, scores,
branch agreement V4"]
    E3 --> O3["Top-k, distances,
channel contribution"]

    Q --> R["Reliability extractor
baseline shift
std baseline
channel dominance
MLP sensitivity"]

    O1 --> F["Meta-feature vector"]
    O2 --> F
    O3 --> F
    R --> F

    F --> SEL["Selector
Logistic / small MLP"]

    SEL --> P1["P(V3 đúng | q)"]
    SEL --> P2["P(V4 đúng | q)"]
    SEL --> P3["P(F36 đúng | q)"]

    P1 --> W["argmax competence"]
    P2 --> W
    P3 --> W

    W --> OUT["Lấy Top-1
của model được chọn"]
```

Trong Dynamic Classifier Selection chuẩn, hệ thống ước lượng competence rồi chọn classifier tốt nhất; Dynamic Ensemble Selection có thể chọn một nhóm classifier đạt mức competence đủ cao thay vì chỉ một classifier. DESlib phân biệt rõ hai chế độ này. citeturn430030search4turn430030search6

### Từng bước làm gì và tại sao

Đầu tiên cả ba model vẫn chạy độc lập. Không thể chọn model trước khi xem chúng phản ứng với query như thế nào.

Sau đó ta tạo các feature mô tả **độ đáng tin cậy**, chứ không mô tả trực tiếp danh tính. Ví dụ:

\[
\Delta_m=s^{(m)}_{1}-s^{(m)}_{2}
\]

là khoảng cách giữa ứng viên hạng 1 và hạng 2 của model \(m\). Margin lớn thường cho thấy model phân tách hai ứng viên rõ hơn, nhưng không được xem là bằng chứng tuyệt đối vì chính các ca Huy cho thấy model có thể đúng với margin chỉ \(0.006\).

Với baseline, ta có thể tạo:

\[
D_c=
\frac{
|g_c(b_{\text{near}})-g_c(b_{\text{global}})|
}{
\max(\sigma_c,\epsilon_c)
}
\]

Hai mẫu Tài cho thấy đây là feature đặc biệt có giá trị: khi BME gas đổi mạnh theo mốc baseline, ta có lý do giảm độ tin cậy của preprocessing lấy nền toàn pha.

Với Features36, có thể đo độ tập trung khoảng cách:

\[
C_c(j)=
\sum_{k=1}^{6}
\left(z_{q,c,k}-z_{j,c,k}\right)^2
\]

\[
R_{\max}=
\frac{\max_c C_c}
{\sum_c C_c+\epsilon}
\]

Nếu một kênh chiếm phần rất lớn khoảng cách, selector được báo rằng kết quả F36 đang phụ thuộc mạnh vào một cảm biến. Ca Toàn `1c4ca369` chính là ví dụ điển hình.

Selector cuối cùng có thể rất nhỏ:

\[
h=W_2\,\mathrm{ReLU}(W_1f+b_1)+b_2
\]

\[
p_m=\sigma(h_m)=\frac{1}{1+e^{-h_m}}
\]

rồi:

\[
m^*=\arg\max_m p_m
\]

\[
\hat y=\operatorname{Top1}(m^*)
\]

### Cách train

Không nên tạo meta-feature từ dự đoán in-sample của các model nền vì tầng selector có thể học một bức tranh quá lạc quan. Stacking kinh điển cũng dựa trên việc dùng dự đoán ngoài mẫu của tầng đầu để học tầng hai. citeturn989955search0turn989955search3

Với RoboNose nên chia theo phiên:

```mermaid
flowchart LR
    D["Archive train"]

    SPLIT["Group split
theo session"]

    TR["Fold train"]
    VA["Fold held-out"]

    BASE["Fit scaler/gallery
chỉ trên fold train"]

    RUN["Chạy V3/V4/F36
trên held-out"]

    META["Lưu meta-features
+ đúng/sai từng expert"]

    ALL["Ghép OOF
của mọi fold"]

    TRAIN["Train selector"]

    D --> SPLIT
    SPLIT --> TR
    SPLIT --> VA
    TR --> BASE
    BASE --> RUN
    VA --> RUN
    RUN --> META
    META --> ALL
    ALL --> TRAIN
```

Mục tiêu có thể là ba nhãn nhị phân:

\[
y_m =
\begin{cases}
1,& \text{expert }m\text{ dự đoán đúng}\\
0,& \text{ngược lại}
\end{cases}
\]

Cách này tốt hơn ép nhãn “chỉ một expert đúng”, vì có những lượt hai hoặc ba model cùng đúng.

### Điểm yếu lớn nhất

Hard selector chỉ có thể chọn một Top-1 đã tồn tại. Với tập 18 lượt hiện tại, nếu chỉ dùng Top-1 của ba expert thì trần oracle là **13/18 = 72,2%**. Nó không thể cứu một lượt mà cả ba Top-1 đều sai.

Vì thế mức **11–12/18, khoảng 61,1–66,7%** là một mục tiêu minh họa hợp lý hơn để bắt đầu, không phải dự báo thống kê.

## Mixture of Experts với gating theo từng lượt

Mixture of Experts khác DMS ở một điểm quan trọng: DMS nói “hãy tin model A”, còn MoE nói “query này nên tin A 70%, B 20%, C 10%”.

Kiến trúc mixture-of-experts cổ điển gồm nhiều expert và một gating network quyết định expert nào nên chịu trách nhiệm cho từng input. Ý tưởng chính là các expert có thể chuyên môn hóa vào các vùng hoặc subtasks khác nhau thay vì một mạng duy nhất xử lý mọi trường hợp. citeturn430030search2turn430030search8

### Kiến trúc

```mermaid
flowchart TB
    Q["Query"]

    Q --> P3["V3"]
    Q --> P4["V4"]
    Q --> PF["F36"]

    P3 --> C3["Calibrated scores
s3(j)"]
    P4 --> C4["Calibrated scores
s4(j)"]
    PF --> CF["Calibrated scores
sF(j)"]

    Q --> RF["Reliability features"]

    C3 --> G["Gating network"]
    C4 --> G
    CF --> G
    RF --> G

    G --> W3["w3(q)"]
    G --> W4["w4(q)"]
    G --> WF["wF(q)"]

    W3 --> SUM["S(q,j)
= w3*s3(j)
+ w4*s4(j)
+ wF*sF(j)"]
    W4 --> SUM
    WF --> SUM

    C3 --> SUM
    C4 --> SUM
    CF --> SUM

    SUM --> ARG["argmax theo identity"]
```

Gating output:

\[
[w_3,w_4,w_F]
=
\operatorname{softmax}(G(f_q))
\]

với:

\[
w_3+w_4+w_F=1
\]

Điểm danh tính cuối:

\[
S(q,j)
=
w_3(q)\,\tilde s_3(q,j)
+
w_4(q)\,\tilde s_4(q,j)
+
w_F(q)\,\tilde s_F(q,j)
\]

Trong đó \(\tilde s_m\) phải là score đã được hiệu chuẩn hoặc ít nhất được chuẩn hóa trong cùng ý nghĩa. Việc dùng soft voting với score không tương thích là nguy hiểm; tài liệu về probability calibration cho thấy output score của các thuật toán khác nhau có thể mang bias rất khác nhau. citeturn989955search1turn989955search5

### Tại sao cần gating thay vì 33/33/33

Ở Tài, gating có thể học:

\[
w_F \uparrow
\]

khi BME baseline shift lớn và Features36 ổn định với near-exposure baseline.

Ở Huy, nếu preprocessing kiểu V3 tạo margin tốt hơn và V4 cũng trở nên đúng khi dùng đầu vào V3, gating có thể tăng:

\[
w_3
\]

hoặc tăng tiếng nói của nhóm CNN trên biểu diễn V3.

Ở Toàn `23a4ca54`, V4 có lợi thế kiến trúc rõ hơn, gating có thể tăng:

\[
w_4
\]

khi raw branch V4 và ensemble nội bộ cùng ủng hộ một ứng viên.

Như vậy trọng số không còn là:

\[
(0.3,0.4,0.3)
\]

cho mọi query, mà là:

\[
w=w(q)
\]

### Nên train thế nào

Với dataset nhỏ, tôi không dùng một gating MLP lớn. Một cấu hình ban đầu hợp lý là:

```text
Input reliability: ~20–40 features
        ↓
Linear 32
        ↓
ReLU
        ↓
Dropout nhỏ
        ↓
Linear 3
        ↓
Softmax
```

Sau đó tối ưu loss trực tiếp theo identity:

\[
L(q)=
-\log
\frac{
e^{S(q,y_q)}
}{
\sum_j e^{S(q,j)}
}
\]

Điểm quan trọng là loss nên được tính trên **danh sách ứng viên của một query**, không chỉ dạy gating bắt chước expert nào đúng.

### Điểm mạnh và điểm yếu

MoE có thể tốt hơn DMS vì khi hai model cùng cung cấp bằng chứng hữu ích, không cần bỏ một model đi. Nhưng nó vẫn đang trộn **score model**, không phân tích sâu từng candidate.

Mức **11–13/18, khoảng 61,1–72,2%** là mục tiêu minh họa lúc đề xuất. MoE có thể vượt hard-selector oracle 13/18 về lý thuyết nếu danh tính đúng không đứng Top-1 ở expert nào nhưng tổng score sau gating đưa nó lên hạng nhất. Sau khi đo theo UUID, hợp Top-3 của ba expert có mẫu đúng ở 15/18 lượt. Kết quả MoE thực chạy nằm ở cuối file.

## Candidate Reranking / Learning-to-Rank

Đây là hướng tôi đánh giá phù hợp nhất với RoboNose.

Dynamic Selection hỏi:

> “Model nào đáng tin?”

Candidate Reranking hỏi:

> “Trong tất cả danh tính đang được các model đề xuất, **danh tính nào có bộ bằng chứng mạnh nhất?**”

Learning-to-rank là lớp phương pháp học một hàm xếp hạng trực tiếp trên danh sách ứng viên; các phương pháp listwise tối ưu trên cả danh sách thay vì coi mỗi cặp ứng viên là một bài toán độc lập. citeturn989955search6

### Kiến trúc

```mermaid
flowchart TB
    Q["Query"]

    Q --> V3["V3"]
    Q --> V4["V4"]
    Q --> F36["F36"]

    V3 --> T3["Top-K V3"]
    V4 --> T4["Top-K V4"]
    F36 --> TF["Top-K F36"]

    T3 --> UNION["Union candidates
C(q)"]
    T4 --> UNION
    TF --> UNION

    UNION --> CAND["Mỗi candidate j"]

    V3 --> EV["Evidence builder"]
    V4 --> EV
    F36 --> EV
    Q --> DIAG["Signal diagnostics"]
    DIAG --> EV
    CAND --> EV

    EV --> PHI["φ(q,j)
candidate feature vector"]

    PHI --> R["Reranker"]

    R --> SCORE["R(q,j)"]

    SCORE --> SORT["Sort tất cả candidate"]

    SORT --> OUT["Top-1 identity"]
```

Ví dụ với candidate \(j\), vector evidence có thể là:

\[
\phi(q,j)=
[
s_3,
s_4,
s_F,
r_3,
r_4,
r_F,
\Delta_3,
\Delta_4,
\Delta_F,
s_{\mathrm{V4raw}},
s_{\mathrm{V4MLPa}},
s_{\mathrm{V4MLPv3}},
C_{A0},...,C_{RH},
...
]
\]

Có thể thêm tương tác giữa candidate-score và trạng thái tín hiệu, ví dụ:

\[
D_{\mathrm{BME}}\times s_F(q,j)
\]

\[
R_{\mathrm{A1}}\times s_F(q,j)
\]

\[
\Delta_{\mathrm{MLP}}\times s_4(q,j)
\]

Đây là chi tiết rất quan trọng. Một feature chỉ phụ thuộc query như `baseline_shift` có cùng giá trị cho mọi candidate. Nếu reranker chỉ là:

\[
R(q,j)=w^\top\phi(q,j)
\]

thì một feature query-only cộng cùng một hằng số vào mọi candidate và **không thay đổi thứ hạng**.

Do đó reliability phải tương tác với bằng chứng candidate. Ví dụ:

\[
R(q,j)
=
w_1s_F(q,j)
+
w_2D_{\mathrm{BME}}s_F(q,j)
+\cdots
\]

Khi baseline shift lớn, hệ thống có thể học thay đổi giá trị của score F36 theo từng candidate.

### Candidate pool

Có hai lựa chọn.

Nếu số danh tính nhỏ, dùng **toàn bộ gallery identity**:

\[
\mathcal C(q)=\{1,\ldots,N\}
\]

đây là lựa chọn tốt nhất về recall.

Nếu gallery lớn, dùng:

\[
\mathcal C(q)
=
TopK_{V3}
\cup
TopK_{V4}
\cup
TopK_{F36}
\]

ví dụ \(K=3\) hoặc \(5\).

Trước khi train reranker, cần đo:

\[
Recall@K
=
P(y_q\in \mathcal C(q))
\]

Nếu identity thật không lọt candidate pool, reranker không thể cứu được.

### Reranker đơn giản nhất

Với dữ liệu nhỏ:

\[
R(q,j)=w^\top\phi(q,j)+b
\]

Sau đó:

\[
P(j|q)=
\frac{
e^{R(q,j)}
}{
\sum_{k\in\mathcal C(q)} e^{R(q,k)}
}
\]

Loss:

\[
L(q)=-\log P(y_q|q)
\]

Đây là dạng listwise softmax rất phù hợp vì mỗi query có đúng một identity đúng.

### Luồng train

```mermaid
flowchart LR
    DATA["Sessions"]

    CV["Leave-one-session-out"]

    BASE["Build gallery
trên train fold"]

    Q["Held-out queries"]

    EXP["Run 3 experts"]

    C["Build candidate lists"]

    PHI["Create φ(q,j)"]

    LAB["Label
1 = đúng identity
0 = sai"]

    META["OOF meta-dataset"]

    RANK["Train ranker"]

    DATA --> CV
    CV --> BASE
    CV --> Q
    BASE --> EXP
    Q --> EXP
    EXP --> C
    C --> PHI
    PHI --> LAB
    LAB --> META
    META --> RANK
```

Stacked generalization cũng dựa trên nguyên tắc học tầng hai từ đầu ra ngoài mẫu của tầng đầu, nên quy trình OOF ở đây không chỉ là chi tiết kỹ thuật mà là cách tránh leakage cơ bản. citeturn989955search0

### Tại sao hướng này hợp RoboNose

Nó xử lý được đúng các ca hiện tại.

Với Tài, F36 vote Tài, nhưng reranker còn thấy BME baseline shift và kết quả khi đổi baseline.

Với Huy, reranker không chỉ thấy `V3 top1=Huy`; nó còn thấy V4 trên preprocessing V3 và raw-CNN đều cung cấp bằng chứng bổ sung.

Với Toàn `23a4ca54`, reranker thấy raw V4 branch mạnh trong khi MLP V3 gây đảo hạng.

Với Toàn `1c4ca369`, nó có thể thấy F36 đang bị A1 chi phối mạnh và giảm độ tin cậy của bằng chứng F36 đối với candidate sai.

Đây chính là lý do tôi đặt mục tiêu minh họa của reranking ở khoảng **12–15/18 = 66,7–83,3%**. Phần trên 13/18 chỉ có thể xảy ra nếu identity đúng tồn tại trong candidate pool dù không phải Top-1 của bất kỳ expert nào. Độ phủ đã đo là 15/18 ở hợp Top-3 và 16/18 ở hợp Top-5. Đây là trần của bước lấy ứng viên, còn kết quả của reranker thực chạy nằm ở cuối file.

## Multi-Preprocessing Expert Pool kết hợp Candidate Reranking

Đây là kiến trúc mạnh nhất trong bốn hướng, bởi vì các thí nghiệm của fen cho thấy lỗi không chỉ nằm ở model, mà còn nằm ở preprocessing.

Hai mẫu Tài là ví dụ rõ nhất: đổi baseline thì cả CNN cũng đúng.

Ba mẫu Huy cũng cho thấy V4 có thể đúng nếu nhận preprocessing kiểu V3.

Nếu chỉ giữ ba expert:

```text
V3
V4
F36
```

thì ta đang ép mỗi backbone đi kèm một preprocessing cố định.

Kiến trúc mới tách hai khái niệm:

```text
PREPROCESSING × MATCHING MODEL
```

### Pool chuyên gia

Phiên bản nghiên cứu đầy đủ:

\[
3\ \text{preprocessing}
\times
3\ \text{matching heads}
=
9\ \text{expert configurations}
\]

```mermaid
flowchart TB
    RAW["Raw trial
Baseline 6×60
Exposure 6×120"]

    RAW --> P1["P1: V3 preprocessing"]
    RAW --> P2["P2: V4 preprocessing"]
    RAW --> P3["P3: Near-exposure preprocessing"]

    P1 --> E11["P1 → V3"]
    P1 --> E12["P1 → V4"]
    P1 --> E13["P1 → F36"]

    P2 --> E21["P2 → V3"]
    P2 --> E22["P2 → V4"]
    P2 --> E23["P2 → F36"]

    P3 --> E31["P3 → V3"]
    P3 --> E32["P3 → V4"]
    P3 --> E33["P3 → F36"]

    E11 --> C["Candidate evidence pool"]
    E12 --> C
    E13 --> C
    E21 --> C
    E22 --> C
    E23 --> C
    E31 --> C
    E32 --> C
    E33 --> C

    C --> R["Candidate Reranker"]

    R --> Y["Identity"]
```

Tuy nhiên, không nên mặc định deploy đủ 9 expert. Đây là **ma trận ablation** trước.

Sau khi đo tương quan lỗi, có thể giữ 4–6 expert bổ sung thông tin mạnh nhất.

Ví dụ có thể kết thúc với:

```text
E1 = V3-preprocess → V3
E2 = V4-preprocess → V4
E3 = Near-baseline → F36
E4 = V3-preprocess → V4
E5 = Near-baseline → raw ResCNN64
```

### Tại sao không chỉ chạy query qua 9 cấu hình

Gallery cũng phải qua đúng preprocessing tương ứng.

Đây là nguyên tắc cực kỳ quan trọng:

```mermaid
flowchart LR
    subgraph QUERY["Query"]
        QRAW["Raw query"]
        QP["Preprocess Pk"]
        QE["Expert Ek"]
    end

    subgraph GALLERY["Gallery"]
        GRAW["Raw enrollment"]
        GP["Cùng Preprocess Pk"]
        GE["Cùng Expert Ek"]
    end

    QRAW --> QP --> QE
    GRAW --> GP --> GE

    QE --> SCORE["Comparable score"]
    GE --> SCORE
```

Không được:

```text
query preprocessing mới
        ↓
embedding mới
        ↓
so với gallery embedding cũ
```

vì hai phía không còn nằm trong cùng một không gian biểu diễn hợp lệ.

Với F36 cũng tương tự: scaler đặc trưng phải được fit cho đúng pipeline, chỉ từ training fold.

### Cần tách riêng baseline và công thức

Không nên coi preprocessing V3/V4/F36 là ba hộp đen duy nhất.

Đối với Huy, việc đổi V4 sang preprocessing V3 thay đồng thời:

- mốc baseline;
- log hay subtraction;
- có/không chia \(\sigma\).

Do đó nên làm ablation dạng factorial:

```text
Baseline:
  mean-last30
  median60
  near-exposure

Transform:
  V3 transform
  V4 transform

Std normalization:
  OFF
  ON
```

Sau đó mới xác định yếu tố nào thật sự tạo expert diversity.

### Tránh “9 phiếu nhưng thực chất chỉ 2 bằng chứng”

V3 và V4 dùng cùng ResCNN64, và V4 còn chứa MLP checkpoint giống V3. Vì vậy các expert không độc lập.

Nếu đưa 9 score tương quan mạnh vào reranker mà không regularize, hệ thống có thể “đếm trùng” cùng một bằng chứng nhiều lần.

Reranker nên nhận thêm group identity:

```text
backbone_family = CNN / F36
preprocess_family = V3 / V4 / near
correction = raw / MLP-a / MLP-v3
```

hoặc sử dụng L2 regularization/feature grouping để hạn chế một họ CNN áp đảo chỉ vì xuất hiện nhiều nhánh.

### Kiến trúc inference cuối cùng

```mermaid
flowchart TB
    Q["Query raw trial"]

    Q --> PRE["Generate selected
preprocessing variants"]

    PRE --> POOL["Expert pool
4–6 cấu hình sau ablation"]

    POOL --> SCORES["Score mọi identity
trong gallery"]

    SCORES --> UNION["Candidate pool
Top-K union hoặc toàn gallery"]

    Q --> REL["Reliability diagnostics
baseline shift
std
channel dominance
MLP sensitivity"]

    UNION --> BUILD["Build φ(q,j)"]
    SCORES --> BUILD
    REL --> BUILD

    BUILD --> RANK["Listwise reranker"]

    RANK --> P["P(identity | query)"]

    P --> DEC["Top-1"]

    P --> REJ["Optional reject
unknown / low confidence"]
```

Nếu hệ thống cần open-set, tầng cuối không nên luôn ép chọn một người. Có thể thêm ngưỡng reject dựa trên score/rank confidence đã hiệu chuẩn. Calibration đặc biệt quan trọng khi score được dùng như xác suất hoặc để đặt ngưỡng quyết định. citeturn989955search4turn989955search5

## So sánh bốn kiến trúc và phương án triển khai

| Hướng | Nó học cái gì? | Có thể cứu trường hợp nào? | Trần lý thuyết với thông tin hiện có | Độ phức tạp |
|---|---|---|---|---|
| **Dynamic Model Selection** | Model nào đáng tin cho query | Khi ít nhất một Top-1 đúng | 13/18 nếu chỉ chọn Top-1 hiện tại | Thấp |
| **Mixture of Experts** | Trọng số expert theo query | Khi nhiều expert cùng có bằng chứng | Có thể >13/18 nếu score phụ trợ cứu candidate đúng | Trung bình |
| **Candidate Reranking** | Identity nào có bộ bằng chứng tốt nhất | Khi identity đúng nằm trong candidate pool | Hợp Top-3 đạt 15/18 và Top-5 đạt 16/18 theo UUID | Trung bình |
| **Multi-Preprocessing + Reranking** | Cả biểu diễn đầu vào lẫn candidate evidence | Lỗi baseline + lỗi model + lỗi score | Hợp Top-1 của 9 tổ hợp là 14/18. Top-3 và Top-5 giữ 15/18 và 16/18. | Cao |

Các con số mục tiêu minh họa nên được đọc như sau:

| Hướng | Mục tiêu thử nghiệm minh họa |
|---|---:|
| Fixed fusion hiện tại | 10/18 = **55,6%** |
| Dynamic Model Selection | **11–12/18 = 61,1–66,7%** |
| Mixture of Experts | **11–13/18 = 61,1–72,2%** |
| Candidate Reranking | **12–15/18 = 66,7–83,3%** |
| Multi-Preprocessing + Reranking | **13–16/18 = 72,2–88,9%** |

Đây **không phải confidence interval, không phải xác suất dự báo và không phải kết quả đã chạy**. Không có đủ dữ liệu để gán một ước lượng thống kê đáng tin cho bốn kiến trúc. Các khoảng trên chỉ là mục tiêu kỹ thuật dựa trên pattern lỗi mà fen đã quan sát. Hard selector bị ràng buộc rõ bởi oracle Top-1 = 13/18; các hướng khác chỉ có thể vượt mức đó nếu identity thật tồn tại trong score/candidate pool.

Về thứ tự triển khai, tôi sẽ không bắt đầu bằng MoE. Tôi sẽ triển khai **Candidate Reranking tối giản** trước vì nó cho phép kiểm tra giả thuyết chính mà không sửa backbone:

```text
V3 score/rank
V4 score/rank
F36 score/rank
       ↓
Candidate vector
       ↓
Logistic/Listwise Reranker
       ↓
Identity
```

Nếu nó vượt fixed fusion rõ ràng trên out-of-session validation, bước tiếp theo mới bổ sung:

```text
baseline reliability
V4 branch scores
F36 channel contributions
MLP sensitivity
```

Sau đó mới mở rộng thành:

```text
Multi-Preprocessing Expert Pool
              +
Candidate Reranker
```

Training meta-model phải dùng prediction **out-of-fold theo session**, vì stacked generalization được xây dựng trên chính nguyên tắc sử dụng dự đoán ngoài mẫu của các base learner để học tầng kết hợp. citeturn989955search0turn989955search3

Bộ 18 lượt ngày 1–4/12 đã được dùng nhiều lần để phát hiện mẫu lỗi, lựa chọn baseline, xem tác động A1/BME và hình thành các kiến trúc trên. Vì vậy nó không còn phù hợp làm test cuối hoàn toàn độc lập. Nên dùng archive trước đó để tạo meta-dataset bằng leave-one-session-out hoặc GroupKFold, chọn kiến trúc bằng nested validation, rồi giữ một hoặc nhiều phiên hoàn toàn mới cho đánh giá cuối.

**Nếu chỉ chọn một kiến trúc cuối cùng để phát triển**, tôi chọn:

\[
\boxed{
\text{Multi-Preprocessing Expert Pool}
+
\text{Candidate Reranking}
}
\]

Lý do không phải vì nó “phức tạp nhất”, mà vì nó khớp trực tiếp với bằng chứng hiện có: Tài sai do baseline, Huy phụ thuộc preprocessing, Toàn `23a4ca54` thể hiện giá trị riêng của kiến trúc V4, còn `1c4ca369` cho thấy score F36 có thể bị một kênh thống trị. Một tầng chỉ cộng phần trăm không nhìn thấy bất kỳ cơ chế nào trong số đó; một reranker nhận **candidate evidence + reliability + preprocessing diversity** thì có thể học chính những điều kiện làm từng bằng chứng trở nên đáng tin hoặc đáng nghi.

## Kết quả triển khai và đối chiếu với đề xuất

**Cập nhật 10/12/2026.** Đã train bốn hướng offline trên 47 truy vấn OOF lấy từ archive 68 lượt tháng 11. Mỗi fold giữ riêng ngày đánh giá và loại các phiên trùng khỏi gallery và phần fit tiền xử lý. Tầng fusion chấm toàn bộ gallery theo **UUID lượt đo**. Khi có nhiều UUID cùng người, loss listwise cộng xác suất của tất cả UUID cùng người. Checkpoint CNN và MLP nền được giữ cố định trong quá trình thử nghiệm.

| Hướng | Code đã chạy | Hardware tháng 11 | Khác phiên 1–4/12 | Xác minh 4/12 |
| --- | --- | ---: | ---: | ---: |
| 1. DMS | Linear 7 → 3, sigmoid độc lập, binary cross-entropy, chọn expert có logit cao nhất | 9/13 | **6/18** | 1/4 |
| 2. MoE | Linear 7 → 3 → softmax, học trọng số theo query bằng loss listwise | 9/13 | 5/18 | 1/4 |
| 3. Candidate Reranking | Linear 6 → 1 trên ba điểm Z và ba nghịch đảo hạng. Bản 10 biến thêm thông tin V4, A1 và BME. | 9/13 | 5/18 | 1/4 |
| 4. Multi-Preprocessing + Reranking | 3 mốc/công thức ghép với 3 model thành 9 pipeline. Linear 17 → 1 nhận đặc trưng ứng viên, điểm ghép chéo và CNN chạy nền sát exposure. | 6/13 | 4/18 | 1/4 |

**Điều chỉnh so với thiết kế ban đầu.** DMS dùng ba sigmoid vì một lượt có thể có nhiều expert đúng. MoE dùng gate tuyến tính để phù hợp số query nhỏ. Đối sánh dùng UUID, còn nhãn người dùng để xác định các hàng đúng trong loss và khi báo cáo Top-1. Ma trận 9 pipeline đã chạy là phép ghép ba profile tiền xử lý hiện có với ba model. Ma trận factorial tách riêng mốc nền, loại biến đổi và phép chia độ lệch chuẩn vẫn là đề xuất mở rộng. Ngưỡng từ chối người ngoài gallery cũng thuộc phạm vi thử nghiệm sau.

**Vì sao kết quả thấp hơn mục tiêu minh họa.** Trong các truy vấn OOF có 21 lượt chỉ V3 đúng, 1 lượt chỉ Features36 đúng và 0 lượt chỉ V4 đúng. Gate MoE dồn khoảng 99% trọng số về V3 khi chấm tháng 12. Mở archive thêm 13 lượt cuối tháng 11 vẫn đạt 5/18 với MoE, trọng số V3 khoảng 97,6%. Đối chiếu cả 54 UUID đứng đầu của ba model gốc trên 18 lượt đều khớp benchmark trước. Code, checkpoint và kết quả từng query được lưu riêng. [Code bốn hướng](scripts/benchmark_learned_ensemble.py) · [Checkpoint](models/ensemble/learned_fusion/checkpoint.pt) · [Kết quả](models/ensemble/learned_fusion/results.json)

**Biến thể theo hướng 3 và 4 đã cải thiện kết quả khảo sát.** Giữ điểm gộp của cả ba model và chỉ xếp lại UUID khi CNN nền sát exposure và Features36 cùng đứng đầu, đồng thời bỏ BME làm Features36 đổi ứng viên dẫn đầu. **Gallery Z + BME** đạt **10/13 · 11/18 · 4/4**. **Fixed Z + BME** đạt **7/13 · 12/18 · 4/4**. Cả hai sửa cùng hai lượt Tài. Gate giới hạn trọng số đạt 8/18 và đạt 10/18 khi thêm kiểm tra BME. Vì hai ca Tài đã góp phần hình thành quy tắc, các mức 11/18 và 12/18 là kết quả khảo sát. [Ảnh kiến trúc, công thức và kết quả BME](KIEN_TRUC_GALLERY_Z_VA_FIXED_Z_BME.md) · [Code bản BME](scripts/benchmark_robust_ensemble.py) · [Báo cáo chính](KE_HOACH_TICH_HOP_3_ENSEMBLE_WEB_DEV.md)
