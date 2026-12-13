# Chuẩn bị kiểm thử hardware product

Cập nhật AI 04/12/2026: đã có plugin model thật; dùng `plugin:product.ai_extensions.legacy_models:LegacyModelsAI` thay unconfigured khi cần test AI. Cấu hình đầy đủ và từng bước tại [PRODUCT_REAL_AI_RUN.md](PRODUCT_REAL_AI_RUN.md). Hardware vẫn chưa được chạy trong lần tích hợp này.

Phần mềm adapter đã kiểm bằng simulation và byte-protocol emulator; **chưa mở COM, bật bơm/van, nạp firmware hay kiểm thiết bị thật trong lần triển khai này**. Không dùng kết quả test phần mềm thay nghiệm thu vật lý.

## Trước khi chọn hardware mode

- Dừng web dev/terminal/dev serial monitor; chỉ một process sở hữu COM. Product chạy một Uvicorn worker, không reload, không mở hai instance cùng database/data root.
- Đối chiếu đúng board/USB/firmware hiện có bằng hồ sơ thiết bị; không suy board/flash/PSRAM từ tên ESP32-S3. Adapter giữ kiểm preflight/hello/profile của core.
- Kiểm dây, nguồn và đường khí theo target đã duyệt: TGS2602 A0, MQ3 #1 A1, MQ135 #2 A2, MQ3 #2 A3; ADS1115 5V qua BSS138 GPIO10/11, BME688 3.3V GPIO8/9; GPIO5 PWM bơm, GPIO4 van; ON/B lấy mẫu, OFF/A khí lọc. Không có phản hồi vị trí van/lưu lượng, nên UI hiển thị lệnh đã gửi, không chứng nhận cơ khí.
- Backup product khi trạm OFFLINE và giữ dữ liệu dev/model cũ riêng. Chưa đưa dữ liệu train cũ vào gallery product.

## Cấu hình do người vận hành chuẩn bị sau khi được phép thử thật

Copy `configs/product.example.json` sang `configs/product.local.json`; giữ các đường dẫn product. Đổi các trường sau **chỉ khi sẵn sàng vận hành**:

```json
{
  "mode": "hardware",
  "hardware_enabled": true,
  "serial_port": "COM_CAN_XAC_NHAN",
  "serial_kind": "native-cdc",
  "simulation_speed": 1,
  "ai_adapter": "unconfigured"
}
```

Đây là phần cấu hình cần hợp nhất vào file đầy đủ; `COM_CAN_XAC_NHAN` phải thay bằng cổng thực được kiểm tra. Không dùng COM8 từ lịch sử mà chưa xác nhận lại. UART chỉ chọn khi đúng transport vật lý; không đổi baud/USB để bỏ qua preflight. Không chọn MOCK AI trong hardware mode.

Lệnh chạy product và chọn config đã có trong `PRODUCT_RUN.md`. Hướng dẫn này chưa thực hiện lệnh chạy hardware. Khi mở server hardware, **chưa mở Serial cho tới khi admin nhấn “Mở phiên & warm-up”**. Đây là vòng đời phiên của product; hệ dev giữ nguyên hành vi cũ. Sau mở phiên, adapter preflight/log/sync/BEGIN theo core rồi bơm tự chạy PWM80. Không thêm opt-in bật bơm cho từng lượt. Có thể theo dõi trước Start và chờ warm-up theo pilot; quality không tự khóa Start vì chưa ổn định.

## Nghiệm thu tại bàn đo

1. Mở phiên admin, xác nhận hello/profile/channel map, heartbeat, writer và ACK. Kiểm trạng thái vật lý bơm 80%, van SAMPLE; không suy từ biểu đồ.
2. Thu một blank/pilot. Xác nhận BASELINE 60, WAIT_EXPOSURE 30+60 vẫn ghi raw/SAMPLE/PWM80, EXPOSURE 120, RECOVERY 60 khí lọc. Pha có deadline do MCU điều khiển; backend chỉ gửi lệnh tiếp hợp lệ sau ACK.
3. Đợi “Đã lưu”, kiểm metadata finalized/hash, thời gian hiệu lực và sample/reference trong DB. COMPLETE là đủ quy trình, QC và AI readiness riêng.
4. Thử Hủy ở nhiều pha: raw giữ, không đăng ký tham chiếu; bơm vẫn theo phiên. Thử “Kết thúc phiên an toàn”: core gửi OFF, ghi acknowledged/unknown đúng thực tế. Không coi `OFFLINE` của server là chứng cứ OFF vật lý nếu OFF ACK không được nhận.
5. Sau quy trình an toàn được người vận hành xác định, kiểm mất kết nối/ACK timeout/thoát app/watchdog. Sau fault không tự reconnect hay chạy lại; kết thúc, kiểm/reset thiết bị rồi mở phiên mới. Không vô hiệu watchdog để vượt lỗi.
6. Đối chiếu T/RH/P và BME requested/applied profile. Chưa quy đổi TGS ra ppm/Rs; chưa có hiệu chuẩn hoặc RL phù hợp. Đánh giá tính tương thích dataset WAIT90 với model sau, không tự khẳng định model cũ dùng được.

Ghi riêng lệnh, thời điểm, firmware/board/profile và kết quả từng thử thật. Chưa có biên bản hardware thì trạng thái nghiệm thu vẫn **CHƯA KIỂM**.
