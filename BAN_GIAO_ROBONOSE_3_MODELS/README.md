# Bàn giao ba cấu hình đối sánh mùi RoboNose S3

Thư mục này chạy độc lập với repo RoboNose. Nó nhận lượt đo đã xuất, tạo biểu diễn hoặc xếp hạng các lượt ứng viên. Bộ bàn giao gồm hai checkpoint bộ hiệu chỉnh, một encoder ResCNN64 dùng chung, tham số tiền xử lý đã fit và code suy luận. Mỗi cấu hình nằm trong một thư mục riêng.

[Tiền xử lý từng bước, công thức và sơ đồ](TIEN_XU_LY_VA_SO_DO.md)

| Tùy chọn | Thư mục | Tiền xử lý và model | Kết quả benchmark |
| --- | --- | --- | --- |
| `v3` | [01_V3](01_V3/) | Trung bình 30 giây cuối BASELINE. Log tỷ số cho A0, A2, A3 và gas. Trừ nền cho A1 và RH. Tắt làm mịn. MLP V3 hiệu chỉnh baseline, sau đó ResCNN64 và cosine. | Đứng đầu điểm tổng **52,5%**. Tháng 11 đúng **17/24 archive, 9/13 hardware**. Tháng 12 đúng **5/18 khác phiên, 1/4 xác minh**. |
| `v4` | [02_V4](02_V4/) | Trung vị toàn bộ 60 giây BASELINE. Trừ nền điện áp/RH, log tỷ số gas, rồi chia cho độ lệch chuẩn BASELINE. Tắt làm mịn ở nhánh lọc. Ba nhánh ResCNN64 với trọng số điểm **60/20/20**, hai nhánh có MLP hiệu chỉnh. | Tháng 11 đúng **9/24 archive, 5/13 hardware**. Tháng 12 đúng **7/18 khác phiên, 3/4 xác minh**. |
| `features36` | [03_Features36_Euclid](03_Features36_Euclid/) | Trung vị cửa sổ 30 giây sát EXPOSURE. Công thức như V4, tắt làm mịn. Trích 36 đặc trưng rồi tính khoảng cách Euclid. | Tháng 11 đúng **2/24 archive, 4/13 hardware**. Tháng 12 đúng **8/18 khác phiên, 2/4 xác minh**. |

V3 và V4 dùng [ResCNN64 chung](shared_rescnn64/). Hai MLP của V4 và MLP của V3 đều có kiến trúc **36 → 16 → 12**. Bản `features36` trích bốn trung vị theo cửa sổ, một khoảng P90−P10 và một độ dốc trên mỗi kênh. Thư mục của bản này chứa scaler và tham số tiền xử lý đủ để tính Euclid.

Các tham số cân thang dùng 9 lượt archive tháng 11 đến 10/11. Scaler của vector 36 đặc trưng dùng 68 lượt archive tháng 11. Dữ liệu đo gốc, embedding của người dùng và kho tham chiếu huấn luyện không nằm trong gói. Bảng kết quả tháng 12 dùng các lượt ngày 1–4/12 đã dùng để so cấu hình. Cần một phiên thu mới để xác nhận điểm trước khi triển khai.

## Cách chạy

Môi trường kiểm tra là Windows, Python 3.11.9, NumPy 2.4.6 và PyTorch 2.15.0 CPU. Từ thư mục này, cài thư viện vào môi trường Python của partner.

```powershell
python -m pip install -r requirements.txt
```

Xuất các bước của tiền xử lý ra tệp NPZ mới khi cần kiểm tra từng mảng trước khi suy luận.

```powershell
python -B preprocess.py --model v4 --trial "D:/samples/query" --output "query_v4.npz"
```

Script đối sánh gọi trực tiếp cùng module tiền xử lý, nên có thể chạy từ dữ liệu raw mà không cần xuất NPZ trước.

Mỗi đường dẫn bên dưới chỉ tới **thư mục của một lượt đo** có `raw.csv` và `metadata.json`. Thay các đường dẫn mẫu bằng dữ liệu của partner.

```powershell
python -B predict.py --model v4 --query "D:/samples/query" --candidate "D:/samples/ref1" "D:/samples/ref2"
```

Đổi `v4` thành `v3` hoặc `features36` để chọn model. Để chỉ lấy vector của một lượt, chạy lệnh sau.

```powershell
python -B predict.py --model features36 --query "D:/samples/query"
```

Đầu ra là JSON. Khi đối sánh, ứng viên được xếp từ điểm cao xuống thấp. V3/V4 trả cosine. Features36 trả **âm của khoảng cách Euclid**, nên điểm gần 0 hơn biểu thị mẫu gần nhau hơn. Các điểm này dùng để xếp hạng trên kho được đưa vào lệnh. Chưa có ngưỡng xác nhận danh tính hoặc từ chối người lạ.

## Yêu cầu dữ liệu

- Lượt phải có trạng thái `COMPLETE`, schema `robonose.dataset.v1`, cấu hình phần cứng khớp với [manifest encoder](shared_rescnn64/bundle_artifact.json) và có đúng 60 điểm BASELINE cùng 120 điểm EXPOSURE ở khoảng 1 Hz. Sáu kênh là A0–A3, BME gas và RH.
- Bản Features36 ưu tiên cửa sổ sát exposure khi có ít nhất 24 điểm hợp lệ cùng đường khí. Khi cửa sổ không đạt, nó dùng trung vị 30 giây cuối BASELINE và ghi mốc đã chọn trong `baseline_reference`. Nếu tín hiệu mẫu đã ảnh hưởng đoạn chờ, mốc sát exposure có thể đổi kết quả.
- Chương trình ghi cảnh báo QC trong JSON và từ chối ứng viên trùng UUID hoặc trùng hash raw với lượt đã đưa vào cùng lần chạy. Dữ liệu đầu vào chỉ được đọc.
