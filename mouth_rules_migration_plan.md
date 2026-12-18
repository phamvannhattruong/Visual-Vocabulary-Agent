# Kế hoạch chuyển đánh giá khẩu hình sang MediaPipe, quy tắc, Procrustes và DTW

## Trạng thái triển khai cục bộ

Đã chuyển luồng luyện tập sang phản hồi mô tả cho cả bảy âm. Phần bên dưới là kế hoạch gốc và các tiêu chí nghiệm thu. Chưa phát hành lên máy chủ, chưa thử webcam thật và chưa mở nhãn đúng/sai ở P4.

- `POST /api/v1/evaluate-mouth` giữ `predicted_ipa: null`. Khi so sánh thành công, `assessment.feedback_code` chọn thông báo và `assessment.evidence` chỉ tới các phần tử trong `comparisons`. Nếu thiếu hoặc sai cấu hình, API bỏ `assessment`, thêm `rules_unavailable` và vẫn trả phép đo. Không cần SVM hay scikit-learn trong luồng này.
- [Notebook](training/build_mouth_rules.ipynb) cần NumPy và Matplotlib. Để tái tạo cấu hình từ ZIP mặc định, chạy `.venv\Scripts\python.exe training/scripts/build_mouth_rules.py`. Dùng `--output` để thử tệp riêng. Chỉ dùng `--replace` sau khi duyệt thay đổi. Khởi động lại backend khi thay ZIP hoặc cấu hình vì ứng dụng lưu bộ tham chiếu và quy tắc trong bộ nhớ.
- [Quy tắc](backend/app/services/mouth_assessment/rules.py) và [cấu hình](backend/resources/mouth/mouth_rules.json) phải cùng phiên bản. Mã băm mô hình trích xuất trong ZIP chưa được xác nhận. Giữ cảnh báo `reference_model_unverified` và phân biệt với mã băm mô hình mà ứng dụng yêu cầu.
- Kiểm tra 68 đoạn phát lại từ đặc trưng có sẵn cho cùng trạng thái, âm đích, chất lượng, lý do và phép đo trước và sau chuyển đổi. Không dùng kết quả phát lại để ước tính độ chính xác. Một lượt đo `assess_frames` cho p50/p95 trước chuyển đổi là 12,3/16,9 ms và sau chuyển đổi là 13,8/29,5 ms. Thời gian dựng tham chiếu riêng là 1,97 và 2,25 giây. Phép đo chưa gồm giải mã video và MediaPipe. Cần đo lặp lại với video thực trước khi kết luận về hiệu năng.
- Đã chạy 34 kiểm thử khẩu hình và 6 kiểm thử ML ngoại tuyến. Đã kiểm tra hiển thị với dữ liệu phát lại trên Chrome tại bốn chiều rộng trong kế hoạch. Còn cần kiểm tra thiết bị thật, luồng cấp quyền, trình đọc màn hình và độ tin cậy trên người mới.

**Quyết định đề xuất:** Dùng âm người học chọn làm mục tiêu duy nhất. Bỏ bước đoán IPA bằng SVM trong luồng luyện tập. Giữ Logistic Regression và SVM trong các thí nghiệm ngoại tuyến để tái lập kết quả cũ. Không cần huấn luyện lại để chuyển đổi.

**Hai mốc phát hành**

1. **Phản hồi mô tả** cho bảy âm. Nêu động tác quan sát được và một gợi ý cụ thể. Nếu video thiếu bằng chứng, hướng dẫn ghi lại. Có thể triển khai mốc này với dữ liệu hiện tại.
2. **Đánh giá mức phù hợp** theo từng âm sau kiểm chứng trên người mới. Chỉ đánh giá phần môi quan sát được. Không cho điểm 0–100 hoặc kết luận phát âm chính xác.

## 1. Hiện trạng đã kiểm tra

| Thành phần | Giữ lại | Thay đổi dự kiến |
|---|---|---|
| `video.py`, `features.py`, `quality.py` | MediaPipe Face Landmarker, chuẩn hóa theo khoảng cách mắt, kiểm tra chất lượng | Kiểm thử thêm clip mất dấu, thiếu hệ số biểu cảm và tốc độ khung hình thấp |
| `reference.py`, `sounds.py` | Mẫu theo âm, ba kiểu chuyển động, danh sách `PRACTICE_TARGETS` | Ghi phiên bản và nguồn bộ quy tắc tương ứng với mẫu |
| `matching.py`, `temporal.py` | Procrustes, DTW, thời gian khép và biên độ mở lại | Kiểm chứng mức đóng góp của từng phép đo |
| `evaluator.py` | `compare_sample()` trả số đo, chiều lệch, khoảng thời gian, lý do và cảnh báo | Giữ nguyên giao diện so sánh và tệp ngoại tuyến `evaluation.json` |
| `practice.py` | Nhận video, giới hạn tài nguyên, xử lý lỗi, ghi debug khi được chọn | Thay bước `classifier()/predict_rows()` bằng quyết định theo âm đích |
| `frontend/assets/scripts/ipa-practice.js` | Quay, xem lại, ghi lại và hiển thị phép đo | Bỏ câu đoán âm gần nhất, thống nhất gợi ý theo mã từ backend |

Các tệp Python trong bảng nằm tại [mouth_assessment](backend/app/services/mouth_assessment/). Logistic Regression chỉ xuất hiện trong quy trình thí nghiệm. SVM hiện chạy sau khi so sánh với mẫu.

Đã dựng lại bộ tham chiếu từ ZIP bằng `build(targets=PRACTICE_TARGETS)`. Có **68 đoạn, 1 người, 0 đoạn bị loại**. Bốn âm /iː/, /uː/, /ɔː/, /p/ và âm /b/ có 10 đoạn mỗi âm. Hai âm /ɑː/, /m/ có 9 đoạn mỗi âm. Benchmark 58 đoạn trước đây bỏ /b/ và đo khớp nhãn IPA. Chưa có phép đo tỷ lệ báo sai khẩu hình trên người mới.

## 2. Luồng xử lý và nguyên tắc quyết định

```mermaid
flowchart TD
    A[Video và âm đích] --> B[MediaPipe và kiểm tra chất lượng]
    B -->|Thiếu dữ liệu| C[Hướng dẫn ghi lại]
    B -->|Đủ dữ liệu| D[So sánh với mẫu của âm đích]
    D --> E[Độ rộng, độ mở, độ chúm, pha khép và mở]
    D --> F[Procrustes so sánh đường viền môi]
    D --> G[DTW so sánh chuyển động]
    E --> H[Áp dụng quy tắc theo âm]
    F --> H
    G --> H
    H --> I[Phản hồi mô tả hoặc kết luận đã kiểm chứng]
```

1. **Kiểm tra đầu vào trước.** Giữ xử lý video hỏng, âm chưa hỗ trợ, thiếu khung hình và khoảng trống gần pha khép. Không diễn giải mất dấu môi thành lỗi người học.
2. **Chọn bằng chứng theo âm.** Dùng số đo có hướng để chọn gợi ý. Khoảng P10–P90 hiện tại mô tả mẫu của một người. Một giá trị ngoài khoảng chỉ là dấu hiệu cần xem xét. Không yêu cầu mọi chỉ số đồng thời nằm trong khoảng.
3. **Đối chiếu hình dạng.** Giữ sai số RMS đường viền ngoài và trong sau căn chỉnh Procrustes với mẫu đại diện. Khoảng cách lớn cho biết hình dạng khác mẫu. Muốn khuyên mở rộng hay thu hẹp phải có số đo tương ứng.
4. **Đối chiếu chuyển động.** Giữ DTW trên chuỗi chuẩn hóa 32 bước, dải căn chỉnh 6 bước, lấy trung vị khoảng cách đến các mẫu cùng âm. Với nguyên âm chỉ dùng DTW để chẩn đoán. Với /p/, /b/, /m/ xét thêm thứ tự sự kiện và thời gian thực vì DTW có thể làm mờ chênh lệch thời lượng.
5. **Tổng hợp.** Ưu tiên chất lượng, tiếp đến bằng chứng bắt buộc của âm, cuối cùng mới xét tín hiệu hỗ trợ. Nếu các phép đo mâu thuẫn hoặc thiếu tín hiệu bắt buộc, trả về chưa chắc chắn. Không cộng điểm tùy ý hoặc coi ba phép đo từ cùng video là ba phiếu độc lập.

| Âm | Bằng chứng cần xem | Gợi ý khi có đủ bằng chứng về độ lệch |
|---|---|---|
| /iː/ | Độ rộng, độ kéo ngang, mức chúm | Kéo nhẹ hai khóe môi sang hai bên. |
| /uː/ | Mức thu hẹp, độ chúm và hình dạng môi | Thu hai khóe môi lại và chúm nhẹ. |
| /ɑː/ | Độ mở và mức hạ hàm | Thử hạ hàm thêm một chút. |
| /ɔː/ | Độ mở kết hợp độ tròn | Giữ độ mở và làm tròn môi hơn nếu môi còn ít chúm. |
| /p/, /b/ | Khép rồi mở lại, có khung hình liên tục quanh hai pha | Ghi cả lúc hai môi chạm nhau và lúc mở trở lại. Cần âm thanh để phân biệt hai âm. |
| /m/ | Khép và giữ môi, không bắt buộc quan sát mở lại | Giữ hai môi khép khi ngân. Cần âm thanh để xác nhận âm ngân. |

## 3. Các bước triển khai

### P0 · Chốt hành vi hiện tại

- [ ] Lưu kết quả kiểm thử API và các tình huống mẫu cho bảy âm. Ghi lại thời gian xử lý p50/p95 trên cùng máy, cùng video, tách lần nạp mẫu đầu tiên.
- [ ] Kiểm kê nơi dùng `predicted_ipa`, `reference_only`, `closure_prediction_conflict`, `model_unavailable` trong API, frontend và test. Giữ lỗi tải MediaPipe tách biệt với lỗi nạp SVM.
- [ ] Chốt các trường phản hồi mới và ví dụ trước khi sửa code. Nghiệm thu khi xác định được trường nào phải tương thích với client cũ.

### P1 · Tạo bộ quy tắc có thể tái lập

- [ ] Viết `training/scripts/build_mouth_rules.py` làm nơi sinh cấu hình chung. Notebook `training/build_mouth_rules.ipynb` gọi script, hiển thị phân phối, ngoại lệ và số mẫu theo âm. Dùng đủ `PRACTICE_TARGETS` để có /b/.
- [ ] Xuất `backend/resources/mouth/mouth_rules.json` gồm phiên bản, SHA-256 nguồn, thông tin phiên bản MediaPipe, cấu hình đặc trưng, tín hiệu bắt buộc và tùy chọn, mã gợi ý và trạng thái kiểm chứng theo âm. Tận dụng thống kê từ `reference.py` để tránh lưu hai bộ ngưỡng khác nhau.
- [ ] Khởi tạo toàn bộ bảy âm ở chế độ mô tả. Kiểm tra cấu hình thiếu, sai phiên bản, sai nguồn, MAD bằng 0 và thiếu blendshape. Khi cấu hình không hợp lệ, chỉ hiển thị phép đo còn hợp lệ và cảnh báo. Nếu thiếu chính bộ tham chiếu, giữ lỗi dịch vụ hiện tại.
- [ ] Nghiệm thu khi chạy lại trên cùng đầu vào cho cấu hình giống nhau, đủ bảy âm, không gọi scikit-learn.

### P2 · Thay classifier trong backend

- [ ] Thêm `rules.py` với hàm thuần nhận âm đích, kết quả so sánh và cấu hình. Trả mã phản hồi ưu tiên, bằng chứng và nhãn tùy trạng thái kiểm chứng. Không thay đổi đầu vào.
- [ ] Gọi hàm sau `compare_sample()` trong `practice.assess_frames()` khi trạng thái là `compared`. Gỡ bước nạp JSON SVM, vector phân loại và cảnh báo riêng của classifier. Duy trì `predicted_ipa: null` trong giai đoạn tương thích.
- [ ] Giữ `status`, `target_ipa`, `quality`, `comparisons`, `reasons`, `warnings` và các lỗi HTTP cũ. Bổ sung đối tượng `assessment`. Ví dụ phản hồi rút gọn ở mốc 1 với /p/ khi clip kết thúc trước pha mở.

```json
{
  "status": "compared",
  "target_ipa": "p",
  "predicted_ipa": null,
  "assessment": {
    "rules_version": "1.0",
    "mode": "descriptive",
    "visual_label": null,
    "feedback_code": "record_full_release",
    "evidence": ["closed_ms", "release"]
  }
}
```

| Điều kiện | Kết quả cho người học |
|---|---|
| `status != compared` | Không trả nhãn. Xử lý theo trạng thái hiện có. |
| `descriptive` | `visual_label: null`, mô tả hoặc hướng dẫn ghi lại. |
| `validated`, đủ bằng chứng phù hợp | `acceptable`, khẩu hình phù hợp với động tác mục tiêu. |
| `validated`, lỗi đã kiểm chứng và có bằng chứng rõ | `needs_adjustment`, nêu một điều chỉnh có hướng. |
| `validated`, bằng chứng mâu thuẫn hoặc sát biên chưa phân định | `uncertain`, giải thích điều chưa thể xác nhận. |

- [ ] Nghiệm thu khi API xử lý được bảy âm mà không đọc `linear_svm_full.json`. Test riêng trường hợp thiếu tệp SVM, thiếu MediaPipe và thiếu bộ quy tắc.

### P3 · Chuyển giao diện và phát hành phản hồi mô tả

- [ ] Cập nhật `frontend/templates/ipa_practice.html` và `frontend/assets/scripts/ipa-practice.js`. Hiển thị âm đích, một quan sát, một hành động và nút thử lại. Cho phép xem chi tiết phép đo. Giữ lời nhắc cần âm thanh với /p/, /b/, /m/.
- [ ] Ánh xạ mã phản hồi sang tiếng Việt tại một nơi. Khi thiếu `assessment`, dùng mô tả từ phép đo hiện có. Không suy ra lỗi chỉ vì `reasons` có phần tử.
- [ ] Kiểm thử trạng thái chờ, đang xử lý, quay lại, từ chối camera, lỗi dịch vụ và thành công. Kiểm tra bàn phím, thông báo qua trình đọc màn hình, tương phản và bốn chiều rộng 375, 768, 1024, 1440 px theo AGENTS.md.
- [ ] Triển khai client tương thích trước, backend mới sau. Chạy thử với webcam và video đã có. Khi có lỗi, tắt phản hồi theo quy tắc và giữ kết quả so sánh gốc. Chỉ dọn tài nguyên SVM khỏi gói ứng dụng sau khi hết thời gian theo dõi và xác nhận không còn phụ thuộc.

### P4 · Kiểm chứng trước khi mở kết luận theo âm

- [ ] Áp dụng [quy trình gắn nhãn](training/docs/mouth_labeling.md) và [bảng chú thích](training/docs/mouth_labels.csv). Thí điểm 12 người tự nguyện × 6 âm × 6 lần = 432 clip. Nếu thêm /b/ với cùng thiết kế, tổng là 504 clip. Chưa có dữ liệu duyệt cho /b/ thì giữ riêng âm này ở chế độ mô tả.
- [ ] Hai người duyệt độc lập tập chung khi tắt âm thanh, ghi khoảng thời gian làm bằng chứng, xử lý bất đồng. Không dùng yêu cầu diễn lỗi, dự đoán cũ hoặc quy tắc mới làm nhãn chuẩn. Chỉ lưu clip khi có đồng ý, dùng mã ẩn danh và thời hạn lưu rõ ràng.
- [ ] Giữ riêng 3 người làm kiểm thử cuối, luân phiên trên 9 người còn lại để hiệu chỉnh. Dựng lại mẫu và ngưỡng chỉ từ clip được duyệt phù hợp trong phần huấn luyện. Loại đoạn trùng, chồng thời gian và bản biến đổi cùng nguồn. Không để người tạo bộ tham chiếu xuất hiện trong tập kiểm thử.
- [ ] Trên cùng lượt chia, so sánh quy tắc hình học đơn thuần, thêm Procrustes, thêm DTW và kết hợp cả hai. Đo tỷ lệ báo sai trên clip phù hợp, bỏ sót trên clip cần sửa, độ phủ kết luận, tỷ lệ từ chối và độ trễ. Báo số lượng theo từng người và âm. Tách trường hợp không đủ bằng chứng khỏi lỗi phân loại.
- [ ] Chốt trước giới hạn báo sai và độ phủ tối thiểu trên tập hiệu chỉnh. Chỉ bật `validated` theo từng âm khi đủ mẫu cả hai lớp, đạt giới hạn trên người giữ ngoài và có lợi ích so với quy tắc đơn giản ở cùng độ phủ. Nếu chưa đủ bằng chứng, tiếp tục mô tả và bổ sung dữ liệu. Không chỉnh ngưỡng dựa trên tập kiểm thử cuối.

## 4. Kiểm thử và tiêu chí bàn giao

| Nhóm | Trường hợp bắt buộc |
|---|---|
| Quy tắc | Bảy âm, đúng tại biên, thiếu hệ số, chỉ RMS cao, chỉ DTW cao, tín hiệu mâu thuẫn, cấu hình không tương thích |
| Chuyển động | /p/ và /b/ thiếu pha mở, /m/ giữ khép cả đoạn, mất khung hình lúc khép, thay đổi tốc độ, cắt đầu hoặc cuối |
| API | Video lỗi, không thấy mặt, nhiều mặt, âm chưa hỗ trợ, quá giới hạn, thiếu SVM, lỗi MediaPipe, giữ tùy chọn debug |
| Hồi quy | So sánh các trường đo trước và sau trên cùng clip. Giữ các bài kiểm thử ML ngoại tuyến chạy độc lập trong môi trường huấn luyện. |

Lệnh dự kiến sau khi thêm `tests/test_mouth_rules.py` và cập nhật các kỳ vọng cũ trong `tests/test_mouth_api.py`:

```powershell
.venv\Scripts\python.exe -m unittest tests.test_mouth_features tests.test_mouth_assessment tests.test_mouth_rules tests.test_mouth_api
python -m unittest tests.test_mouth_ml
```

**Thứ tự ưu tiên:** P0 → P1 → P2 → P3. Có thể bắt đầu thu dữ liệu P4 ngay sau khi thống nhất tiêu chí gắn nhãn. Chỉ đưa kết luận phù hợp hoặc cần chỉnh lên giao diện sau P4. Tích hợp âm thanh, camera thời gian thực và điểm tổng hợp nằm ngoài đợt chuyển đổi này.
