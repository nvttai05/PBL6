# Tích hợp V3, V4 và Features36 vào web RoboNose

**Ngữ cảnh duy nhất cho task ensemble · 10/12/2026.** Mục tiêu là xếp hạng mẫu đăng ký bằng điểm gộp từ ba model trên cùng kho ứng viên. Checkout `feature/web_system` đã có engine và benchmark offline. Dropdown/worker E1–E3 của bản partner trong ảnh chưa có trong source đã kiểm tra ở checkout này.

## 1. Cấu hình đã chốt để thử

| Nhánh | Đầu vào và điểm gốc |
| --- | --- |
| **V3** | Trung bình 30 giây cuối BASELINE. Log tỷ số riêng A0/A2/A3 và BME gas, trừ nền ở A1/RH. Tắt lọc. MLP hiệu chỉnh → ResCNN64 → cosine. |
| **V4** | Trung vị 60 giây BASELINE. Trừ nền điện áp/RH, log tỷ số gas, chia cho độ lệch chuẩn BASELINE. Ba nhánh ResCNN64 gộp cosine **60/20/20**. Có bản bàn giao tắt lọc và bản **MA3 lặp biên** ở nhánh lọc được mô phỏng theo mô tả của partner. |
| **Features36** | Trung vị 30 giây sát EXPOSURE nếu có ≥24 điểm hợp lệ cùng đường khí, nếu thiếu thì dùng trung vị 30 điểm cuối BASELINE. Biến đổi và chia theo nền như V4 → 36 đặc trưng → **âm khoảng cách Euclid**. |

**Ứng viên E3 chung cho hai bản V4 là Gallery Z-score, trọng số 15% V3 / 57% V4 / 28% Features36.** Giữ **1/3 mỗi nhánh với Gallery Min-Max** làm đối chứng. Nếu chỉ dùng V4 bàn giao tắt lọc, ứng viên có Top-1 cao nhất là **Fixed Z-score 8/66/26**. Đây là preset khảo sát. Kết quả MA3 mô phỏng cần so khớp với code partner trước khi kết luận về web.

## 2. Fusion và hợp đồng web

```text
query + gallery chung → V3, V4, Features36 → 3 cột điểm theo cùng UUID
→ cân thang mỗi cột → điểm gộp theo UUID → xếp hạng giảm dần
z_m = (score_m − mean_m) / std_m
E3 = 0,15 × z_V3 + 0,57 × z_V4 + 0,28 × z_F36
```

- **E1 `ensemble_vote`** mỗi nhánh bỏ một phiếu khi có Top-1 duy nhất. Cần từ 2/3 phiếu cho cùng UUID. Thiếu đa số trả `NO_CONSENSUS`.
- **E2 `ensemble_rank`** dùng RRF với `k=60` và trọng số đều làm đối chứng. Đồng điểm dùng hạng trung bình. Borda và các giá trị `k` khác thuộc khảo sát offline.
- **E3 `ensemble_score`** gộp điểm sau chuẩn hóa. Gallery Z-score tính mean/std riêng từng cột trên kho đang xét. Cột gần hằng góp 0 và thay gallery có thể đổi kết quả. Fixed Z-score dùng mean/std fit trên tháng 11, ghép đúng artifact/model/filter. Thiếu hoặc sai thông số thì báo preset không khả dụng. Trọng số bên ngoài E3 tách riêng với **60/20/20** bên trong V4.
- Fusion theo **UUID lượt đo**. Backend chọn preset có version từ whitelist và chốt preset, checkpoint, hash khi enqueue. Query lỗi thì dừng job. Ứng viên lỗi dữ liệu ở một nhánh bị loại khỏi cả ba, với lý do theo nhánh. Chặn tự đối sánh và UUID/hash raw trùng. Lỗi nội bộ hoặc thiếu artifact báo lỗi job. Một ứng viên báo `INSUFFICIENT_COMPETITION`. Hai mẫu đứng đầu đồng điểm báo `TIED`.
- Tính bằng điểm chưa làm tròn. Output ghi gallery được yêu cầu và gallery hữu hiệu, điểm ba nhánh, normalization, trọng số, winner hoặc tie, mốc nền và QC theo nhánh. Dung sai đồng điểm `1e-7 + 1e-6 × max(|a|, |b|)`. UI dùng nhãn điểm xếp hạng. Chưa có ngưỡng xác minh danh tính hoặc từ chối người lạ.
- Web thêm đúng ba option E1/E2/E3, giữ model đơn và lựa chọn mặc định hiện có. Dùng một job chạy ba model trên cùng lượt, giữ queue hữu hạn và trace ở runtime riêng. Giữ phần thu dữ liệu, firmware, quyền sở hữu Serial và phần phát hiện cà phê theo luồng hiện tại.

## 3. Số liệu dùng để quyết định

Quét **5.151** bộ phần trăm nguyên tổng 100, **4** cách cân điểm và **2** phiên bản V4, tổng **41.208** cấu hình. Tập 1–4/12 có **44 lượt hợp lệ**, gồm **18 truy vấn khác phiên đủ ứng viên**, **4 truy vấn xác minh** ngày 4/12, các lượt đăng ký và lượt thiếu ứng viên đúng. Kho xác minh có 3 mẫu đăng ký Dương, Phúc, Tài. Mỗi ô ở bảng dưới ghi **khác phiên · xác minh**.

| Preset | V4 bàn giao tắt lọc | V4 MA3 mô phỏng |
| --- | ---: | ---: |
| Trọng số đều · Gallery Min-Max | 8/18 · 2/4 | 8/18 · 2/4 |
| 25/50/25 · Fixed Min-Max | 9/18 · 3/4 | 9/18 · 3/4 |
| **15/57/28 · Gallery Z-score** | **9/18 · 4/4** | **9/18 · 4/4** |
| **8/66/26 · Fixed Z-score** | **10/18 · 4/4** | 9/18 · 3/4 |

- **15/57/28** theo từng ngày 1, 2, 3, 4/12 là **3/7, 1/2, 1/2, 4/7** ở cả hai bản V4. Bản tắt lọc **8/66/26** sửa thêm lượt Toàn `1c4ca369` ngày 2/12. E1 đạt **3/18**, có winner ở **4/18**. E2 RRF `k=60` đạt **8/18, 2/4**.
- Tháng 12 đã dùng để chọn tỷ lệ. Preset chọn chỉ từ archive tháng 11 là **Fixed Z-score 32/1/67**, đạt **17/24** archive nhưng **6/18, 2/4** tháng 12. Cần khóa preset rồi chấm trên phiên thu mới trước khi đổi mặc định.
- **Có bù lỗi.** V3 **5/18**, V4 **7/18**, Features36 **8/18**. Ít nhất một nhánh đúng ở **13/18**. Trong **7 lượt chỉ một nhánh đúng**, V3 cứu 3 lượt Huy, V4 cứu 2 lượt Toàn và Features36 cứu 2 lượt Tài. Bản mix 8/66/26 giữ cả 7 lượt V4 đúng, thêm 3 lượt Huy, còn bỏ lỡ Huy `214b8fbb` và hai lượt Tài `711de148`, `72e8f501`.
- **Thử hoán đổi tiền xử lý.** Hai lượt Tài trên chuyển từ cả ba sai sang cả ba đúng khi đổi từ trung vị 60 giây sang trung vị sát EXPOSURE, giữ phép chia độ lệch chuẩn nền. Lượt Toàn `23a4ca54` vẫn chỉ V4 đúng khi cả ba dùng cùng tiền xử lý V4. Sự bù trừ đến từ cả mốc nền lẫn cách biểu diễn.
- **Thử học lại theo drift.** Giữ riêng từng ngày/phiên tháng 12, học tiếp MLP V3/V4 với CNN đóng băng và fit lại scaler hoặc metric của Features36. Ensemble đều đạt **7/18** khi chỉ fit trên các ngày tháng 12 còn lại, **8/18** khi thêm archive tháng 11, so với **8/18** của checkpoint cũ. Cả ba lần đều **2/4** xác minh. Giữ checkpoint cũ làm mốc.

## 4. Phần việc còn lại

1. **Đối chiếu checkout của partner.** Xác định commit dropdown/worker, xác nhận MA3 và hash của ba model. Chạy lại model đơn trên cùng gallery để so điểm trước khi bật fusion.
2. **Nối engine vào luồng đối sánh.** Dùng chung bước encode và score của model đơn. Thêm whitelist, snapshot preset, common gallery và renderer đúng loại điểm. Ghi trace tái lập theo job, tách khỏi writer raw. Giữ trạng thái `EXPERIMENTAL` cho cấu hình đang thử.
3. **Nghiệm thu trên phiên mới.** Cố định gallery và tiêu chí trước khi chấm. Báo Top-1/MRR khác phiên, xác minh theo người, tỷ lệ tie/thất bại và độ trễ. Bản chọn nhánh theo từng lượt bằng margin/QC mới là hướng khảo sát. Cần test riêng trước khi đưa vào ensemble.

## 5. Code và dữ liệu để chạy lại

- [Engine fusion](robonose_s3/ensemble.py) · [Test số học và tie](tests/test_ensemble.py) · [Registry web hiện tại](robonose_s3/inference.py)
- [Benchmark offline](scripts/benchmark_three_model_ensemble.py) · [Quét tỷ lệ](scripts/ensemble_weight_grid.py) · [Chẩn đoán tiền xử lý ghép chéo](scripts/diagnose_three_model_errors.py)
- [Kết quả theo UUID](runtime/ensemble/three_model_review.json) · [CSV toàn lưới](runtime/ensemble/three_model_weight_grid.csv) · [JSON preset và calibration](runtime/ensemble/three_model_weight_grid.json) · [Điểm chẩn đoán theo lượt](runtime/ensemble/three_model_diagnostics.json).

```powershell
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_three_model_ensemble
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_three_model_ensemble --weight-grid
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.diagnose_three_model_errors
```

Đã chạy engine và benchmark offline trên raw đã lưu. Regression ở vòng đánh giá có **194 bài qua** và hai fixture Qt lỗi setup do thiếu PySide6. Bản quét mới kiểm thử **16 bài ensemble/web đã qua**. Dropdown và worker của partner còn cần kiểm chứng trên đúng checkout.

## 6. Thử nghiệm bốn hướng hợp nhất có học

Đã train tầng hợp nhất độc lập trên archive tháng 11 và chạy suy luận offline trên ba tập đánh giá. Checkpoint này nằm riêng trong `models/ensemble/learned_fusion/`. So sánh dùng V3 và V4 bàn giao tắt lọc, Features36 và cùng gallery theo UUID. Ý tưởng ban đầu trình bày trong [đề xuất bốn hướng](tam%20h%E1%BB%A3p%20%2B%204%20h%C6%B0%E1%BB%9Bng.md).

```mermaid
flowchart LR
  A["Query và gallery theo UUID"] --> B["V3 / V4 / Features36"]
  B --> C["Điểm, hạng và đặc trưng độ tin cậy"]
  C --> D["1. DMS chọn một model"]
  C --> E["2. MoE gán ba trọng số"]
  C --> F["3. Reranker xếp lại ứng viên"]
  A --> G["Ba tiền xử lý × ba model"]
  C --> H["4. Reranker nhiều tiền xử lý"]
  G --> H
  D --> I["Top-1 UUID và nhãn người"]
  E --> I
  F --> I
  H --> I
```

### Dữ liệu và cách fit

- Archive có **68 lượt**. Tạo được **47 truy vấn ngoài fold** qua bảy ngày, lần lượt **5, 4, 10, 11, 8, 5, 4** lượt ngày 9, 10, 16, 17, 18, 19 và 20/11. Mỗi fold loại toàn bộ ngày giữ riêng và mọi phiên trùng với ngày đó khỏi gallery và phần fit tiền xử lý. Chỉ dùng các query có mẫu đúng người và ít nhất một người khác trong gallery.
- Trong mỗi fold, fit căn thang tín hiệu và scaler Features36 trên phần train. Sau khi sinh đủ 47 danh sách điểm, fit tầng hợp nhất bằng Adam, **250 bước**, learning rate **0,035**, phạt **L2 = 0,02**. Khi đánh giá, căn thang và scaler được fit lại từ archive. Checkpoint nền giữ cố định suốt thí nghiệm.
- Đánh giá trên **13 lượt hardware tháng 11**, **18 lượt khác phiên ngày 1–4/12** và **4 lượt xác minh ngày 4/12**. Cả ba tập đều nằm ngoài phần fit của tầng hợp nhất. Ngày 1–4/12 đã được dùng để hình thành đề xuất. Archive có **63/68 UUID hoặc hash trùng kho tham chiếu của ResCNN64**, nên OOF ở đây kiểm soát phần fit tiền xử lý và tầng hợp nhất. Mức độc lập đối với tập học checkpoint nền chưa được xác minh.

### 1. Dynamic Model Selection

- Đầu vào có **7 biến theo query** gồm ba margin Top-1/Top-2 sau Gallery Z-score, log dịch nền BME, cờ đủ nền sát exposure, tỷ trọng A1 trong khoảng cách Features36 đến ứng viên đứng đầu và cờ nhánh CNN đi thẳng đồng ý với V4.
- Chuẩn hóa 7 biến bằng thống kê OOF rồi đưa qua **Linear 7 → 3**. Dùng ba sigmoid độc lập và binary cross-entropy. Nhãn của mỗi expert là Top-1 của expert đó đúng hay sai. Khi chạy, chọn expert có logit cao nhất rồi giữ thứ hạng của expert đó.
- Trần trên ba Top-1 đã quan sát là **13/18**. DMS thực tế chọn V3 ở **17/18** và V4 đúng một lượt, cứu Toàn `1c4ca369`. Cả bốn lượt xác minh đều chọn V3.

### 2. Mixture of Experts

- Dùng cùng 7 biến đầu vào và **Linear 7 → 3 → softmax** để sinh trọng số theo query. Với ứng viên `j`, điểm gộp là `w3(q)·z3(q,j) + w4(q)·z4(q,j) + wF(q)·zF(q,j)`. Ba cột điểm đều được Gallery Z-score.
- Loss xếp hạng theo danh sách là `logsumexp(score mọi UUID) − logsumexp(score các UUID đúng người)`. Mọi query có trọng số huấn luyện bằng nhau, kể cả khi kích thước gallery khác nhau.
- Trên 18 lượt khác phiên, trọng số trung bình vào V3 khoảng **99%**. Top-1 trùng V3 trên cả 18 lượt. Gate học được ít đa dạng trên tập fit hiện tại.

### 3. Candidate Reranking

- Chấm **toàn bộ gallery** theo UUID. Bản cơ sở có **6 biến mỗi ứng viên** gồm ba điểm Gallery Z-score và ba nghịch đảo thứ hạng. **Linear 6 → 1** sinh điểm, huấn luyện bằng loss listwise nhiều UUID đúng như MoE.
- Đối chứng **Linear 10 → 1** thêm chênh điểm chuẩn hóa của nhánh CNN đi thẳng so với V4, điểm đóng góp của A1 vào khoảng cách Features36, tương tác điểm Features36 với độ dịch nền BME, và tương tác với tỷ trọng A1 của ứng viên Features36 đứng đầu. Bốn biến đều tính được khi chạy trên query chưa biết nhãn.
- Hai ranker đều giữ đúng cùng 5 lượt Huy như V3 trên 18 lượt tháng 12. Các hệ số lớn nhất ở bản cơ sở thuộc về điểm V3 và nghịch đảo hạng V3. Thêm biến chẩn đoán chưa giúp đảo đúng thứ hạng cho các lượt Tài và Toàn.

### 4. Multi-Preprocessing và Candidate Reranking

- Chạy đủ **9 cặp** từ `mean30/log_a023`, `median60/std_base`, `pre30/std_base` nhân với V3, V4 và Features36. Mỗi query và mọi UUID trong gallery đều qua cùng pipeline của từng cặp. Căn thang và scaler được fit riêng theo pipeline.
- Ranker **Linear 17 → 1** nhận 10 biến từ ranker mở rộng, thêm điểm CNN đi thẳng trên nền sát exposure và 6 điểm của các cặp ghép chéo. Bốn cột CNN ghép chéo chia 2, hai cột Features36 ghép chéo chia căn 2 để giới hạn tổng ảnh hưởng theo nhóm khi dùng L2.
- Trong kiểm tra độ phủ trước khi train, hợp Top-1 tăng từ **13/18 lên 14/18** khi mở từ 3 lên 9 cặp. Hợp Top-3 vẫn **15/18**, Top-5 vẫn **16/18**. Ranker 17 biến đạt **4/18**, giảm một lượt Huy so với V3. Độ phủ tăng ở Top-1 oracle chưa chuyển thành cải thiện dự đoán.

### Kết quả đã chạy

Mỗi ô ghi **Top-1 · MRR**. Hai preset 15/57/28 và 8/66/26 đã được khảo sát trên tháng 12 ở vòng trước. Preset 32/1/67 được chọn từ archive tháng 11.

| Phương án | Hardware tháng 11 | Khác phiên 1–4/12 | Xác minh 4/12 |
| --- | ---: | ---: | ---: |
| V3 | 9/13 · 0,8013 | 5/18 · 0,3893 | 1/4 · 0,5417 |
| V4 | 5/13 · 0,6603 | 7/18 · 0,5104 | 3/4 · 0,8750 |
| Features36 | 4/13 · 0,5026 | 8/18 · 0,5391 | 2/4 · 0,7500 |
| RRF | 7/13 · 0,7051 | 8/18 · 0,5546 | 2/4 · 0,7500 |
| Gallery Min-Max đều | 9/13 · 0,8013 | 8/18 · 0,5711 | 2/4 · 0,7500 |
| Gallery Z 15/57/28 | 10/13 · 0,8462 | 9/18 · 0,6026 | 4/4 · 1,0000 |
| Fixed Z 32/1/67 | 5/13 · 0,5923 | 6/18 · 0,4817 | 2/4 · 0,7083 |
| Fixed Z 8/66/26 | 7/13 · 0,7205 | **10/18 · 0,6263** | **4/4 · 1,0000** |
| **1. DMS** | 9/13 · 0,8013 | **6/18 · 0,4398** | 1/4 · 0,5417 |
| **2. MoE** | 9/13 · 0,8013 | 5/18 · 0,3893 | 1/4 · 0,5417 |
| **3. Reranker cơ sở** | 9/13 · 0,8013 | 5/18 · 0,3849 | 1/4 · 0,5417 |
| 3. Reranker thêm đặc trưng chẩn đoán | 9/13 · 0,7949 | 5/18 · 0,3824 | 1/4 · 0,5417 |
| **4. Multi-Preprocessing Reranker** | 6/13 · 0,6603 | 4/18 · 0,3291 | 1/4 · 0,5417 |

**Kết luận đợt train.** Trên 47 truy vấn huấn luyện OOF, V3 đúng **37/47**, V4 **12/47** và Features36 **7/47**. Có **21 lượt chỉ V3 đúng**, **1 lượt chỉ Features36 đúng** và **0 lượt chỉ V4 đúng**. Tập này có 7 lượt Toàn, 5 lượt Tài và không có lượt Huy. Đây là bằng chứng trực tiếp về sự lệch của dữ liệu dùng để học cách phối hợp. Tháng 12, V3 chỉ còn **5/18** và đúng toàn bộ ở nhóm Huy. DMS đứng đầu nhóm có học và cùng số Top-1 với preset chọn từ archive. RRF và các preset cố định đã khảo sát đạt cao hơn. Cả bốn hướng được lưu dưới dạng thí nghiệm offline. Kết quả tháng 12 chưa cho căn cứ để đưa checkpoint học được vào mặc định web.

### Code, checkpoint và kiểm tra

- [Code train và chạy lại](scripts/benchmark_learned_ensemble.py) · [Checkpoint chứa bốn hướng và một đối chứng](models/ensemble/learned_fusion/checkpoint.pt) · [Kết quả theo UUID, expert DMS và trọng số MoE](models/ensemble/learned_fusion/results.json) · [Bài kiểm tra](tests/test_learned_ensemble.py).
- Bundle trong `models/ensemble/learned_fusion/` chứa tham số của năm bản fit, scaler, tham số căn thang, mốc calibration và hash checkpoint nền. Các khóa trong `models` của checkpoint là `dms`, `moe`, `rerank`, `rerank_evidence` và `multi_rerank`. Hai bản reranker cơ sở và có thêm đặc trưng thuộc cùng hướng 3.
- Đã chạy **3 bài unittest**, trong đó bài fit/predict chạy qua cả năm bản. Nạp lại checkpoint tái lập toàn bộ **Top-1, số lượt và MRR** ở ba giao thức. Suite pytest cũ chưa chạy lại trong lượt này vì môi trường có Torch thiếu pytest.

```powershell
# Train vào thư mục mới
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_learned_ensemble --output runtime/ensemble/learned_fusion_repeat

# Chấm lại checkpoint đã lưu
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_learned_ensemble --evaluate models/ensemble/learned_fusion/checkpoint.pt

# Kiểm thử tầng hợp nhất
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m unittest discover -s tests -p test_learned_ensemble.py -v
```

### Rà soát khi kết quả tầng học thấp

- Đối chiếu **54 kết quả Top-1** của 3 model gốc trên 18 query với JSON chẩn đoán cũ. Cả 54 UUID đứng đầu đều khớp. Sai khác điểm lớn nhất khoảng **3,34 × 10⁻⁷** ở cosine V4, phù hợp với việc tính tổng có trọng số và tính tích vô hướng của embedding ghép bằng hai thứ tự số học khác nhau. Không có query đánh giá trùng UUID với archive train tầng hợp nhất. Cửa sổ nền sát exposure hợp lệ trên cả 47 query OOF và 18 query tháng 12, nên fallback không tham gia các ca này.
- Phép đối chứng MoE giữ nguyên đầu vào và cách cân điểm. **Trọng số đều trên Gallery Z-score đạt 8/18**, còn gate đã học đạt **5/18**. Bias gate lần lượt là **2,637 / −2,766 / −2,549** và mọi hệ số nhân biến theo query có trị tuyệt đối tối đa **0,025**. Gate nghiêng sẵn về V3 gần như bất kể query. Điều này phù hợp với archive OOF có 21 lượt chỉ V3 đúng và rất ít lượt mà expert khác cứu được.
- Thử mở archive qua cuối tháng 11 ngay trong bộ nhớ. Thêm **13 lượt hợp lệ** gồm 6 Phúc ngày 23/11, 3 Tài ngày 25/11, 3 tan và 1 Cúc ngày 30/11. Archive tăng từ **68 lên 81 lượt** và danh sách OOF từ **47 lên 63**. Trên cùng 18 query tháng 12, DMS **5/18**, MoE **5/18**, reranker cơ sở **5/18**, reranker có đặc trưng chẩn đoán **3/18**, multi-preprocessing **5/18**. Gate vẫn dồn khoảng **97,6%** về V3. Số query hợp lệ của hardware tháng 11 còn 3 sau khi lọc giao với archive mở rộng, nên so sánh ở đây dùng cặp giao thức tháng 12. Checkpoint bàn giao vẫn là bản đầu.
- Điểm yếu chính nằm ở mẫu huấn luyện tầng hợp nhất. Bản đầu giới hạn archive đến 20/11. Thêm các ngày cuối tháng 11 vẫn thiếu nhóm Huy và thêm ít ca thể hiện lợi thế riêng của V4 và Features36. Các phép kiểm tra hiện tại chưa phát hiện lỗi tính Top-1 hay ghép sai UUID với điểm model.

## 7. Fusion có đối chứng BME và gate giới hạn trọng số

### Cách làm

1. **Giữ preset cũ làm kết quả mặc định của từng query.** Chạy song song hai mốc Fixed Z **8/66/26** và Gallery Z **15/57/28**. Mỗi mốc có một đối chứng chỉ bổ sung kiểm tra chéo BME.
2. **Dùng hai cách biểu diễn với cùng mốc nền sát exposure.** Chạy CNN đi thẳng và Features36 trên cùng query/gallery. Chỉ xét ứng viên khi cả query và ứng viên có cửa sổ gần exposure hợp lệ. Cần ít nhất hai ứng viên đủ điều kiện.
3. **Kiểm tra BME có quyết định thứ hạng hay không.** CNN và Features36 phải có cùng một UUID Top-1 duy nhất. Với Features36, xếp lại khoảng cách sau khi bỏ sáu đặc trưng BME gas. Chỉ nâng UUID đồng thuận lên đầu khi phép bỏ BME cho một UUID dẫn đầu khác. Các UUID còn lại giữ nguyên thứ tự của preset. Thiếu điều kiện, hai bên bất đồng, hoặc hòa điểm trong kiểm tra thì giữ kết quả preset.
4. **Đối chứng A1.** Chặn đóng góp bình phương của A1 ở tổng của năm kênh còn lại, tương ứng tối đa 50% khoảng cách bình phương sau khi chặn. Dùng calibration riêng fit từ archive cho khoảng cách đã chặn. Chỉ thay điểm F36 khi bản chặn A1 đổi Top-1 và nhánh V4 độc lập cũng xếp UUID mới lên đầu.
5. **Đối chứng gate bị ràng buộc.** Fit từ 47 query OOF tháng 11. Mô hình học một hiệu chỉnh tuyến tính từ 7 biến độ tin cậy, với `w(q) = softmax(log(prior) + 0,35 × tanh(Wq + b))`. `prior` là Gallery Z 15/57/28. Chênh lệch tỷ lệ giữa bất kỳ hai trọng số, so với tỷ lệ prior tương ứng, bị giới hạn bởi `exp(0,70) ≈ 2,01`. Phạt L2 lên cả trọng số lẫn bias để tránh lặp lại hiện tượng gate gần như chọn sẵn V3.

### Kết quả

Mỗi ô ghi **Top-1 · MRR** trên cùng các gallery đã chấm ở mục 6.

| Cấu hình | Hardware tháng 11 | Khác phiên 1–4/12 | Xác minh 4/12 |
| --- | ---: | ---: | ---: |
| Fixed Z 8/66/26 | 7/13 · 0,7205 | 10/18 · 0,6263 | 4/4 · 1,0000 |
| **Fixed Z + kiểm tra chéo BME** | 7/13 · 0,7205 | **12/18 · 0,7288** | **4/4 · 1,0000** |
| Gallery Z 15/57/28 | 10/13 · 0,8462 | 9/18 · 0,6026 | 4/4 · 1,0000 |
| **Gallery Z + kiểm tra chéo BME** | **10/13 · 0,8462** | **11/18 · 0,7048** | **4/4 · 1,0000** |
| Gate giới hạn | 10/13 · 0,8397 | 8/18 · 0,5749 | 4/4 · 1,0000 |
| Gate giới hạn + kiểm tra chéo BME | 10/13 · 0,8397 | 10/18 · 0,6771 | 4/4 · 1,0000 |
| Fixed Z + A1 + kiểm tra chéo BME | 7/13 · 0,7205 | 12/18 · 0,7288 | 4/4 · 1,0000 |

Hai bản BME đổi đúng hai lượt Tài là **`711de148` từ Sơn sang Tài** và **`72e8f501` từ Huy sang Tài**. Hai lượt chọn làm tham chiếu cho nhau. Không đổi UUID thắng ở 16 lượt tháng 12 còn lại, 13 lượt hardware tháng 11 và 4 lượt xác minh. Điều kiện A1 không kích hoạt ở cả ba giao thức. Gate tránh dồn toàn bộ trọng số vào V3 theo thiết kế, nhưng vẫn kém preset Gallery Z khi chấm riêng trên tháng 12.

**Ứng viên ưu tiên tháng 12** là Fixed Z + BME. **Ứng viên cân bằng hai tập** là Gallery Z + BME, đạt cao hơn trên hardware tháng 11. Quy tắc BME được thiết kế từ các ca tháng 12 đã phân tích, nên **12/18 là kết quả khảo sát**. Hai ứng viên và gate nằm trong bundle riêng để thử offline trên phiên mới trước khi quyết định đưa vào web.

### Chạy lại và kiểm thử

- Bundle trong `models/ensemble/gallery_fixed_bme/` dùng chung scaler và các checkpoint nền sẵn có. Chọn kết quả `gallery_bme` hoặc `fixed_bme` trong JSON trả về từ lệnh replay. [Code benchmark](scripts/benchmark_robust_ensemble.py) · [Bundle riêng](models/ensemble/gallery_fixed_bme/checkpoint.pt) · [Kết quả theo UUID](models/ensemble/gallery_fixed_bme/results.json) · [Các bài kiểm thử](tests/test_robust_ensemble.py).
- Đã chạy **4 bài unittest** cho điều kiện BME, dữ liệu thiếu/hòa, chặn A1, thứ tự ứng viên và tỷ lệ trọng số gate. Nạp lại bundle tái lập Top-1, số lượt và MRR của mọi cấu hình trên ba giao thức.

```powershell
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_robust_ensemble --output runtime/ensemble/robust_fusion_repeat
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m scripts.benchmark_robust_ensemble --evaluate models/ensemble/gallery_fixed_bme/checkpoint.pt
& 'D:/PBL6/.venv/Scripts/python.exe' -B -m unittest discover -s tests -p test_robust_ensemble.py -v
```

## 8. Tổng kết bốn hướng và hai pipeline BME

| Phương án | Hardware tháng 11 | Khác phiên 1–4/12 | Xác minh 4/12 | Điểm rút ra |
| --- | ---: | ---: | ---: | --- |
| 1. Dynamic Model Selection | 9/13 | 6/18 | 1/4 | Chọn V3 ở 17/18 lượt. Lần chọn V4 cứu Toàn `1c4ca369`. |
| 2. Mixture of Experts | 9/13 | 5/18 | 1/4 | Trung bình khoảng 99% trọng số về V3. Gate giới hạn cải thiện lên 8/18. |
| 3. Candidate Reranking | 9/13 | 5/18 | 1/4 | Ranker tuyến tính cơ sở và bản thêm đặc trưng cùng đạt 5/18. |
| 4. Multi-Preprocessing + Reranking | 6/13 | 4/18 | 1/4 | Chạy 9 cặp. Hợp Top-1 đạt 14/18, nhưng ranker thực tế đứng sau preset. |
| **Gallery Z + BME** | **10/13** | **11/18** | **4/4** | Giữ năng lực của Gallery Z trên hardware tháng 11 và sửa hai lượt Tài tháng 12. |
| **Fixed Z + BME** | **7/13** | **12/18** | **4/4** | Top-1 tháng 12 cao nhất trong đợt khảo sát này. |

Trong bản BME, cả ba model vẫn chấm toàn bộ gallery. CNN chạy với nền sát exposure và Features36 chỉ đổi thứ hạng ở hai lượt Tài `711de148` và `72e8f501`. Do đó hai ứng viên hiện tại dùng ý tưởng **xếp lại từng ứng viên** của hướng 3 và **đa dạng hóa tiền xử lý** của hướng 4, với bước xếp lại theo quy tắc. **Gallery Z + BME** giữ kết quả tốt hơn trên hardware tháng 11. **Fixed Z + BME** đạt cao hơn trên ngày 1–4/12. Tập tháng 12 đã tham gia thiết kế quy tắc, nên kết quả của hai ứng viên chờ đánh giá trên phiên mới trước khi chọn mặc định web.

[Kiến trúc, hình ảnh, tiền xử lý và công thức của hai pipeline](KIEN_TRUC_GALLERY_Z_VA_FIXED_Z_BME.md) · [Đề xuất bốn hướng và đối chiếu khi triển khai](<tam hợp + 4 hướng.md>) · [Bundle bốn hướng](models/ensemble/learned_fusion/checkpoint.pt) · [Bundle Gallery Z + BME và Fixed Z + BME](models/ensemble/gallery_fixed_bme/checkpoint.pt).

### Điểm vào tiền xử lý cho sáu checkpoint

Mỗi file dưới đây nhận `--query` và `--gallery`, xử lý raw bằng tham số đã lưu rồi trả bảng xếp hạng. Query và từng ứng viên là thư mục lượt đo đã chốt chứa `raw.csv` và `metadata.json`. Truyền ít nhất hai ứng viên. Cả sáu điểm vào dùng chung [pipeline tiền xử lý và đối sánh](scripts/compare_ensemble_trials.py), bộ ResCNN64, checkpoint V3 và checkpoint V4.

| Checkpoint | File chạy từ raw |
| --- | --- |
| [DMS](models/ensemble/learned_fusion/01_dynamic_model_selection.pt) | [preprocess_dms.py](models/ensemble/learned_fusion/preprocess_dms.py) |
| [MoE](models/ensemble/learned_fusion/02_mixture_of_experts.pt) | [preprocess_moe.py](models/ensemble/learned_fusion/preprocess_moe.py) |
| [Candidate Reranking](models/ensemble/learned_fusion/03_candidate_reranking.pt) | [preprocess_candidate_reranking.py](models/ensemble/learned_fusion/preprocess_candidate_reranking.py) |
| [Multi-Preprocessing Reranking](models/ensemble/learned_fusion/04_multi_preprocessing_reranking.pt) | [preprocess_multi_preprocessing_reranking.py](models/ensemble/learned_fusion/preprocess_multi_preprocessing_reranking.py) |
| [Gallery Z + BME](models/ensemble/gallery_fixed_bme/gallery_z_bme.pt) | [preprocess_gallery_z_bme.py](models/ensemble/gallery_fixed_bme/preprocess_gallery_z_bme.py) |
| [Fixed Z + BME](models/ensemble/gallery_fixed_bme/fixed_z_bme.pt) | [preprocess_fixed_z_bme.py](models/ensemble/gallery_fixed_bme/preprocess_fixed_z_bme.py) |

Chạy từ gốc dự án bằng `python -m`, ví dụ `python -m models.ensemble.learned_fusion.preprocess_dms --query <thư_mục_query> --gallery <lượt_đăng_ký_1> <lượt_đăng_ký_2>`. Xem [lệnh PowerShell dùng mẫu đã lưu ngày 4/12](KIEN_TRUC_GALLERY_Z_VA_FIXED_Z_BME.md#7-chạy-trên-mẫu-mới-và-chạy-lại-benchmark).
