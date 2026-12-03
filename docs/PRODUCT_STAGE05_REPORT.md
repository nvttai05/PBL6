# Product Stage 5 — AI Adapter

Ngày 02/12/2026. **Hoàn thành interface/worker/API/UI/MOCK; chưa tích hợp AI thật.**

Interface get_model_status/prepare_reference/verify/identify/detect_coffee trong `services/ai.py`; adapter chọn bằng config unconfigured/mock/plugin. Không tự chọn model, train, embedding/distance/threshold hoặc sửa artifact cũ. Status từng task độc lập; mặc định MODEL_NOT_CONFIGURED.

Chỉ nhận sample COMPLETE/finalized/DB committed, kiểm UUID/path/hash, truyền raw/metadata/intervals/protocol/config/QC. Gallery lọc mode + owner query + consent + reference active, bỏ self/hash trùng. Job nền queue16 không chiếm trạm, có idempotency và kết quả riêng cho từng lần chạy. Kết quả lưu model/preprocessing version, query hash, reference snapshot; consent/reference kiểm lại khi commit.

MOCK có synthetic=true và nhãn rõ trên web, không có score/threshold giả. Hardware mode từ chối mock. Timeout mặc định30 giây đánh FAILED, chặn nhận job mới khi thread plugin kẹt; không spawn tiếp vô hạn. Backend restart đánh fail job dở, không tự chạy lại. Shutdown đóng trạm trước khi chờ AI.

Đã kiểm chuẩn bị reference, verify mới/cũ/nhiều lần, identify, coffee độc lập, MODEL_NOT_CONFIGURED, NO_REFERENCE, hash sai, consent thu hồi và plugin chậm/timeout vẫn không chặn thu lượt mới. Browser đã chạy các nhánh MOCK. Không đánh giá accuracy hoặc nhận diện thật.

Hợp đồng/ví dụ tích hợp: [PRODUCT_AI_INTEGRATION.md](PRODUCT_AI_INTEGRATION.md). Giới hạn: plugin là code tin cậy trong cùng process; thread timeout không hard-kill native model, cần kiểm tải/hiệu năng thực khi tích hợp model thật.
