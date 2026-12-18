# Module 2.2 — Thử nghiệm AI đánh giá khẩu hình

## Quyết định đề xuất

Thử mô hình nhỏ chạy cục bộ trước khi nối vào ứng dụng. Dùng đặc trưng từ Module 1 và giữ Module 2.1 làm mốc đối chiếu. Chưa thay đổi trang luyện, chưa gửi video tới dịch vụ ngoài. Đây là đề xuất kỹ thuật có thể điều chỉnh.

Mục tiêu cuối là đánh giá các động tác môi quan sát được khi người học luyện một âm đã chọn. Mô hình cần biết khi nào không đủ bằng chứng. Phần âm thanh và kết luận về phát âm tổng thể thuộc Module 4.

## Hai mốc có thể nghiệm thu độc lập

| Mốc | Câu hỏi | Dữ liệu | Kết quả được phép sử dụng |
|---|---|---|---|
| 2.2A | Mô hình học được gì từ các lần thực hiện khẩu hình khác nhau? | 58 đoạn thuộc sáu nhãn IPA, một mã người nói | Báo cáo phân loại nội bộ và các cặp dễ nhầm |
| 2.2B | Khi biết âm đích, có thể phát hiện lỗi môi ở người chưa từng thấy không? | Clip nhiều người có nhãn đúng, sai và chưa đủ bằng chứng | Nhận xét có kiểm chứng về động tác môi, tùy kết quả kiểm thử độc lập |

Không dùng xác suất phân loại IPA, nhãn IPA khác, hay kết quả Module 2.1 làm nhãn đúng/sai. B có thể dùng trực tiếp đặc trưng Module 1 và 2.1 dù bộ phân loại A không mang lại cải thiện.

## 1. Chuẩn bị dữ liệu và phép đo

- Cố định sáu âm /iː/, /uː/, /ɑː/, /ɔː/, /p/, /m/. Số đoạn kỳ vọng lần lượt là 10, 10, 9, 10, 10, 9. Kiểm tra nguồn bằng SHA-256 và mốc thời gian. Dùng cùng điều kiện chất lượng với Module 2.1. Ghi số lượng và nguyên nhân loại theo âm.
- Đọc samples trong mouth_reference_v2.json hoặc tạo lại từ ZIP bằng build_mouth_reference.py. Dùng dữ liệu từng đoạn. Tuyệt đối không lấy thống kê tổng hợp từ profiles đã chứa đoạn kiểm thử.
- Mỗi đoạn là một hàng. Đặc trưng ban đầu gồm trung vị độ rộng và độ mở ở nửa giữa, biên độ thay đổi độ mở, tỷ lệ thời gian khép môi, biên độ mở lại và các blendshape có đủ dữ liệu. Nếu cần biên độ thay đổi, tính từ sequence. Đánh giá riêng việc thêm blendshape so với bộ chỉ dùng hình học.
- Không đưa nhãn IPA, mã đoạn, người nói, video, thời điểm tuyệt đối, hay thứ tự ghi vào đặc trưng phân loại A. Không dùng điều kiện lọc phụ thuộc âm thật trong A. Dữ liệu thiếu được xử lý bằng quy tắc học trên tập huấn luyện và ghi rõ trong báo cáo.
- Môi trường hiện chưa có scikit-learn. Đề xuất tách phụ thuộc huấn luyện vào training/requirements-mouth-ml.txt. Giữ lệnh Module 1 và 2.1 chạy được khi chưa cài thư viện này.

## 2. Mốc A — Huấn luyện và so sánh trên 58 đoạn

1. Xây danh sách lượt thử cố định. Mỗi lượt giữ lại một đoạn, loại cả bản sao và đoạn chồng thời gian cùng video khỏi tập huấn luyện. Nếu dữ liệu không trùng thì mỗi lượt có 57 đoạn huấn luyện. Kiểm tra không có khung hình dùng chung.
2. Tái tính các mốc thống kê, mẫu đại diện, xử lý thiếu và chuẩn hóa chỉ trên phần huấn luyện từng lượt. Không dùng test_i như dữ liệu độc lập vì được trích từ chính video nguồn.
3. Dùng hồi quy logistic đa lớp có điều chuẩn làm mô hình đầu tiên. Thử SVM tuyến tính trên cùng đặc trưng và lượt chia. Cố định tham số trước khi đo. Nếu cần điều chỉnh, thực hiện trên vòng kiểm định bên trong.
4. Chạy thêm các phương pháp 2.1 trên cùng lượt chia. Đối chiếu xếp hạng gần nhất, tỷ lệ đồng hạng, macro-F1, ma trận nhầm lẫn và độ trễ suy luận. Báo riêng các lượt không đủ dữ liệu. Ghi rõ cách xử lý đồng hạng khi so với mô hình phân loại.
5. Kiểm tra độ nhạy khi dịch mốc cắt hoặc thiếu một hệ số. Giữ các biến thể trong cùng nhóm với đoạn gốc. Đo lại khi bỏ đặc trưng động để xem mô hình có dựa vào quy luật ghi hình của video nguồn hay không.
6. Lưu báo cáo theo từng lượt, phiên bản thư viện, mã băm dữ liệu, danh sách đặc trưng và cấu hình. Chỉ lưu mô hình thử nghiệm sau khi hoàn tất đánh giá. Kiểm tra dự đoán trước và sau khi nạp lại.

Mốc 2.1 hiện đã có 58/58 lượt gần nhóm cùng nhãn nhất theo trung vị hình học và Procrustes, DTW đạt 56/58. Mốc A hoàn thành khi có kết quả tái lập và giải thích được giới hạn. Không yêu cầu AI vượt 100% hoặc đưa AI vào sản phẩm nếu chưa có lợi ích.

## 3. Chuẩn bị song song cho mốc B

Đề xuất thí điểm với 12 người, mỗi người thực hiện 6 âm, mỗi âm 3 lần theo hướng dẫn và 3 lần có biến thể. Tổng dự kiến 432 clip trước lọc. Đây là quy mô thử quy trình thu và gắn nhãn. Mở rộng nếu thiếu dạng lỗi hoặc khoảng bất định còn lớn. Người tham gia đồng ý cho phép sử dụng dữ liệu. Dùng mã ẩn danh ổn định, lưu video cục bộ ngoài Git và quy định thời hạn lưu.

| Âm | Dấu hiệu có thể chú thích |
|---|---|
| /iː/ | Kéo ngang, chúm môi quá nhiều |
| /uː/ | Độ tròn và thu hẹp môi |
| /ɑː/ | Độ mở và hạ hàm |
| /ɔː/ | Độ mở kết hợp độ tròn |
| /p/ | Có pha khép và mở lại hay không |
| /m/ | Có giữ khép môi hay không |

- Ghi cả lỗi tự nhiên. Hướng dẫn thực hiện một biến thể không quyết định nhãn cuối. Trộn thứ tự ghi, tránh gắn một điều kiện ánh sáng hoặc thiết bị với riêng lớp sai.
- Tệp chú thích gồm clip_id, speaker_id, source_id, start_ms, end_ms, target_ipa, visual_label, error_tags, evidence_start_ms, evidence_end_ms, reviewer_id và trạng thái duyệt. Dùng ba nhãn acceptable, needs_adjustment, uncertain.
- Hai người đánh giá độc lập một tập chung theo tiêu chí đã thống nhất, không xem dự đoán của mô hình. Kiểm tra mức đồng thuận và xử lý bất đồng trước huấn luyện. Giữ trường hợp không thể quyết định để đánh giá từ chối. Không suy luận độ hữu thanh, vị trí lưỡi hoặc cộng hưởng mũi từ môi.
- Tách theo người trước khi sinh đặc trưng, tăng cường dữ liệu hay hiệu chỉnh ngưỡng. Với 12 người có thể tạm giữ 3 người làm test cuối và chia nhóm luân phiên trên 9 người còn lại. Báo kết quả từng người và giới hạn cỡ mẫu. Không dùng lại test cuối để lựa chọn cấu hình.

## 4. Mốc B — Phát hiện lỗi theo âm đích

- Khi huấn luyện, âm đích là thông tin người học cung cấp. Dùng sai lệch có hướng của từng phép đo so với mẫu hợp lệ của âm đích và các dấu hiệu chuyển động. Mẫu tham chiếu phải độc lập với clip cần dự đoán. Nếu tạo mẫu từ chính dữ liệu huấn luyện, tạo đặc trưng theo nhóm người giữ ngoài cho từng lượt.
- So sánh ba phương án trên cùng tập thử gồm quy tắc Module 2.1, mô hình học từ đặc trưng Module 1, mô hình học thêm sai lệch Module 2.1. Định nghĩa quy tắc chuyển sai lệch thành cảnh báo trước khi xem tập test.
- Đánh giá tỷ lệ báo sai trên mẫu chấp nhận được, tỷ lệ bỏ sót lỗi, precision, recall, macro-F1 và tỷ lệ từ chối theo từng âm và người. Báo cả số mẫu thực tế. Kiểm tra xem độ chính xác có tăng chỉ vì từ chối nhiều clip khó hơn hay không.
- Chọn ngưỡng trên tập validation theo mức báo sai chấp nhận được và độ phủ tối thiểu. Chốt các mức này trước lần đánh giá cuối. Chỉ đề xuất tích hợp khi giảm bỏ sót ở cùng mức báo sai và độ phủ so với 2.1 trên người mới. Nếu chưa đủ bằng chứng, tiếp tục dùng phép đo 2.1.
- Không phát hành điểm 0–100 từ xác suất mô hình. Muốn chấm theo thang điểm cần tiêu chí mức độ lỗi, nhãn chuyên môn tương ứng và kiểm tra hiệu chỉnh riêng.

## 5. Hợp đồng và tệp dự kiến

Giữ nguyên evaluation.json. Mốc A chỉ xuất báo cáo ngoại tuyến. Mốc B tạo kết quả độc lập có model_version, target_ipa, status, visual_label, evidence, warnings. Chỉ trả visual_label khi có đủ bằng chứng. Giữ nguyên invalid_input, unsupported_target và insufficient_input từ 2.1. Chuyển trường hợp mâu thuẫn hoặc thiếu chắc chắn thành uncertain. Khi thiếu model hoặc sai phiên bản đặc trưng, báo model_unavailable và vẫn cho phép sử dụng 2.1. Module 3 có thể xây hướng dẫn từ các phép đo hiện có trong lúc chờ dữ liệu B.

| Tệp dự kiến | Vai trò |
|---|---|
| backend/app/services/mouth_assessment/ml_features.py | Chuyển đặc trưng một đoạn thành vector theo phiên bản |
| training/scripts/train_mouth_model.py | Huấn luyện và lưu mô hình thử nghiệm |
| training/scripts/benchmark_mouth_ml.py | So sánh theo lượt, kiểm tra trùng dữ liệu và xuất báo cáo |
| training/docs/mouth_labeling.md | Hướng dẫn gắn nhãn và xử lý bất đồng |
| tests/test_mouth_ml.py | Chống rò rỉ dữ liệu, kiểm tra đầu vào thiếu, tái lập dự đoán và từ chối |

## 6. Thứ tự bàn giao

1. Chuẩn hóa đầu vào và kiểm thử chống rò rỉ. Phải truy vết được 58 lượt và không có chồng lấn train/test.
2. Huấn luyện thử, so với 2.1 và lưu báo cáo nội bộ. Xác nhận không thay đổi hành vi Module 1, 2.1 hoặc giao diện.
3. Hoàn thành hướng dẫn gắn nhãn và thu thử nhiều người. Chỉ bắt đầu huấn luyện B khi có nhãn đã duyệt và đủ cả hai lớp trong các tập cần thiết.
4. Đánh giá người mới, quyết định tích hợp hoặc tiếp tục thu thập. Ghi riêng điều kiện nào đã đạt và điều kiện nào còn thiếu.