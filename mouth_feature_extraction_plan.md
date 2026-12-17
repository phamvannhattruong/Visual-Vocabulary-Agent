# Module 1 — Trích xuất đặc trưng khẩu hình

## Mục tiêu và ranh giới

Sau khi người học kết thúc ghi hình trên `/ipa/practice`, Module 1 có thể nhận một đoạn video và trả về chuỗi đặc trưng môi có mốc thời gian cùng báo cáo chất lượng. Phiên bản đầu chạy bằng Python trên video cục bộ để kiểm thử trước khi nối API. Giữ nguyên cách ghi hình trên trình duyệt. Việc gửi video lên máy chủ cần được thiết kế riêng vì giao diện hiện cam kết lưu tạm trên thiết bị.

Một lần ghi tương ứng một âm do người học chọn. Nhãn IPA là thông tin đi kèm, không ảnh hưởng đến phép đo. Module này không xác định người học có phát đúng âm, không tự cắt ranh giới âm vị, không thực hiện DTW hay chấm điểm.

## Căn cứ trong dự án

- Dùng `training/tools/mouth_dataset/app.py` làm chuẩn cho thứ tự điểm, công thức, làm tròn, phiên bản mô hình và cách xử lý thời gian.
- ZIP hiện có 436 đoạn, 44 nhãn IPA. Cả 22.178 khung theo dõi thành công đều có 40 điểm môi và đủ 6 hệ số biểu cảm. 514 khung còn lại có trạng thái `multiple_faces`.
- Demo `training/scripts/lip_tracking_demo.py` đang dựa trên tọa độ pixel và tắt blendshape ở nhánh Tasks. Tránh lấy trực tiếp các giá trị này để so với dữ liệu đã chuẩn hóa.
- `training/scripts/analyze_mouth_dataset.py` chỉ dùng ba tỷ lệ. Giữ tương thích với script này. Bộ tham chiếu cho các đặc trưng mới thuộc bước sau.

## Hợp đồng dữ liệu phiên bản 1

Đầu vào gồm video, mã đoạn và nhãn IPA tùy chọn. Chấp nhận định dạng giải mã được bằng PyAV. Kiểm thử WebM và MP4 từ trình duyệt. Xử lý đúng chiều xoay của video trước khi lấy kích thước ảnh. Không lật theo hiệu ứng gương của khung xem trước. Giữ mốc thời gian gốc để sau này ghép âm thanh.

| Trường mỗi frame | Quy ước |
|---|---|
| segment_id, timestamp_ms, relative_ms | Mã đoạn, thời điểm tính từ đầu video, thời điểm tính từ đầu đoạn |
| width, height | Kích thước khung đã định hướng, tính bằng pixel |
| status | tracked, no_face, multiple_faces, invalid_landmarks hoặc corrupt_frame |
| landmarks | 20 điểm viền ngoài và 20 điểm viền trong. Khóa là chỉ số MediaPipe dạng chuỗi, giá trị là cặp x, y chuẩn hóa theo kích thước ảnh |
| metrics | eye_span_px, ba tỷ lệ và từ điển blendshapes. Khi frame lỗi, cả landmarks và metrics đều là null |

Tính khoảng cách Euclid sau khi nhân chênh lệch x với chiều rộng và chênh lệch y với chiều cao. Dùng giá trị chưa làm tròn trong tính toán.

| Đặc trưng | Công thức hoặc nguồn |
|---|---|
| eye_span_px | Khoảng cách hai khóe mắt ngoài 33–263 |
| mouth_width_ratio | Khoảng cách 61–291 chia cho eye_span_px |
| mouth_opening_ratio | Khoảng cách 13–14 chia cho eye_span_px |
| mouth_aspect_ratio | Khoảng cách 13–14 chia cho khoảng cách 61–291 |
| blendshapes | jawOpen, mouthClose, mouthFunnel, mouthPucker, mouthStretchLeft, mouthStretchRight |

Môi khép có thể cho độ mở bằng 0 và vẫn hợp lệ. Loại phép đo có mẫu số bằng 0, thiếu điểm bắt buộc hoặc giá trị không hữu hạn. Khi thiếu hệ số biểu cảm, giữ kết quả hình học hợp lệ và báo tên hệ số thiếu trong báo cáo. Không tự điền 0.

Báo cáo từng đoạn gồm tổng số frame, số frame theo trạng thái, tỷ lệ theo dõi, số frame thiếu hệ số, khoảng mất dấu dài nhất và cảnh báo chất lượng. Giữ ngưỡng 90% của script phân tích để gắn cờ xem lại. Không dùng ngưỡng này để kết luận phát âm sai. Video rỗng, lỗi giải mã toàn bộ hoặc thiếu mô hình có lỗi cấp đoạn riêng.

## Thứ tự triển khai

| Bước | Công việc | Điều kiện hoàn thành |
|---|---|---|
| 1. Khóa chuẩn | Viết test cho hàm đo hiện có với tọa độ tổng hợp, đối chiếu dữ liệu ZIP. Ghi nhận model SHA-256 và phiên bản thư viện khi chạy | Có giá trị mong đợi độc lập cho ba tỷ lệ và 40 chỉ số môi |
| 2. Tách hàm đo | Đặt hàm thuần trong `backend/app/services/mouth_assessment/features.py`. Tách xử lý hình học khỏi khởi tạo MediaPipe. Cho công cụ tạo dataset dùng chung, giữ cách chạy độc lập và tránh nạp dịch vụ khác | Công cụ cũ xuất đúng cấu trúc. Test hình học chạy được khi không có camera và model |
| 3. Đọc video | Trong `video.py`, dùng PyAV và Face Landmarker chế độ VIDEO, num_faces=2, bật blendshape. Một detector cho một clip. Dùng PTS thực, chỉ điều chỉnh timestamp nguyên gửi cho detector để tăng nghiêm ngặt | Video dọc, ngang và FPS biến thiên giữ đúng thứ tự. Giải phóng tài nguyên cả khi gặp lỗi |
| 4. Báo cáo | Trong `quality.py`, tổng hợp trạng thái, phát hiện thiếu dữ liệu và khoảng mất dấu. Bảo toàn frame lỗi trong chuỗi | Phân biệt không thấy mặt, nhiều mặt, hỏng ảnh và clip không đọc được |
| 5. Chạy thử | Tạo `training/scripts/extract_mouth_features.py` nhận đường dẫn video và IPA, ghi JSONL cùng báo cáo vào thư mục thử nghiệm riêng | Chạy được với clip đã ghi, không ghi đè dataset gốc. Đo thời gian xử lý và bộ nhớ trên máy thử |
| 6. Nghiệm thu | Chạy test tự động và đối chiếu thủ công các âm /iː/, /uː/, /ɑː/, /p/, /m/ | Xác nhận chuỗi đo phản ánh động tác kéo môi, chúm môi, mở hàm và khép môi. Ghi rõ giới hạn kiểm thử |

## Kiểm thử và bàn giao

- Unit test trong `tests/test_mouth_features.py` cho phép dịch chuyển, đổi tỷ lệ đồng đều, ảnh không vuông, môi khép, mất điểm, nhiều mặt và thiếu blendshape. So sánh kết quả đã làm tròn với hàm cũ trên cùng đầu vào hợp lệ.
- Test hồi quy trên ZIP để kiểm tra 436 đoạn, 22.692 frame, phân bố trạng thái và tính nhất quán giữa các tỷ lệ. Đối chiếu khoảng cách môi bằng 40 tọa độ đã làm tròn và eye_span_px đã lưu, có dung sai. ZIP không chứa hai điểm mắt hay video gốc nên không thể tái chạy detector từ ZIP.
- Test tích hợp trên video mới và video nguồn nếu có. Đối chiếu hàm cũ và mới trên cùng clip, cùng mốc đoạn, mô hình và thư viện. Kiểm tra kết quả khi có một mặt, không có mặt và hai mặt. Không đưa video cá nhân vào Git.
- Thử nghiệm đầu tiên hoàn tất khi một clip từ trình duyệt tạo được chuỗi JSONL, báo cáo chất lượng và có thể đọc bằng cùng logic phân tích với dataset. Ghi lại định dạng đã thử cùng kết quả thực tế.
- Trước khi nối giao diện, chọn xử lý trên thiết bị hoặc thiết kế luồng tải video có thông báo rõ ràng. Chỉ bắt đầu Module 2 sau khi dữ liệu từ bản ghi và dữ liệu tham chiếu dùng cùng quy ước đo.

## Chạy bản triển khai cục bộ

Từ thư mục gốc, sử dụng môi trường Python có các gói trong `training/tools/mouth_dataset/requirements.txt`. Dùng mô hình Face Landmarker do công cụ tạo dataset tải về trong `training/data/collected/mouth_dataset/face_landmarker.task`. Có thể truyền `--model` trỏ tới bản sao cùng SHA-256. CLI không tự tải model.

```powershell
.venv/Scripts/python training/scripts/extract_mouth_features.py "$HOME/Downloads/Data_44_ipa.mp4" --ipa "iː" --start-ms 225499 --end-ms 226792
.venv/Scripts/python -m unittest tests.test_mouth_features
```

Bỏ hai mốc để xử lý toàn bộ video. Mỗi lần chạy tạo thư mục mới trong `training/data/collected/mouth_trials/`. Có thể chỉ định đường dẫn mới bằng `--output`. CLI từ chối ghi đè thư mục đã có.

- `mouth_frames.jsonl` chứa một bản ghi cho mỗi khung, kể cả khung không theo dõi được.
- `segments.csv` cho phép dùng lại `analyze_mouth_dataset.py` trên thư mục kết quả. Khi xử lý đến cuối video, thời điểm kết thúc được ước lượng từ khoảng cách hai PTS cuối.
- `quality_report.json` lưu số khung theo trạng thái, tỷ lệ theo dõi, khoảng mất dấu dài nhất, hệ số thiếu, cảnh báo, phiên bản thư viện, mã băm và thời gian xử lý. Nếu đoạn kết thúc khi mất dấu, độ dài khung cuối là ước lượng.

## Kết quả đối chiếu ban đầu

Với MediaPipe 1.0.1 và PyAV 17.1.0, chạy lại đoạn đầu của từng âm /iː/, /uː/, /ɑː/, /p/, /m/, /s/ từ video có SHA-256 trùng source_id. Cả 316 bản ghi khớp ZIP sau khi đọc JSON. Có 304 khung theo dõi được và 12 khung nhiều khuôn mặt. Lần đo xuất lại sáu đoạn mất khoảng 5,2 giây, bộ nhớ đỉnh của tiến trình khoảng 166 MiB trên máy thử.

Trung vị độ rộng môi của /iː/ là 0,774 và của /uː/ là 0,353. Trung vị độ mở của /ɑː/ là 0,338 và của /m/ là 0,005. Đây là quan sát trên một video, không dùng làm ngưỡng đúng sai.

Hai clip WebM và MP4 do Chrome MediaRecorder ghi từ canvas đều giải mã được 20 khung không có mặt. Kiểm thử này xác nhận định dạng và cảnh báo chất lượng. Chưa thử webcam vật lý trên nhiều người học.
