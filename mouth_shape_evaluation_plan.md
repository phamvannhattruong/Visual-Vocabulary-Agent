# Module 2 — Đánh giá khẩu hình theo âm IPA

## Mục tiêu và phạm vi

Người học chọn một âm và ghi một lần phát âm riêng lẻ. Module 2 nhận dữ liệu Module 1, so sánh với mẫu của âm đã chọn và trả bằng chứng về hình dạng cùng chuyển động môi. Mỗi khác biệt cần chỉ ra đặc trưng, chiều lệch và khoảng thời gian quan sát được.

Phiên bản đầu chạy cục bộ bằng Python. Không nhận diện âm từ video, không suy luận vị trí lưỡi hay độ rung dây thanh, không kết luận phát âm đúng hoặc sai. Module 3 viết hướng dẫn từ bằng chứng, Module 4 ghép âm thanh và Module 5 nối giao diện. Giữ nguyên đường dẫn /ipa/practice và chính sách lưu video hiện tại.

## Dữ liệu và lựa chọn phạm vi

Đã kiểm tra mouth_reference.json trong training/data/collected/mouth_dataset. Với ngưỡng theo dõi 90%, còn 398/436 đoạn của một mã người nói. Dữ liệu chưa gắn nhãn lỗi. Chọn sáu âm với tổng cộng 58 đoạn đạt điều kiện ban đầu.

| Âm | Số mẫu | Đặc điểm ưu tiên | Không kết luận từ môi |
|---|---:|---|---|
| /iː/ | 10 | Độ rộng, kéo ngang, độ mở khi giữ âm | Vị trí lưỡi |
| /uː/ | 10 | Độ thu hẹp, chúm môi | Độ chính xác âm học |
| /ɑː/ | 9 | Độ mở và hạ hàm | Độ lùi lưỡi |
| /ɔː/ | 10 | Độ mở kết hợp hình dạng môi tròn | Chất lượng nguyên âm |
| /p/ | 10 | Khép môi rồi mở lại, thời điểm mở | Luồng hơi và độ hữu thanh |
| /m/ | 9 | Khoảng giữ hai môi khép | Cộng hưởng mũi |

Trong chuỗi trung vị 10 phần hiện tại, độ mở của /p/ giảm tới 0,01 rồi tăng tới 0,17. Với /m/, độ mở duy trì gần 0,01 trong phần lớn đoạn. Đây là quan sát trên bộ mẫu, không dùng làm ngưỡng cứng. /s/ có 0 mẫu đạt, /aʊ/ có 1 mẫu nên chưa hỗ trợ. Mở rộng từng âm sau khi kiểm tra dữ liệu, tính quan sát được và kết quả thử nghiệm.

## Hợp đồng đầu vào và đầu ra

- Đầu vào gồm âm đích, thư mục có mouth_frames.jsonl, segments.csv, quality_report.json do Module 1 xuất và bộ tham chiếu có phiên bản. Chuẩn hóa dấu gạch chéo ở hai đầu âm. Báo lỗi nếu nhãn có sẵn mâu thuẫn với âm đích.
- Một lượt xử lý một segment_id. Đối chiếu mã đoạn, số frame, trạng thái, thời gian, kích thước ảnh và dữ liệu hữu hạn. Kiểm tra schema, mã băm model khi có và thứ tự 40 điểm môi. Trả lỗi dữ liệu có tên trường khi tệp hỏng.
- Đầu ra là evaluation.json trong thư mục kết quả riêng. Ghi schema_version, reference_version, segment_id, target_ipa, status, reasons, quality, comparisons và experimental. Mỗi phép so sánh ghi tên đặc trưng, giá trị, đơn vị, khoảng mẫu, chiều lệch, thời gian tương đối và số mẫu hỗ trợ. Không ghi lại video hoặc toàn bộ landmark.
- Tách trạng thái kỹ thuật khỏi nhận xét khẩu hình. Không xuất điểm phần trăm hoặc xác suất đúng khi chưa hiệu chỉnh bằng dữ liệu độc lập.

| status | Ý nghĩa | Xử lý tiếp |
|---|---|---|
| compared | Đủ bằng chứng cho các phép so sánh bắt buộc | Trả chỉ số và hướng lệch cho Module 3 |
| insufficient_input | Clip thiếu dữ liệu quan sát cần thiết | Trả nguyên nhân cụ thể để ghi lại |
| unsupported_target | Âm ngoài phạm vi hoặc thiếu mẫu tham chiếu | Không yêu cầu người học ghi lại |
| invalid_input | Tệp hỏng, sai phiên bản hoặc thông tin mâu thuẫn | Báo lỗi kỹ thuật, không sinh nhận xét |

## Kế hoạch triển khai

### 1. Kiểm tra dữ liệu và tạo bộ tham chiếu

- Tách logic dùng chung từ training/scripts/analyze_mouth_dataset.py khi cần. Giữ nguyên kết quả cũ. Tạo bộ v2 riêng từ segments.csv và mouth_frames.jsonl trong ZIP, không cần video gốc.
- Lưu mã băm nguồn, cấu hình, phiên bản, danh sách mã đoạn và số mẫu theo âm. Phân biệt nguồn ZIP dùng xây mẫu với thư mục thử của học viên. Không tự đưa lượt luyện vào mẫu.
- Tính median, MAD và p10–p90 trên đặc trưng từng đoạn, mỗi đoạn có trọng số ngang nhau. Bổ sung sáu blendshape, đường viền môi chuẩn hóa và chuỗi từng đoạn theo PTS. Giữ riêng dữ liệu thiếu. Khoảng phân vị chỉ có ý nghĩa mô tả với số mẫu nhỏ.
- Chạy kiểm tra trước khi so sánh. Ngưỡng 90% là điều kiện kỹ thuật ban đầu. Phát hiện mất dấu đúng giai đoạn khép hoặc mở, quá ít khung hay không có phần âm quan sát được. Chọn giới hạn theo thời gian từ phân bố mẫu và kiểm thử nhiễu, ghi cấu hình trong báo cáo. Không tự động loại clip ít chuyển động như /m/. Không dùng quy tắc cắt khoảng lặng khiến mất pha khép môi.

### 2. Tạo phiên bản cơ sở bằng thống kê

- Bắt đầu với bốn nguyên âm. So sánh trung vị độ rộng và độ mở ở phần giữ âm với mẫu được xử lý giống hệt. Thử vùng giữa đoạn và đối chiếu với toàn đoạn để đo ảnh hưởng của thời gian chờ trước, sau khi ghi.
- Trả giá trị thực, khoảng tham chiếu và hướng thấp hơn, nằm trong hoặc cao hơn khoảng mẫu. Chuẩn hóa khoảng cách bằng MAD khi có đủ độ phân tán. Khi MAD bằng 0, dùng sai lệch tuyệt đối và đánh dấu thiếu thang chuẩn hóa. Không cộng lặp tỷ lệ mở/rộng với hai thành phần tạo ra nó.
- Đánh giá riêng các hệ số chúm, tròn, hạ hàm và kéo môi. So sánh độ ổn định của hai bên trước khi hợp nhất. Mất hệ số tùy chọn thì bỏ qua và ghi lý do. Không thay thế giá trị thiếu bằng 0.

### 3. So sánh đường viền bằng Procrustes

- Khôi phục tọa độ pixel bằng width và height, căn tâm và chuẩn hóa kích thước. Cho phép xoay trong mặt phẳng, không phản chiếu trái phải. Giữ kích thước tương đối với khoảng cách mắt trong nhánh thống kê vì phép căn hình loại bỏ tỷ lệ.
- Dùng đúng thứ tự 20 điểm ngoài và 20 điểm trong. Chọn mẫu đại diện có tổng khoảng cách nhỏ nhất tới các mẫu cùng âm. Báo khoảng cách RMS riêng cho hai đường viền. Bỏ qua hình suy biến và gắn cờ khi thiếu bằng chứng.
- Kiểm thử tính ổn định khi dịch, xoay và phóng đồng đều. Kiểm tra khoảng cách tăng khi đổi hình dạng thực. Không diễn giải xoay nghiêng đầu ba chiều thành lỗi phát âm.

### 4. So sánh chuyển động bằng DTW

- Ưu tiên /p/ và /m/. Tìm thời điểm khép, thời gian giữ và biên độ mở lại bằng chuỗi độ mở. Dùng thời gian tính bằng ms. Giữ thông tin thời lượng trước khi căn chuỗi.
- Lấy mẫu theo thời gian thực, chỉ nội suy gián đoạn ngắn đã kiểm chứng. Không bắc cầu qua pha quan trọng bị mất. Dùng DTW đa biến có giới hạn lệch thời gian, chuẩn hóa chi phí theo độ dài đường căn. Đối chiếu với từng clip tham chiếu, tổng hợp bằng trung vị.
- So với cách chia 10 khoảng thời gian đang có. Kiểm tra trường hợp cùng chuyển động nhanh hoặc chậm, đảo thứ tự, mất pha mở và giữ môi khép. Không để DTW che mất khác biệt về thời lượng.

### 5. Tổng hợp, chạy thử và nghiệm thu

- Tạo cấu hình theo âm quy định bằng chứng bắt buộc và tùy chọn. Báo kết quả từng phép đo trước khi cân nhắc điểm tổng. Khi các tín hiệu trái chiều, giữ nguyên bằng chứng và ghi cảnh báo.
- Chạy lệnh cục bộ trên đầu ra Module 1. Ghi thời gian xử lý riêng của Module 2, bộ nhớ đỉnh, phiên bản tham chiếu và cảnh báo. Không sửa tệp đầu vào.
- Đo giá trị tăng thêm của từng phương pháp trên cùng các lượt thử. Chỉ dùng phương pháp bổ sung cho âm có lợi ích quan sát được. Lưu kết quả từng âm, cả các trường hợp từ chối so sánh.

## Kiểm thử và tiêu chí bàn giao

1. Xây mẫu từ ZIP trên bản clone sạch. Tái tạo đúng số đoạn đạt ban đầu của sáu âm. Mọi loại trừ bổ sung có lý do. Kết quả xác định khi chạy lại cùng dữ liệu và cấu hình.
2. Kiểm thử bỏ lần lượt từng đoạn trong 58 đoạn. Với mỗi lượt, xây lại toàn bộ thống kê, chuẩn hóa và mẫu đại diện từ phần còn lại. Loại trừ cả đoạn trùng nguồn và mốc thời gian dù segment_id khác. Không dùng clip test_i làm mẫu độc lập vì nó được trích từ video gốc.
3. Trên từng lượt, so khoảng cách tới mẫu cùng âm và các âm khác có hình môi khác biệt. Báo phân bố khoảng cách, tỷ lệ xếp gần hơn, số lượt đủ dữ liệu và các cặp dễ nhầm. Không coi âm khác là nhãn phát âm sai. Đây là kiểm thử nội bộ cùng người nói.
4. Kiểm thử dữ liệu tổng hợp cho chiều lệch, mất dấu giữa đoạn, thiếu blendshape, timestamp đảo, hình suy biến, MAD bằng 0, clip tĩnh và nhãn sai. Xác nhận các trường hợp từ chối không trả điểm.
5. Chạy lại toàn bộ unittest. Bàn giao CLI, tệp kết quả mẫu, báo cáo benchmark và hướng dẫn chạy từ Module 1 đến Module 2.
6. Trước khi công bố khả năng chấm đúng sai, thu thêm người nói, mẫu đúng và lỗi có nhãn được kiểm duyệt. Chia train, validation, test theo người nói. Chọn ngưỡng trên validation rồi báo tỷ lệ báo sai, bỏ sót và từ chối theo âm trên test độc lập.

## Tệp dự kiến

| Vị trí | Trách nhiệm |
|---|---|
| backend/app/services/mouth_assessment/reference.py | Tạo và đọc bộ tham chiếu có phiên bản |
| backend/app/services/mouth_assessment/matching.py | Thống kê và so sánh đường viền |
| backend/app/services/mouth_assessment/temporal.py | Pha khép mở và DTW |
| backend/app/services/mouth_assessment/evaluator.py | Kiểm tra đầu vào, chọn phép đo theo âm, xuất kết quả |
| training/scripts/build_mouth_reference.py | Xây bộ mẫu từ ZIP |
| training/scripts/evaluate_mouth_shape.py | Chạy thử một lượt ghi |
| training/scripts/benchmark_mouth_assessment.py | Kiểm thử bỏ từng đoạn và so sánh phương pháp |
| tests/test_mouth_assessment.py | Test đơn vị và tích hợp |

## Mốc bàn giao đề xuất

- Mốc 1 hoàn thành khi có thể chạy từ ZIP và đầu ra Module 1 đến báo cáo thống kê cho bốn nguyên âm.
- Mốc 2 bổ sung Procrustes, chuyển động /p/ và /m/, kiểm tra các tình huống thiếu bằng chứng.
- Mốc 3 hoàn tất benchmark, kiểm thử hồi quy và chốt hợp đồng đầu ra cho Module 3. Việc thu thập người nói mới và hiệu chỉnh chấm điểm là đợt đánh giá riêng.
## Bản triển khai 2.1 và cách chạy

Chạy từ thư mục gốc bằng môi trường Python của dự án. Phần so sánh dùng NumPy và thư viện chuẩn, không khởi tạo camera hay detector. ZIP đã có trong Git. Chỉ chạy bước xây mẫu khi chưa có mẫu v2. Mọi lệnh ghi tệp mới và từ chối ghi đè. Để thử bộ khác, dùng --output khi xây và cùng đường dẫn đó ở --reference khi đánh giá hoặc benchmark.

```powershell
.venv/Scripts/python training/scripts/build_mouth_reference.py
.venv/Scripts/python training/scripts/evaluate_mouth_shape.py training/data/collected/mouth_trials/test_i --ipa "iː"
.venv/Scripts/python training/scripts/benchmark_mouth_assessment.py
.venv/Scripts/python -m unittest tests.test_mouth_assessment
```

Thay test_i bằng thư mục đầu ra của extract_mouth_features.py khi thử bản ghi mới. Nếu chưa có thư mục này, làm theo hướng dẫn cuối mouth_feature_extraction_plan.md. Khi bỏ --ipa, CLI lấy nhãn từ Module 1. CLI in đường dẫn kết quả. Có thể truyền --output với đường dẫn tệp JSON mới. Mặc định đánh giá nằm cạnh thư mục clip, dưới evaluations, benchmark nằm dưới benchmarks cạnh bộ tham chiếu. Các dữ liệu cục bộ trong training/data/collected được Git bỏ qua ngoài ZIP đã theo dõi.

### Đọc kết quả

- Xem status trước. Chỉ dùng comparisons khi status là compared. Dùng reasons để đọc dấu hiệu cần xem xét, warnings để nhận biết giới hạn dữ liệu. Không có lý do được gắn cờ không chứng minh phát âm đúng.
- Mỗi phép đo có value, unit, relative_ms, direction và reference gồm median, mad, p10, p90, count. Chiều lệch được tính so với p10–p90. mad_units để trống nếu MAD bằng 0. Với khoảng cách hình dạng và chuyển động, giá trị nhỏ biểu thị gần mẫu. DTW nguyên âm chỉ dùng chẩn đoán.
- Model của bản ghi được đối chiếu với SHA-256 của detector Module 1 khi có. ZIP không lưu SHA-256 model nên có cảnh báo reference_model_unverified. SHA-256 video và khoảng thời gian được dùng để loại mẫu trùng kể cả khi mã đoạn khác.
- Ngưỡng thử nghiệm gồm ít nhất 5 mẫu tham chiếu, 10 khung hợp lệ, độ phủ 90%, khoảng cách giữa các mốc quan sát tối đa 100 ms. Trong các mẫu đã chọn, số khung nhỏ nhất là 39, khoảng cách liên tiếp lớn nhất khoảng 67 ms. Với /p/ và /m/, khoảng trống trên 60 ms sát pha khép sẽ bị từ chối. Pha khép được ước lượng khi độ mở không quá 0,03 lần khoảng cách mắt. Biên độ mở lại lấy trong 400 ms kế tiếp. DTW dùng 32 mốc, biên 6 bước. Đây là cấu hình ban đầu, chưa được hiệu chỉnh trên nhiều người.
- Phần giữ âm được xấp xỉ bằng nửa giữa đoạn. Với clip dài có khoảng chờ, cần chọn lại mốc bằng --start-ms và --end-ms ở Module 1. Hệ thống không có tín hiệu âm thanh để xác nhận /m/ khi môi khép suốt video.

### Kết quả kiểm thử nội bộ ngày 18/12/2026

Hai lần xây cùng ZIP cho cùng mã băm tệp tham chiếu. Không có mẫu nào trong 58 đoạn đã chọn bị từ chối. Mỗi lượt loại đoạn đang thử khỏi dữ liệu xây thống kê và chọn mẫu đại diện. Bảng đếm số lần khoảng cách đến nhóm cùng nhãn nhỏ hơn tất cả nhóm còn lại.

| Phép so sánh | /iː/ | /uː/ | /ɑː/ | /ɔː/ | /p/ | /m/ | Tổng |
|---|---:|---:|---:|---:|---:|---:|---:|
| Độ rộng và mở ở nửa giữa | 10 | 10 | 9 | 10 | 10 | 9 | 58/58 |
| Độ rộng và mở toàn đoạn | 10 | 10 | 8 | 10 | 10 | 9 | 57/58 |
| Đường viền Procrustes | 10 | 10 | 9 | 10 | 10 | 9 | 58/58 |
| DTW | 10 | 10 | 7 | 10 | 10 | 9 | 56/58 |
| So sánh trực tiếp ở 10 mốc nội suy | 10 | 10 | 5 | 10 | 10 | 9 | 54/58 |

Cả hai trường hợp DTW xếp nhầm đều là /ɑː/ gần /ɔː/ hơn. Phép so 10 mốc dùng nội suy theo PTS, khác với trung vị từng khoảng của Reference V1. Lần benchmark này mất 3,643 giây, bộ nhớ đỉnh tiến trình 32,9 MiB. Trên Windows, số liệu bộ nhớ chỉ có khi cài psutil.

Toàn bộ mẫu đến từ một video của một mã người nói. Kết quả đo khả năng phân tách nội bộ trên những lần phát âm lặp lại. Chưa thể dùng để tuyên bố độ chính xác chấm lỗi trên người mới. Bước kiểm chứng tiếp theo cần các clip độc lập, đa dạng người nói và nhãn lỗi đã kiểm duyệt.
