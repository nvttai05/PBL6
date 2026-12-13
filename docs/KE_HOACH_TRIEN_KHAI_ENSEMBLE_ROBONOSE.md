# KẾ HOẠCH TRIỂN KHAI ENSEMBLE LEARNING CHO ROBONOSE

**Dự án:** PBL6 – RoboNose (Mũi điện tử)  
**Phạm vi:** Kết hợp ba pipeline V3, V4 và Features36 + Euclid  
**Trạng thái:** Kế hoạch triển khai tổng quan, chưa thực hiện benchmark mới.

## 1. Mục tiêu

Tận dụng tính bổ trợ giữa các mô hình để nâng cao khả năng đối sánh mùi, đặc biệt khi dữ liệu được thu ở các phiên hoặc ngày khác nhau. Xây dựng ba phương án Ensemble độc lập để khảo sát, so sánh và lựa chọn phương án phù hợp cho demo và sản phẩm.

### Nguyên tắc triển khai

- Giữ nguyên kiến trúc, trọng số, preprocessing và metric của các model hiện tại.
- Không train hoặc fine-tune thêm mạng neural; không sử dụng Stacking có huấn luyện.
- Tận dụng dataset hiện có để khảo sát ban đầu; sử dụng các lượt đo độc lập để đánh giá cuối nếu có.
- Kết hợp tại tầng đầu ra (Late Fusion), không ghi đè code hay artifact của model gốc.
- Sử dụng cùng query, gallery và quy tắc gộp hồ sơ danh tính cho mọi phương án.
- Giữ nguyên các chức năng thu dữ liệu, điều khiển phần cứng và nhận diện đang hoạt động.

## 2. Kiến trúc tổng quan

Ba pipeline cung cấp điểm đối sánh và thứ hạng ứng viên:

| Model | Biểu diễn | Metric | Hướng tốt hơn |
|---|---|---|---|
| V3 | Embedding 64 chiều | Cosine | Cao hơn |
| V4 | Embedding 192 chiều | Weighted Cosine | Cao hơn |
| Features36 | 36 đặc trưng thống kê | Euclidean | Thấp hơn |

```mermaid
flowchart TD
    A[Du lieu mau mui va QC] --> B[V3]
    A --> C[V4]
    A --> D[Features36]
    B --> E[Diem va thu hang ung vien]
    C --> E
    D --> E
    E --> F[E1 - Hard Voting]
    E --> G[E2 - Rank Fusion]
    E --> H[E3 - Weighted Score Fusion]
    F --> I[Ket qua va so sanh benchmark]
    G --> I
    H --> I
```

Tầng Ensemble sử dụng chung kết quả suy luận của ba model, tránh chạy lại model cho từng phương án khi cùng query và gallery.

## 3. Ba phương án ưu tiên

### 3.1. E1 – Hard Voting (bỏ phiếu đa số)

**Mức ưu tiên nghiên cứu:** 3 – phương án đối chứng cơ bản.

- Mỗi model đóng góp một phiếu cho danh tính Top-1.
- Nếu ít nhất hai model chọn cùng một danh tính, trả về danh tính đó.
- Nếu cả ba chọn khác nhau hoặc có đồng hạng không giải quyết được, báo chưa đồng thuận; có thể khảo sát quy tắc phá hòa riêng, được công bố trước khi đánh giá.
- Hiển thị số phiếu và kết quả từng model.

**Cơ sở lý thuyết:** Majority Voting, Ensemble Learning và Model Diversity.

**Đầu ra:** Danh tính dự đoán hoặc trạng thái chưa đồng thuận, số phiếu và kết quả từng model.

### 3.2. E2 – Rank Fusion (hợp nhất thứ hạng)

**Mức ưu tiên nghiên cứu:** 2.

- Sử dụng toàn bộ thứ hạng danh tính từ mỗi model.
- Triển khai Borda Count và Reciprocal Rank Fusion (RRF).
- Khảo sát trọng số bằng nhau và các trọng số cố định nếu cần.
- Thống nhất cách xử lý đồng hạng và danh sách ứng viên trước khi thử nghiệm.

Công thức RRF tham khảo:

$$S(i)=\sum_{m=1}^{3}\frac{w_m}{k+r_m(i)}$$

Trong đó `r_m(i)` là thứ hạng của danh tính `i` trong model `m`, `k` là hằng số dương và `w_m` là trọng số. Các cấu hình được chọn trên validation, không dùng test cuối để điều chỉnh.

**Cơ sở lý thuyết:** Rank Aggregation, Borda Count và Reciprocal Rank Fusion.

**Đầu ra:** Điểm hợp nhất thứ hạng, danh sách ứng viên và danh tính Top-1.

### 3.3. E3 – Weighted Score Fusion (hợp nhất điểm có trọng số)

**Mức ưu tiên nghiên cứu:** 1 – hướng chính.

- Quy đổi điểm Euclidean về cùng chiều đánh giá với Cosine (điểm cao hơn là tốt hơn).
- Khảo sát Min-Max và Z-score; ưu tiên đối chiếu chuẩn hóa cố định từ tập calibration/validation với chuẩn hóa theo gallery.
- Bắt đầu với trọng số bằng nhau (1/3, 1/3, 1/3), sau đó khảo sát một số bộ trọng số cố định.
- So sánh tổ hợp hai model với tổ hợp cả ba model nhằm kiểm tra mức đóng góp riêng.
- Xử lý trường hợp điểm đồng nhất hoặc scale bằng 0; không để lỗi số học ảnh hưởng kết quả.

$$S_{final}(i)=w_1S'_{V3}(i)+w_2S'_{V4}(i)+w_3S'_{F36}(i)$$

Với $w_m\geq0$ và $w_1+w_2+w_3=1$. Chọn danh tính có điểm tổng hợp cao nhất.

**Cơ sở lý thuyết:** Score-level Fusion, Score Normalization và Weighted Sum Rule.

**Đầu ra:** Điểm gốc, điểm chuẩn hóa, trọng số, điểm tổng hợp và thứ hạng danh tính.

**Lưu ý:** Khảo sát trọng số cố định không yêu cầu train thêm mạng neural. Điểm tổng hợp không phải xác suất nhận diện đúng. Min-Max theo gallery có thể phóng đại chênh lệch nhỏ và thay đổi khi gallery thay đổi.

## 4. So sánh phương án

| Tiêu chí | E1 – Hard Voting | E2 – Rank Fusion | E3 – Score Fusion |
|---|---|---|---|
| Sử dụng Top-1 | Có | Có | Có |
| Khai thác toàn bộ thứ hạng | Không | Có | Có thể suy ra |
| Khai thác độ lớn điểm | Không | Không | Có |
| Chuẩn hóa điểm | Không | Không | Có |
| Train thêm mạng | Không | Không | Không |
| Độ phức tạp | Thấp | Trung bình | Khá cao |
| Mức ưu tiên nghiên cứu | 3 | 2 | 1 |

## 5. Các giai đoạn triển khai

| Stage | Công việc tổng quan | Đầu ra |
|---|---|---|
| 01 – Complementarity Analysis | Chạy ba model trên cùng dữ liệu; khảo sát trường hợp cùng đúng, cùng sai và bù lỗi; tính Oracle Accuracy, Double Fault và Unique Correct. | Báo cáo tính bổ trợ giữa các model. |
| 02 – Ensemble Engine | Xây dựng tầng thu thập điểm, thứ hạng, danh tính và tái sử dụng kết quả suy luận; giữ độc lập với model gốc. | Module Ensemble dùng chung. |
| 03 – Implement E1/E2/E3 | Triển khai ba phương án, hỗ trợ cấu hình phương pháp, trọng số và xử lý đồng hạng. | Ba pipeline Ensemble độc lập. |
| 04 – Benchmark & Selection | Khảo sát tổ hợp hai/ba model, Borda/RRF, Min-Max/Z-score, trọng số; đánh giá cùng phiên và khác phiên. Chọn cấu hình trên validation. | Bảng benchmark và cấu hình được chọn. |
| 05 – Web Integration | Tích hợp ba lựa chọn mới vào web thu data; hiển thị kết quả tổng hợp và kết quả thành phần; không ảnh hưởng chức năng cũ. | Giao diện thử nghiệm trực tiếp. |
| 06 – Final Evaluation | Khóa cấu hình và đánh giá trên các lượt đo độc lập; đo latency, độ ổn định và mức cải thiện so với model đơn. | Báo cáo tổng hợp và đề xuất phương án sản phẩm. |

## 6. Kế hoạch khảo sát thực nghiệm

| ID | Cấu hình |
|---|---|
| B00–B03 | ResCNN64 Legacy, V3, V4, Features36 riêng lẻ |
| E01 | Hard Voting – cả ba model |
| E02 | Borda Count – cả ba model |
| E03 | RRF – cả ba model |
| E04 | Min-Max + Equal Weight |
| E05 | Z-score + Equal Weight |
| E06 | Weighted Score Fusion – trọng số cố định khảo sát trên validation |
| E07–E09 | V3 + V4; V3 + Features36; V4 + Features36 (Rank/Score Fusion) |

Các kịch bản đánh giá gồm Same-session, Cross-session và Cross-day. Cố định phiên bản model, đặc biệt phân biệt V4 CLI không lọc với V4 web MA3. Không sử dụng kết quả benchmark của phiên bản này thay cho phiên bản kia.

### Chỉ số đánh giá chính

- Top-1 Accuracy, Top-k Accuracy (k phù hợp số ứng viên) và MRR.
- Oracle Accuracy: tỷ lệ lượt đo có ít nhất một model dự đoán đúng; là tham chiếu lý tưởng cho việc chọn giữa các dự đoán Top-1, không phải accuracy Ensemble thực tế.
- Double Fault, Unique Correct và mức độ đồng thuận giữa các model.
- Ensemble Gain: accuracy Ensemble trừ accuracy model đơn tốt nhất trên cùng tập đánh giá.
- Latency và tỷ lệ lượt đo không thể đưa ra kết quả.

Đối với E1, báo chưa đồng thuận phải được thống kê riêng và tính rõ trong mẫu số đánh giá; không loại bỏ lượt khó để làm tăng accuracy. Các tham số chuẩn hóa, trọng số và quy tắc phá hòa phải được chốt trước test cuối.

## 7. Tích hợp vào web hiện tại

Giữ nguyên bốn lựa chọn model hiện tại và bổ sung ba lựa chọn Ensemble:

```text
INDIVIDUAL MODELS
  ResCNN64 – Legacy
  V3 – Baseline Corrector
  V4 – Multi-branch CNN
  Features36 + Euclid

ENSEMBLE MODELS
  E1 – Hard Voting
  E2 – Rank Fusion
  E3 – Weighted Score Fusion
```

Khi chọn Ensemble, giao diện hiển thị kết quả nhận diện tổng hợp, danh sách ứng viên, điểm hoặc thứ hạng của từng model, mức đồng thuận và cấu hình đang sử dụng. Lưu phiên bản pipeline, cấu hình fusion, query/gallery và kết quả thành phần để phục vụ khảo sát và tái lập kết quả.

Không tự động thay model mặc định của sản phẩm trước khi có kết quả đánh giá. Không thay đổi quy trình đo, firmware, dữ liệu raw hoặc các checkpoint hiện tại trong phạm vi kế hoạch này.

## 8. Kết quả mong đợi

- Có ba phương án Ensemble hoạt động độc lập trên web thử nghiệm.
- Có bằng chứng định lượng về khả năng bổ trợ giữa V3, V4 và Features36.
- Có bảng so sánh model đơn, Ensemble hai model và Ensemble ba model trên cùng giao thức.
- Xác định được phương án có hiệu quả và chi phí phù hợp nhất để tích hợp vào sản phẩm RoboNose.

Không đặt trước mức tăng accuracy khi chưa chạy benchmark. Nếu Ensemble không cải thiện hoặc làm giảm độ ổn định, giữ model đơn tốt nhất làm phương án triển khai. Trạng thái chưa đồng thuận không đồng nghĩa người lạ; chức năng xác minh và Unknown cần hiệu chuẩn riêng, nằm ngoài phạm vi triển khai ban đầu.

## 9. Cơ sở lý thuyết tham khảo

1. Dietterich, T. G. (2000). *Ensemble Methods in Machine Learning*. https://doi.org/10.1007/3-540-45014-9_1
2. Kuncheva, L. I., & Whitaker, C. J. (2003). *Measures of Diversity in Classifier Ensembles and Their Relationship with the Ensemble Accuracy*. Machine Learning.
3. Cormack, G. V., Clarke, C. L. A., & Büttcher, S. (2009). *Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods*. SIGIR.
4. Kittler, J., Hatef, M., Duin, R. P. W., & Matas, J. (1998). *On Combining Classifiers*. https://doi.org/10.1109/34.667881
5. Jain, A. K., Nandakumar, K., & Ross, A. (2005). *Score Normalization in Multimodal Biometric Systems*. https://doi.org/10.1016/j.patcog.2005.01.012
6. Vergara, A., et al. (2012). *Chemical Gas Sensor Drift Compensation Using Classifier Ensembles*. Sensors and Actuators B: Chemical.

**Tài liệu nội bộ:** `BAO_CAO_CHI_TIET_3_MODEL_ROBONOSE.md`.

---

**Phạm vi chốt:** triển khai E1, E2 và E3 theo hướng Late Fusion, không train thêm mạng. Ưu tiên nghiên cứu E3, sau đó E2; dùng E1 làm đối chứng. Các lựa chọn về chuẩn hóa, trọng số và tổ hợp model là cấu hình khảo sát, chưa phải kết quả tối ưu đã được xác nhận.
