---
title: VVA English Tutor API
sdk: gradio
sdk_version: 6.32.0
app_file: app.py
---

# VVA English Tutor API

Folder này chứa ứng dụng Gradio cung cấp endpoint `/chat_with_history` cho backend VVA. Mỗi yêu cầu chứa lịch sử riêng ở dạng JSON. Mặc định ứng dụng dùng Llama 3.1 8B Instruct Q4_K_M làm baseline.

Chạy cục bộ với Python đã cài các gói trong `requirements.txt`. Lần đầu chạy, ứng dụng sẽ tải file GGUF khoảng 4.9 GB. Đặt `CHAT_GGUF_PATH` nếu đã có file tại máy.

```powershell
python -m pip install -r deployment/hf_chat_space/requirements.txt
python deployment/hf_chat_space/app.py
```

Để backend VVA dùng bản Gradio cục bộ, đặt các giá trị sau trong môi trường của backend rồi khởi động lại.

```dotenv
CHAT_PROVIDER=hf_space
HF_CHAT_SPACE_ID=http://127.0.0.1:7860
HF_CHAT_TIMEOUT=60
```

Để kiểm tra GGUF fine-tune hiện tại, chạy một phiên riêng với biến môi trường sau. `chatml` khớp với cấu hình trong notebook Kaggle bản 9. Khi thay checkpoint, đối chiếu template trong tokenizer đã xuất trước khi chọn cấu hình tương ứng.

```dotenv
CHAT_MODEL_REPO=DeeplearningVN/Chatbot_English
CHAT_MODEL_FILE=meta-llama-3.1-8b.Q4_K_M.gguf
CHAT_FORMAT=chatml
```

Khi triển khai lên một Space, dùng `app.py`, `requirements.txt` và README này ở thư mục gốc của Space. Cấu hình repo/token qua Variables và Secrets của Space nếu cần. Dùng Space ID của từng bản khi chạy đánh giá để biết API đang gửi yêu cầu đến checkpoint nào.
