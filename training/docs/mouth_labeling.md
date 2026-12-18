# Gắn nhãn khẩu hình cho Module 2.2B

## Thu thập

Thí điểm với 12 người tự nguyện. Với mỗi người, ghi 6 âm, mỗi âm 3 lần theo hướng dẫn và 3 biến thể, dự kiến 432 clip trước lọc. Số lượng này dùng để thử quy trình. Chưa đủ cơ sở khẳng định có thể chấm chính xác cho mọi người học.

1. Thống nhất mục đích và thời hạn lưu với người tham gia. Dùng mã người nói ổn định, tránh tên thật trong tên tệp. Giữ video và dữ liệu cá nhân ở thư mục cục bộ được bỏ qua trong Git.
2. Mỗi clip ghi một lần thực hiện một âm. Quay chính diện, thấy rõ môi trong suốt đoạn, giữ cả pha khép lẫn pha mở. Trộn thứ tự ghi giữa các âm và biến thể. Ghi cả lỗi tự nhiên. Không coi biến thể cố ý là nhãn lỗi mặc định.
3. Chạy Module 1 và kiểm tra hình ảnh gốc. Nếu mất dấu, bị che, tệp lỗi hoặc góc quay không thể đánh giá, đánh dấu uncertain kèm lý do. Giữ riêng các clip này để thử cơ chế từ chối.
4. Hai người xem độc lập cùng tập clip, biết âm đích nhưng không biết yêu cầu biến thể và dự đoán máy. Xem video tắt âm ở tốc độ thường, sau đó xem chậm để ghi mốc. Đánh dấu thời gian tính từ đầu clip theo mili giây.

## Tiêu chí quan sát

| IPA | Động tác cần xem | Mã lỗi có thể dùng |
|---|---|---|
| iː | Môi kéo ngang nhẹ, không chúm rõ | excess_rounding, limited_spread |
| uː | Môi thu hẹp và tròn | limited_rounding, excess_spread |
| ɑː | Miệng mở rộng | limited_opening |
| ɔː | Độ mở kết hợp môi tròn | limited_opening, limited_rounding |
| p | Hai môi khép rồi mở lại | missing_closure, missing_release |
| m | Hai môi duy trì khép | missing_closure, early_release |

Đánh giá theo hành động nhìn thấy trong clip và tiêu chí chuyên môn đã thống nhất. Không dùng khoảng phân vị của một người làm chuẩn chung. Không kết luận về âm thanh, vị trí lưỡi, luồng hơi hoặc cộng hưởng mũi. Nếu thiếu pha quan trọng do cắt mất hình, chọn uncertain.

## Ghi và duyệt

Sao chép [mouth_labels.csv](mouth_labels.csv) vào thư mục riêng dưới training/data/collected. Mỗi dòng là nhận xét của một người duyệt về một clip. Dùng cùng clip_id cho các lần duyệt. source_id là SHA-256 của video. start_ms và end_ms tính từ đầu video nguồn. evidence_start_ms và evidence_end_ms tính từ đầu đoạn, phải nằm trong khoảng thời lượng đoạn. Dùng IPA không kèm dấu gạch chéo.

- acceptable khi động tác môi phù hợp với tiêu chí quan sát, để trống error_tags.
- needs_adjustment khi có lỗi quan sát được, ghi ít nhất một mã lỗi và khoảng thời gian làm bằng chứng. Ngăn cách nhiều mã bằng dấu |.
- uncertain khi thiếu bằng chứng, ghi lý do trong notes.
- review_status nhận pending cho từng nhận xét ban đầu. Tính tỷ lệ đồng thuận theo âm trước khi hòa giải. Sau khi xử lý bất đồng, thêm đúng một dòng approved cho mỗi clip với reviewer_id của người chốt. Không xóa hai dòng ban đầu.

## Điều kiện dùng cho huấn luyện

Dùng dòng approved. Chỉ hai lớp acceptable và needs_adjustment đi vào huấn luyện nhị phân. Giữ uncertain cho đánh giá khả năng từ chối. Chia nhóm theo speaker_id trước khi xây mẫu và chuẩn hóa. Với 12 người thử nghiệm, có thể giữ riêng 3 người cho test cuối, dùng kiểm định theo nhóm trên 9 người còn lại. Kiểm tra không có clip trùng, không có người xuất hiện ở cả hai phía và có đủ hai lớp theo âm trước khi phân tích. Không dùng kết quả 2.2A để điền nhãn.
