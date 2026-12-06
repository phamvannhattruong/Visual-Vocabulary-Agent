---
title: VVA English Tutor API
sdk: gradio
sdk_version: 6.32.0
app_file: app.py
---

# VVA English Tutor API

Folder này chứa ứng dụng Gradio cung cấp endpoint `/chat_with_history` cho backend VVA. Mỗi yêu cầu chứa lịch sử riêng ở dạng JSON. Mặc định ứng dụng chạy **Qwen2.5-1.5B-Instruct Q4_K_M** trên CPU và dùng mẫu hội thoại trong tệp GGUF.

Lần đầu chạy, ứng dụng tải [tệp GGUF chính thức](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/main/qwen2.5-1.5b-instruct-q4_k_m.gguf) khoảng 1,12 GB vào bộ nhớ đệm Hugging Face. Đặt `CHAT_GGUF_PATH` nếu đã có tệp tại máy.

```powershell
python -m pip install -r deployment/hf_chat_space/requirements.txt
python deployment/hf_chat_space/app.py
```

Giữ dịch vụ Gradio chạy. Đặt các giá trị sau trong `.env` của backend VVA rồi khởi động lại backend. Với Qwen mặc định, để `CHAT_FORMAT` trống để dùng mẫu hội thoại từ GGUF.

```dotenv
CHAT_PROVIDER=hf_space
HF_CHAT_SPACE_ID=http://127.0.0.1:7860
HF_CHAT_TIMEOUT=60
```

VVA giữ Gemini làm phương án dự phòng nếu Gradio không trả lời và backend có khóa Gemini. Ở bản triển khai từ xa, thay `HF_CHAT_SPACE_ID` bằng Space ID hoặc URL Gradio mà backend truy cập được.

Để kiểm tra GGUF fine-tune hiện tại, chạy một phiên riêng với biến môi trường sau. `chatml` khớp với cấu hình trong notebook Kaggle bản 9. Khi thay checkpoint, đối chiếu template trong tokenizer đã xuất trước khi chọn cấu hình tương ứng.

```dotenv
CHAT_MODEL_REPO=DeeplearningVN/Chatbot_English
CHAT_MODEL_FILE=meta-llama-3.1-8b.Q4_K_M.gguf
CHAT_FORMAT=chatml
```

Khi triển khai lên một Space, dùng `app.py`, `requirements.txt` và README này ở thư mục gốc của Space. Cấu hình repo/token qua Variables và Secrets của Space nếu cần. Dùng Space ID của từng bản khi chạy đánh giá để biết API đang gửi yêu cầu đến checkpoint nào.
