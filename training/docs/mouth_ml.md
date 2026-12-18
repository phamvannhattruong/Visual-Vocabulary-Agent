# Module 2.2A — Phân loại khẩu hình cục bộ

Mô hình học sáu nhãn /iː/, /uː/, /ɑː/, /ɔː/, /p/, /m/. Mỗi lần dự đoán sẽ chọn một trong sáu lớp khi dữ liệu đủ điều kiện. Mô hình chưa học lớp ngoài phạm vi hoặc lỗi phát âm. Không dùng nhãn dự đoán để cho điểm hoặc kết luận đúng sai.

## Chạy từ thư mục gốc bằng PowerShell

Trên máy phát triển hiện tại, Python hệ thống có scikit-learn 1.6.1, môi trường ứng dụng .venv chỉ cần NumPy để chạy dự đoán. Nếu môi trường huấn luyện mới chưa có phụ thuộc, chạy `python -m pip install -r training/requirements-mouth-ml.txt` trong môi trường đó.

```powershell
$ref = "training/data/collected/mouth_dataset/mouth_reference_v2.json"
if (-not (Test-Path $ref)) { python training/scripts/build_mouth_reference.py }
$run = "training/data/collected/mouth_ml/" + [guid]::NewGuid().ToString("N")
python training/scripts/train_mouth_model.py --reference $ref --output $run
python -m unittest tests.test_mouth_ml
```

Có thể kiểm thử riêng mà không huấn luyện lại mô hình cuối bằng lệnh `python training/scripts/benchmark_mouth_ml.py`. Mỗi lần huấn luyện cần thư mục mới. Tệp benchmark.json lưu dữ liệu từng lượt, tham số, phiên bản, SHA-256, ma trận nhầm lẫn và độ trễ dự đoán. Hàng là nhãn thực, cột là dự đoán theo confusion_columns. Trường hợp đồng hạng trong sai số 1e-12 của phương pháp khoảng cách ghi tie, tính là không khớp.

Chạy dự đoán sau khi trích clip bằng Module 1. Thay test_i bằng thư mục của bản ghi mới. Có thể thêm --output kèm đường dẫn JSON chưa tồn tại. Không sửa evaluation.json của Module 2.1.

```powershell
.venv/Scripts/python training/scripts/predict_mouth_pattern.py training/data/collected/mouth_trials/test_i --model "$run/linear_svm_full.json"
```

Lượt đã thực hiện trên máy nằm trong training/data/collected/mouth_ml/run_001. Thư mục này được Git bỏ qua. Khi dùng lại, đặt $run bằng đường dẫn trên. Tệp mô hình chỉ chứa tham số số học và siêu dữ liệu để kiểm tra trùng nguồn. Không cần nạp pickle hoặc gửi video ra ngoài.

## Đọc kết quả

- classified trả predicted_ipa và nhãn đích nếu có. Nhãn đích không tham gia vector dự đoán. Một clip chưa có nhãn vẫn có thể được phân loại trong sáu lựa chọn.
- training_interval_overlap báo trùng thời gian với video huấn luyện. Ví dụ test_i thuộc trường hợp này. Chỉ dùng để thử đường dẫn dữ liệu.
- missing_blendshapes cảnh báo thiếu hệ số. Mô hình full dùng trung vị học từ dữ liệu huấn luyện cho hệ số thiếu. So sánh thêm với biến thể geometry khi cần.
- insufficient_input, unsupported_target, invalid_input và model_unavailable không trả nhãn dự đoán.

## Benchmark ban đầu

Một video, một mã người nói. Có 58 đoạn, mỗi lượt dùng 57 đoạn huấn luyện. Loại mọi đoạn giao nhau cùng nguồn trước khi fit thống kê, điền thiếu và chuẩn hóa. Không dùng nhãn thật cho bước chọn đặc trưng hay kiểm tra chất lượng của clip. Các bộ đặc trưng được đánh giá trên cùng lượt chia.

| Phương pháp | Khớp nhãn | Macro-F1 |
|---|---:|---:|
| Module 2.1 trung vị rộng và mở | 58/58 | 1,0000 |
| Module 2.1 Procrustes | 58/58 | 1,0000 |
| Module 2.1 DTW | 56/58 | 0,9640 |
| Logistic Regression tĩnh | 41/58 | 0,6946 |
| SVM tuyến tính tĩnh | 44/58 | 0,7521 |
| Logistic Regression hình học và chuyển động | 53/58 | 0,9079 |
| SVM tuyến tính hình học và chuyển động | 53/58 | 0,9079 |
| Logistic Regression đầy đủ | 55/58 | 0,9449 |
| SVM tuyến tính đầy đủ | 56/58 | 0,9640 |

Bộ tĩnh dùng trung vị độ rộng và độ mở trong nửa giữa clip. Bộ hình học thêm biên độ mở, tỷ lệ thời gian của pha khép dài nhất và biên độ mở lại. Bộ đầy đủ bổ sung sáu hệ số biểu cảm. Cắt 5% mỗi đầu ở clip thử khiến cả hai mô hình hình học giảm xuống 52/58. Giả lập thiếu jawOpen khiến cả hai mô hình đầy đủ giảm xuống 49/58. SVM đầy đủ nhầm hai đoạn /ɑː/ thành /ɔː/.

Giữ Module 2.1 làm phương pháp chính. Chưa có căn cứ để thay thế hoặc tự động kết hợp hai phương pháp. Xem [quy trình gắn nhãn](mouth_labeling.md) trước khi huấn luyện Module 2.2B.
