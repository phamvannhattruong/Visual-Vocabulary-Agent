# Bộ tạo dữ liệu khẩu hình

Công cụ riêng để đánh dấu các đoạn IPA trong video và trích xuất điểm mốc môi bằng MediaPipe. Video được gửi đến tiến trình Python trên cùng máy khi xuất dữ liệu. Lần xuất đầu cần Internet để tải mô hình; các lần sau có thể dùng tệp đã lưu trong bộ nhớ đệm.

## Chạy công cụ

Mở terminal tại thư mục gốc của repo. Nếu môi trường Python hiện tại đã có các thư viện bên dưới, chạy thẳng lệnh thứ hai.

```powershell
python -m pip install -r training/tools/mouth_dataset/requirements.txt
python training/tools/mouth_dataset/app.py
```

Mở [http://127.0.0.1:8766](http://127.0.0.1:8766). Có thể truyền `--port` khi cần đổi cổng.

1. Chọn file video. MP4 H.264 hoặc WebM phù hợp cho trình phát trên trình duyệt.
2. Kéo trên thanh thời lượng dưới video để chọn khoảng bắt đầu–kết thúc. Bạn cũng có thể đặt hai mốc tại vị trí đang phát bằng các nút bên dưới thanh hoặc phím **[** và **]**.
3. Chọn âm IPA, nhập mã người nói và từ mẫu nếu có. Dùng **Nghe lại đoạn** để kiểm tra rồi bấm **Lưu đoạn**. Có thể thêm nhiều đoạn cho cùng một âm và mở lại mỗi đoạn để sửa.
4. Bấm **Trích dữ liệu và tải ZIP**. Công cụ đọc lại video theo các mốc đã lưu, chạy Face Landmarker trên CPU rồi tải xuống `mouth_dataset.zip`.

Các đoạn đã lưu được giữ trong trình duyệt. Để tiếp tục, mở cùng địa chỉ từ cùng trình duyệt và chọn lại tệp gốc. Giữ bản ZIP để sao lưu dữ liệu đã xuất.

## Dữ liệu xuất

- `segments.csv` chứa một dòng mỗi đoạn với mã người nói, IPA, từ mẫu, mốc bắt đầu và kết thúc, số khung hình và số khung theo dõi được. `source_id` là SHA-256 của video.
- `mouth_frames.jsonl` chứa một dòng mỗi khung hình có mốc trong khoảng `[start_ms, end_ms)`. `timestamp_ms` tính từ đầu video, còn `relative_ms` tính từ đầu đoạn. Điểm mốc môi là cặp tọa độ ảnh chuẩn hóa `[x, y]` theo chỉ số landmark MediaPipe. Các tỷ lệ độ mở và độ rộng dùng khoảng cách giữa hai khóe mắt ngoài làm chuẩn.
- Các khung `no_face`, `multiple_faces`, `invalid_landmarks` và `corrupt_frame` được giữ lại với số đo rỗng. Kiểm tra những đoạn có `tracked_frames = 0` trước khi dùng làm mẫu.

Nên bắt đầu với vài đoạn rõ vùng miệng, kiểm tra mốc và tệp xuất rồi tiếp tục với phần còn lại của video. Với dữ liệu từ nhiều người, dùng một mã ổn định cho mỗi người để có thể chia tập kiểm thử theo người nói.
