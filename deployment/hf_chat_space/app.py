"""Stateless Gradio chat endpoint for the VVA backend."""

import os
from functools import lru_cache

import gradio as gr
from huggingface_hub import hf_hub_download
from llama_cpp import Llama

DEFAULT_MODEL_REPO = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
DEFAULT_MODEL_FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"


@lru_cache(maxsize=1)
def get_model():
    path = os.getenv("CHAT_GGUF_PATH") or hf_hub_download(
        repo_id=os.getenv("CHAT_MODEL_REPO", DEFAULT_MODEL_REPO),
        filename=os.getenv("CHAT_MODEL_FILE", DEFAULT_MODEL_FILE),
    )
    return Llama(
        model_path=path,
        chat_format=os.getenv("CHAT_FORMAT") or None,
        n_gpu_layers=0,
        n_ctx=4096,
        verbose=False,
    )


def reply_with_history(message, history, system_message, max_tokens, temperature, top_p):
    if not message or not message.strip():
        raise gr.Error("Enter a question.")
    if history is not None and not isinstance(history, list):
        raise gr.Error("History must be an array of user and assistant messages.")

    turns = [{"role": "system", "content": system_message}]
    for turn in history or []:
        if not isinstance(turn, dict) or turn.get("role") not in ("user", "assistant"):
            raise gr.Error("History only accepts user and assistant messages.")
        if not isinstance(turn.get("content"), str):
            raise gr.Error("Each history message needs text content.")
        turns.append({"role": turn["role"], "content": turn["content"]})
    turns.append({"role": "user", "content": message.strip()})

    result = get_model().create_chat_completion(
        messages=turns,
        max_tokens=max(1, min(int(max_tokens), 512)),
        temperature=float(temperature),
        top_p=float(top_p),
    )
    answer = result["choices"][0]["message"]["content"]
    if not answer or not answer.strip():
        raise gr.Error("The model returned an empty answer.")
    return answer.strip()


demo = gr.Interface(
    fn=reply_with_history,
    inputs=[
        gr.Textbox(label="Message"),
        gr.JSON(label="History", value=[]),
        gr.Textbox(label="System message", value="You are an English-learning tutor."),
        gr.Number(label="Max tokens", value=256),
        gr.Number(label="Temperature", value=0.7),
        gr.Number(label="Top p", value=0.9),
    ],
    outputs=gr.Textbox(label="Reply"),
    api_name="chat_with_history",
    concurrency_limit=1,
    analytics_enabled=False,
)


if __name__ == "__main__":
    get_model()
    demo.launch()
