"""Draw separate raw and processed figures and document the V5 signal path."""

import csv
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .preprocessing import KEYS, load_corrector, phase_trace, transform


CHANNELS = ("A0 · TGS2602", "A1 · MQ3 #1", "A2 · MQ135 #2", "A3 · MQ3 #2", "BME688 · Gas", "BME688 · RH")
UNITS = ("V", "V", "V", "V", "Ω", "%RH")


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def plot_signals(path, title, exposure_time, exposure, units, *, baseline_time=None, baseline=None):
    figure, axes = plt.subplots(2, 3, figsize=(13, 6.5), sharex=True, layout="constrained")
    figure.suptitle(title, fontsize=16, fontweight="bold")
    for channel, axis in enumerate(axes.flat):
        if baseline is not None:
            axis.plot(baseline_time, baseline[channel], color="#687385", linewidth=1.05, label="BASELINE")
            axis.axvline(0, color="#514e48", alpha=.6, linestyle=":", linewidth=1)
        axis.plot(exposure_time, exposure[channel], color="#0068a2", linewidth=1.2, label="EXPOSURE")
        axis.set_title(CHANNELS[channel], loc="left")
        axis.set_ylabel(units[channel])
        axis.grid(alpha=.22)
    if baseline is not None:
        axes[0, 0].legend(loc="best", fontsize=8)
    for axis in axes[-1]:
        axis.set_xlabel("Giây so với đầu EXPOSURE")
    figure.savefig(path, dpi=140)
    plt.close(figure)


def plot_mlp(path):
    figure, axis = plt.subplots(figsize=(11, 3.7), layout="constrained")
    axis.set(xlim=(0, 1), ylim=(0, 1))
    axis.axis("off")
    axis.set_title("Kiến trúc MLP V5 cuối", fontsize=17, fontweight="bold")
    heads = [(0.74, "6 offset", "#d8ebf6"), (0.50, "6 slope", "#d8ebf6")]
    boxes = [(0.13, 0.50, "48 đặc trưng nền\nchuẩn hóa + clip", "#e7edf3"),
             (0.40, 0.50, "Linear 48 → 16\nTanh", "#d8ebf6"),
             (0.64, 0.50, "Linear 16 → 12\nTanh ở các đầu ra", "#d8ebf6")]
    boxes.extend((0.88, y, text, color) for y, text, color in heads)
    for x, y, text, color in boxes:
        axis.text(x, y, text, ha="center", va="center", fontsize=11, color="#182836",
                  bbox={"boxstyle": "round,pad=.6", "facecolor": color, "edgecolor": "#496277"}, zorder=2)
    arrows = [((.22, .50), (.32, .50)), ((.48, .50), (.55, .50))]
    arrows.extend(((.72, .50), (.80, y)) for y, _, _ in heads)
    for start, end in arrows:
        axis.annotate("", xy=end, xytext=start, arrowprops={"arrowstyle": "->", "color": "#465c6d", "lw": 1.5})
    figure.savefig(path, dpi=150)
    plt.close(figure)


def plot_encoder(path, tuned):
    figure, axis = plt.subplots(figsize=(13, 4.0), layout="constrained")
    axis.set(xlim=(0, 1), ylim=(0, 1))
    axis.axis("off")
    axis.set_title("ResCNN64 trong pipeline V5", fontsize=17, fontweight="bold")
    labels = ("Tín hiệu V5\n6 × 120", "Stem Conv1d\n32 × 120", "Residual 1\n32 × 120",
              "Residual 2\n64 × 60", "Residual 3\n128 × 30", "Mean + max pool\n256",
              "Embedding head\n256 → 128 → 64", "Chuẩn L2\nCosine ranking")
    for index, label in enumerate(labels):
        x = (index + 0.5) / len(labels)
        color = "#d2ecdf" if tuned and index in {4, 6} else "#e7edf3"
        axis.text(x, .56, label, ha="center", va="center", fontsize=9, color="#182836",
                  bbox={"boxstyle": "round,pad=.44", "facecolor": color, "edgecolor": "#496277"}, zorder=2)
        if index:
            axis.annotate("", xy=(x - .055, .56), xytext=(x - .075, .56),
                          arrowprops={"arrowstyle": "->", "color": "#465c6d", "lw": 1.4})
    note = ("Khối màu xanh được cập nhật khi fine-tune" if tuned else "Trọng số ResCNN64 gốc được giữ cố định")
    axis.text(.50, .25, note, ha="center", fontsize=11)
    axis.text(.50, .12, "Đầu phân lớp 64 → 9 dùng khi học và giữ cố định. Suy luận dùng embedding 64 chiều.",
              ha="center", fontsize=10)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def plot_preprocessing(path):
    figure, axis = plt.subplots(figsize=(12, 4.6), layout="constrained")
    axis.set(xlim=(0, 1), ylim=(0, 1))
    axis.axis("off")
    axis.set_title("Tiền xử lý và hiệu chỉnh tín hiệu V5", fontsize=17, fontweight="bold")
    boxes = (
        (.09, .51, "Raw + kiểm tra\nchất lượng", "#e7edf3"),
        (.27, .74, "BASELINE\n6 × 60", "#e7edf3"),
        (.27, .28, "EXPOSURE\n6 × 120", "#e7edf3"),
        (.48, .74, "48 đặc trưng nền\nMedian · Theil–Sen · MAD", "#d8ebf6"),
        (.48, .28, "Trừ nền / log tỷ số\nScaler CNN · light3", "#d8ebf6"),
        (.72, .74, "MLP 48 → 16 → 12\nOffset + slope", "#d8ebf6"),
        (.72, .28, "Guard theo MAD\nCộng đường bù", "#d2ecdf"),
        (.92, .28, "Tensor Y\n6 × 120", "#d2ecdf"),
    )
    for x, y, label, color in boxes:
        axis.text(x, y, label, ha="center", va="center", fontsize=9, color="#182836", zorder=2,
                  bbox={"boxstyle": "round,pad=.45", "facecolor": color, "edgecolor": "#496277"})
    for start, end in (((.15,.55),(.22,.71)), ((.15,.47),(.22,.31)), ((.32,.74),(.39,.74)),
                       ((.32,.28),(.40,.28)), ((.30,.65),(.44,.37)), ((.57,.74),(.64,.74)),
                       ((.72,.64),(.72,.37)), ((.57,.28),(.64,.28)), ((.79,.28),(.88,.28))):
        axis.annotate("", xy=end, xytext=start, arrowprops={"arrowstyle": "->", "color": "#465c6d", "lw": 1.4})
    axis.text(.36, .43, "Mốc nền", ha="center", fontsize=9)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def export_examples(output, encoder, trials, checkpoint):
    saved, corrector = load_corrector(encoder, checkpoint)
    output.mkdir(parents=True, exist_ok=True)
    examples = []
    for index, trial in enumerate(trials, 1):
        folder = encoder.resolver.resolve(trial.id)
        trial_id, label = trial.id, trial.label
        directory = output / f"mau_{index:02d}"
        directory.mkdir(parents=True, exist_ok=True)
        bt, br = phase_trace(folder, "BASELINE")
        et, er = phase_trace(folder, "EXPOSURE")
        bt, et = bt - et[0], et - et[0]
        normalized, filtered, adjusted, info = transform(folder, encoder, corrector)
        x, s, y = (tensor.numpy() for tensor in (normalized, filtered, adjusted))
        plot_signals(directory / "data_goc.png", f"Mẫu {index} · {label} · dữ liệu gốc", et, er, UNITS,
                     baseline_time=bt, baseline=br)
        plot_signals(directory / "data_sau_xu_ly.png", f"Mẫu {index} · {label} · dữ liệu sau xử lý", et, y, ("Đv. chuẩn hóa",) * 6)
        write_csv(directory / "data_goc.csv", ("trial_uuid", "phase", "channel", "index", "seconds_from_exposure", "raw", "unit"),
                  ((trial_id, phase, key, t, elapsed, values[c, t], UNITS[c])
                   for phase, times, values in (("BASELINE", bt, br), ("EXPOSURE", et, er))
                   for c, key in enumerate(KEYS) for t, elapsed in enumerate(times)))
        write_csv(directory / "data_sau_xu_ly.csv", ("trial_uuid", "channel", "index", "seconds_from_exposure",
                  "x_normalized", "alpha", "s_filtered", "q_mlp", "y_final"),
                  ((trial_id, key, t, elapsed, x[c, t], .25, s[c, t], y[c, t] - s[c, t], y[c, t])
                   for c, key in enumerate(KEYS) for t, elapsed in enumerate(et)))
        examples.append((label, trial.day, trial_id, max(info["baseline_drift_pct"].values()),
                         directory.relative_to(output).as_posix(), info["warnings"]))
    plot_mlp(output / "so_do_mlp.png")
    plot_encoder(output / "so_do_rescnn64.png", bool(saved.get("encoder_adaptation")))
    plot_preprocessing(output / "so_do_tien_xu_ly.png")
    return examples


DETAILS = """## Toàn bộ tiền xử lý

### 1. Đọc và kiểm tra dữ liệu

Đọc `raw.csv` và `metadata.json` của lượt `COMPLETE`. Đối chiếu schema, cấu hình cảm biến, profile BME, PWM và tốc độ lấy mẫu với checkpoint ResCNN64. Thứ tự sáu kênh là A0 TGS2602, A1 MQ3 #1, A2 MQ135 #2, A3 MQ3 #2, điện trở gas BME688 và độ ẩm RH.

BASELINE có đúng 60 điểm, EXPOSURE có đúng 120 điểm. Khoảng lấy mẫu trong mỗi pha là `1 ± 0,1 s` và `mono_s` phải tăng trên toàn lượt. Kiểm tra `status`, `valid`, `fresh`, các cờ `new_data`, `gas_valid`, `heater_stable` cho BME688 gas và miền hợp lệ của điện áp, điện trở, độ ẩm. Lượt thiếu điểm hợp lệ hoặc có kênh điện áp/gas phẳng suốt EXPOSURE bị loại. `WAIT_EXPOSURE` chỉ hỗ trợ kiểm tra. Dữ liệu raw được đọc, không nội suy, không điền giá trị thiếu và không ghi đè.

Với mỗi kênh điện áp và gas, chỉ số drift của 30 điểm cuối baseline là `100 × max(60 × |slope OLS|, max − min) / median`. Cấu hình hiện tại ghi cảnh báo khi drift vượt 5%. Khi có ít nhất 24 dòng BASELINE hoặc WAIT_EXPOSURE trong 30 giây trước exposure, bộ kiểm tra xét drift và độ lệch của trung vị so với mốc nền nếu đoạn đó hợp lệ. Độ lệch quá 5% hoặc dữ liệu đoạn trước exposure không hợp lệ đều có cảnh báo riêng. Dòng EXPOSURE đi qua thời điểm đổi ngữ cảnh được đánh dấu.

### 2. Trừ nền và chuẩn hóa exposure

Với kênh `c`, lấy `b[c] = median(B[c,30:60])` từ 30 điểm cuối BASELINE, đánh số từ 0. Dùng điện trở dương cho tỷ số gas.

```text
d[c,t] = E[c,t] − b[c]                 A0–A3 và RH
d[c,t] = ln(E[c,t] / b[c])             BME688 gas
X[c,t] = (d[c,t] − center_CNN[c]) / scale_CNN[c]
```

`center_CNN` và `scale_CNN` lấy từ checkpoint ResCNN64, cố định khi fit MLP và suy luận. `X` có kích thước `6 × 120`.

### 3. Tạo 48 đặc trưng baseline

Đặt `L[c] = B[c]` với A0–A3 và RH. Riêng gas, đặt `L[c] = ln(B[c])`. Dùng thời gian monotonic tính bằng giây kể từ đầu BASELINE.

```text
w[c,j] = median(L[c,10j:10j+10]), j = 0..5      36 trung vị cửa sổ
k[c]   = median((L[c,j] − L[c,i]) / (t[j] − t[i]), i < j)
                                                6 độ dốc Theil–Sen
e[c,i] = L[c,i] − k[c] × t[i]
m[c]   = median(|e[c,i] − median(e[c])|)          6 residual MAD
f      = concat(flatten(w), k, m)                48 đặc trưng
z      = clip((f − mean_train) / max(std_train, 10⁻⁶), −4, 4)
```

`mean_train` và `std_train` của MLP chỉ tính từ tập học của mỗi fold. Thống kê MAD tính quanh trung vị phần dư để tách dao động khỏi xu hướng tuyến tính của nền.

### 4. Từ MLP đến tensor sau xử lý

Với `h = tanh(W₁z + b₁)` và `a = W₂h + b₂`, sáu đầu ra đầu tiên cho `o = 0,5 × tanh(a[0:6])`, sáu đầu ra kế tiếp cho `s = 0,5 × tanh(a[6:12])`. Bộ lọc `light3` dùng trọng số `[1,6,1]/8` của V3, tương đương hệ số `α = 0,25` cho mọi kênh.

```text
S[c,t] = (X[c,t−1] + 6 × X[c,t] + X[c,t+1]) / 8
S[c,0] = X[c,0] và S[c,119] = X[c,119]       giữ hai biên ở bước lọc
u[t]   = −1 + 2t/119
q[c,t] = 0,5 × (o[c] + s[c] × u[t])          |q[c,t]| ≤ 0,5
Y[c,t] = S[c,t] + q[c,t]
```

Khởi tạo lớp ra bằng 0 nên `q = 0` lúc bắt đầu học. Giới hạn `0,5` áp dụng cho phần cộng `q` sau lọc. Tensor `Y` vẫn có kích thước `6 × 120` và là đầu vào ResCNN64. `Y` đã chuẩn hóa, nên đơn vị khác dữ liệu gốc V, Ω và %RH.

### 5. Huấn luyện và cách chấm

Đóng băng ResCNN64 và truyền gradient qua encoder về MLP. Thiết lập V2 grouped dùng AdamW, LR `0,003`, batch tối đa 24, 20 epoch và seed 42. Loss dùng cross-entropy có trọng số nghịch căn bậc hai tần suất lớp, phạt độ lệch so với tín hiệu `light3` và contrastive với các lượt train khác ngày, temperature `0,15`.

```text
L = CE + 0,25 × mean((Y − light3(X))²) + 0,5 × L_contrastive
```

CNN trả embedding 64 chiều chuẩn L2. Đối sánh xếp hạng theo cosine và lấy Top-1, Macro Recall, MRR. Validation giữ riêng từng ngày. Hardware được chấm khác phiên.
"""


HISTORY = """### Kết quả các lần thử trước

Trên cùng 47 truy vấn validation và 13 lượt hardware, đối chứng V3 fit lại đạt `36/47` và `6/13`. V5 mean trước khi thêm `light3` đạt `38/47` và `6/13`. Sau lọc `light3`, V5 mean và median cùng đạt `7/13`, với MRR hardware lần lượt là `0,6821` và `0,6949`. Hai cấu hình làm mịn thích nghi cùng đạt `6/13`, nên quy trình hiện tại dùng `light3` cố định. Checkpoint V3 cũ đạt `8/13` và MRR `0,7372` trên tập này.

Trong đợt đối chiếu **1–4/12/2026**, các bản V5 mean và median **trước khi thêm `light3`** cùng đạt `3/18` Top-1 khác phiên. V3 và V4 cũng đạt `3/18`. Trong bài đăng ký–xác minh riêng ngày 4/12, mỗi cấu hình đạt `2/4`. Đây là mốc của đợt đo cũ với các checkpoint đã dùng lúc đó.

| Model đợt 1–4/12 | Top-1 khác phiên | MRR khác phiên | Đăng ký–xác minh |
|---|---:|---:|---:|
| ResCNN64 gốc | 2/18 | 0,2751 | 2/4 |
| V3 | 3/18 | 0,3017 | 2/4 |
| V4 | 3/18 | 0,3013 | 2/4 |
| V5 mean trước lọc light3 | 3/18 | 0,2919 | 2/4 |
| V5 median trước lọc light3 | 3/18 | 0,2860 | 2/4 |
"""


def write_report(output, metrics, examples):
    workspace = Path(__file__).resolve().parents[1]
    canonical = output.resolve() == workspace / "models_v5/bao_cao/final"
    path = workspace / "BAO_CAO_AI_ROBONOSE.md" if canonical else output / "BAO_CAO_MLP_V5_FINAL.md"
    original = path.read_text(encoding="utf-8") if path.is_file() else ""
    saved_benchmark = ""
    start, end = "<!-- v5-head-features:start -->", "<!-- v5-head-features:end -->"
    _, _, remainder = original.partition(start)
    body, separator, _ = remainder.partition(end)
    if separator:
        saved_benchmark = start + body + end
    variant = metrics["model_variant"]
    adapted, guarded = variant.startswith("tuned"), variant.endswith("guard")
    december = metrics["december"][variant]
    lines = ["# RoboNose — MLP V5 và tiền xử lý", "",
             f"Cấu hình chọn bằng validation tháng 11 là **`{variant}`**. Tiền xử lý dùng **median + light3** "
             "và MLP **48 → 16 → 12**. "
             + ("Checkpoint chứa bộ hiệu chỉnh MLP và trọng số hai phần ResCNN64 đã fine-tune." if adapted else
                "Checkpoint chứa bộ hiệu chỉnh MLP và dùng trọng số ResCNN64 gốc.") + " "
             + ("Đường bù được giới hạn theo độ dao động từng kênh." if guarded else "Đường bù dùng giới hạn ±0,5 của V5."), "",
             "[Checkpoint V5](model_v5_final.pt) · [Mã tiền xử lý](../../preprocessing.py) · [Mã model](../../encoder.py) · "
             "[Số liệu chấm](metrics.json)" + (" · [Khuyết điểm và bối cảnh](#khuyet-diem-v5)" if canonical else ""), "",
             "## Sơ đồ kiến trúc", "", "![Kiến trúc MLP V5 cuối](so_do_mlp.png)", "",
             "![Kiến trúc ResCNN64 trong V5](so_do_rescnn64.png)", "",
             "![Quy trình tiền xử lý V5](so_do_tien_xu_ly.png)", "",
             "```mermaid", "flowchart LR", '    R["Raw hợp lệ"] --> B["BASELINE 6 × 60"]',
             '    R --> E["EXPOSURE 6 × 120"]', '    B --> F["Median cửa sổ + Theil–Sen + residual MAD"]',
             '    F --> Z["Chuẩn hóa 48 đặc trưng"]', '    Z --> M["MLP V5"]',
             '    B --> N["Mốc trung vị 30 điểm cuối"]', '    N --> X["Trừ nền / log tỷ số + scaler CNN"]',
             '    E --> X', '    X --> S["Lọc 3 điểm"]', '    M --> Q["Đường bù offset + slope"]',
             '    S --> Y["Tensor Y · 6 × 120"]', '    Q --> Y', '    Y --> C["ResCNN64 · embedding 64D"]']
    lines.extend(["```", "", DETAILS.rstrip(), "", "### Giới hạn đường bù đã thử", "",
                  "Tùy chọn `guard` lấy `d = MAD(S)` trên 120 điểm của từng kênh exposure, rồi đặt "
                  "`budget = clip(2d, 0,02, 0,5)`. Nó nhân toàn bộ đường bù qua thời gian của kênh với "
                  "`min(1, budget / max(max|q|, 10⁻⁶))`. Median trong `guard` dùng phần tử giữa thấp hơn khi số điểm chẵn, "
                  "theo `torch.median`. Cách này giữ dạng offset + slope và giảm độ bù ở kênh ít biến thiên.", "",
                  "## Kiến trúc và quy trình của model", "",
                  "| Khối | Thao tác | Kích thước đầu ra |", "|---|---|---:|",
                  "| Đầu vào | Exposure sau tiền xử lý và MLP | `6 × 120` |",
                  "| Stem | Conv1d `6 → 32`, kernel 7, GroupNorm 8 nhóm, GELU | `32 × 120` |",
                  "| Residual 1 | Hai Conv1d, kernel 5, stride 1, nhánh tắt identity | `32 × 120` |",
                  "| Residual 2 | Hai Conv1d, kernel 5, stride 2 ở lớp đầu, nhánh tắt Conv1d `1 × 1` | `64 × 60` |",
                  "| Residual 3 | Hai Conv1d, kernel 3, stride 2 ở lớp đầu, nhánh tắt Conv1d `1 × 1` | `128 × 30` |",
                  "| Pooling | Ghép mean và max theo thời gian | `256` |",
                  "| Embedding head | Linear `256 → 128`, GELU, dropout 0,2 trong kiến trúc, Linear `128 → 64`, chuẩn L2 | `64` |",
                  "| Phân lớp khi học | `12 × cosine` giữa embedding và 9 vector lớp cố định | `9` |", "",
                  f"ResCNN64 có **{metrics['model_parameters']:,} tham số** kể cả đầu phân lớp. Các cấu hình `tuned` "
                  f"chỉ cập nhật **{metrics['tuned_parameters']:,} tham số** ở Residual 3 và embedding head. "
                  "Mỗi residual block dùng GroupNorm sau hai phép tích chập, GELU sau tích chập đầu và sau cộng nhánh tắt.", "",
                  "1. Fit MLP trong từng fold tháng 11, giữ CNN gốc cố định như bước tiền xử lý nêu trên.",
                  "2. Với nhánh `tuned`, khóa MLP, stem, Residual 1–2 và đầu phân lớp. "
                  f"Fine-tune Residual 3 và embedding head bằng AdamW, LR `{metrics['encoder_settings']['learning_rate']}`, "
                  f"{metrics['encoder_settings']['epochs']} epoch, batch tối đa 24, weight decay 0,01 và seed 42. "
                  "Dùng `eval()` để dropout tắt trong phép fine-tune.",
                  "3. Loss encoder là `CE + 0,5 × L_rank + 0,1 × L_anchor`. CE dùng trọng số nghịch căn tần suất lớp. "
                  "`L_rank = max(0, 0,15 + cosine âm khó nhất − cosine dương khó nhất)` với cặp khác phiên trong batch. "
                  "`L_anchor = mean(1 − cosine(embedding mới, embedding CNN gốc trên light3))` trên cùng lượt.",
                  "4. Chọn cấu hình trên validation giữ riêng từng ngày theo Macro Recall, rồi MRR. "
                  "Sau khi chốt, chạy suy luận cho ngày 1–4/12. Kho ứng viên và cách chấm giống nhau cho cả bốn cấu hình.", "",
                  "Suy luận đưa `Y` vào ResCNN64, chuẩn L2 embedding và xếp hạng bằng cosine. "
                  "Đợt test này đo thứ hạng trong kho ứng viên, chưa hiệu chuẩn ngưỡng từ chối người lạ.", "",
                  "## Test và đánh giá", "",
                  f"Dùng **{metrics['training_trials']} lượt từ `{metrics.get('training_source', 'archive')}` / "
                  f"{metrics['training_labels']} nhãn**. Dữ liệu ngày 1–4/12 được giữ ngoài quá trình fit và chọn cấu hình. "
                  "CNN gốc đã học trên một số ngày tháng 11 trùng fold validation. Tập tháng 12 đã xuất hiện trong phân tích trước đó, "
                  "nên đây là phép giữ riêng theo thời gian của lần huấn luyện này.", "",
                  "Tháng 12 có " + str(metrics["december_valid_trials"]) + " lượt hợp lệ, "
                  f"{len(metrics['december_excluded'])} lượt loại trước chấm và {len(december['unscored'])} lượt truy vấn thiếu ứng viên phù hợp. "
                  "Đối sánh thường chỉ dùng ứng viên khác phiên. Các lượt xác minh ngày 4/12 có kho đăng ký riêng.", "",
                  "`frozen` giữ CNN gốc, `tuned` mở Residual 3 và embedding head. Hậu tố `guard` dùng giới hạn theo MAD.", "",
                  "| Cấu hình | Top-1 validation | Macro Recall | MRR validation | Top-1 tháng 12 khác phiên | MRR tháng 12 | Xác minh 4/12 |",
                  "|---|---:|---:|---:|---:|---:|---:|"])
    for name, val in metrics["validation"].items():
        cross, verify = (metrics["december"][name][key] for key in ("cross_session", "verification"))
        marker = " **(đã chọn)**" if name == variant else ""
        lines.append(f"| `{name}`{marker} | {val['top1']}/{val['queries']} | {val['macro_top1']:.2%} | {val['mrr']:.4f} | "
                     f"{cross['top1']}/{cross['queries']} | {cross['mrr']:.4f} | {verify['top1']}/{verify['queries']} |")
    lines.extend(["", "| Ngày test | Top-1 khác phiên của cấu hình đã chọn | MRR |", "|---|---:|---:|"])
    for day, row in december["by_day"].items():
        lines.append(f"| {day} | {row['top1']}/{row['queries']} | {row['mrr']:.4f} |" if row["queries"] else f"| {day} | — | — |")
    old = metrics["hardware"][variant]
    lines.extend(["", f"Trên mốc hardware tháng 11 đã dùng trước đây, cấu hình đã chọn đạt **{old['top1']}/{old['queries']}** Top-1.",
                  "", HISTORY.rstrip(), "", start, "", "## Đồ thị của 10 mẫu tháng 12", "",
                  f"Có **{len(examples)} lượt minh họa**. Mẫu được chọn theo ngày và drift nền, có cả lượt đúng, sai hoặc thiếu ứng viên. "
                  "Ảnh gốc có BASELINE và EXPOSURE. Ảnh sau xử lý vẽ đúng 120 điểm EXPOSURE đưa vào CNN. "
                  "Cả hai dùng mốc thời gian `0 s` tại đầu EXPOSURE.", "",
                  "| Mẫu | Người | Ngày thu | Drift nền | Cảnh báo |", "|---|---|---|---:|---:|"])
    for index, (label, day, _, drift, _, warnings) in enumerate(examples, 1):
        lines.append(f"| [Mẫu {index}](#mau-{index:02d}) | {label} | {day} | {drift:.2f}% | {len(warnings)} |")
    for index, (label, day, trial_id, drift, example_dir, warnings) in enumerate(examples, 1):
        result = december["queries"].get(trial_id)
        protocol = "Xác minh với kho đăng ký" if result and result["protocol"] == "verification" else "Đối sánh khác phiên"
        outcome = (f"{protocol}. Model xếp **{result['top1']}** hạng 1 với cosine **{result['cosine']:.3f}**. "
                   f"Hạng đầu tiên của mẫu đúng là **{result['rank']}**, margin **{result['margin']:+.3f}**."
                   if result else "Lượt minh họa tín hiệu thiếu ứng viên phù hợp để tính Top-1.")
        lines.extend(["", f'<a id="mau-{index:02d}"></a>', "", f"### Mẫu {index} — {label}", "",
                      f"Ngày thu {day} · UUID `{trial_id}` · Drift **{drift:.2f}%** · {len(warnings)} cảnh báo.", "", outcome, "",
                      "**Data gốc**", "", f"![Data gốc mẫu {index}]({example_dir}/data_goc.png)", "",
                      "**Data sau xử lý**", "", f"![Data sau xử lý mẫu {index}]({example_dir}/data_sau_xu_ly.png)", "",
                      f"[CSV data gốc]({example_dir}/data_goc.csv) · "
                      f"[CSV data sau xử lý]({example_dir}/data_sau_xu_ly.csv)", "", "---", ""])
    lines.extend(["## Cách dùng", "", "Chạy từ thư mục gốc của workspace bằng môi trường Python có PyTorch.", "", "```powershell",
                  "& 'D:/PBL6/.venv/Scripts/python.exe' -B -m models_v5.final --report-only", "```", "",
                  "Dùng `--inspect <thư-mục-lượt>` để xuất tín hiệu trước/sau của một lượt. "
                  "Dùng `--clean-root data_clean` để train lại cùng pipeline và lưu kết quả dưới `runtime/v5_clean`.", ""])
    report = "\n".join(lines)
    if canonical:
        section_start, section_end = "<!-- robonose-v5:start -->", "<!-- robonose-v5:end -->"
        before, found_start, remainder = original.partition(section_start)
        _, found_end, after = remainder.partition(section_end)
        if not (found_start and found_end):
            raise ValueError(f"Missing V5 section markers in {path}")

        def root_link(match):
            label, target = match.groups()
            if target.startswith("#"):
                return f"[{label}]({target})"
            relative = (output / target).resolve().relative_to(workspace).as_posix()
            return f"[{label}]({relative})"

        report = re.sub(r"^#{1,5}(?= )", lambda match: "#" + match[0], report, flags=re.MULTILINE)
        report = re.sub(r"!?\[([^\]\n]+)\]\(([^)\n]+)\)", root_link, report)
        report = report.replace("### Test và đánh giá", '<a id="v5-test"></a>\n\n### Test và đánh giá', 1)
        report = (
            before + found_start + '\n<a id="v5"></a>\n\n' + report.rstrip()
            + "\n" + found_end + after
        )
    path.write_text(report.replace(start, saved_benchmark, 1), encoding="utf-8")
    return path
