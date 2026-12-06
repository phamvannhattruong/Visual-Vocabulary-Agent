"""Conversational tutor API endpoints."""
import asyncio
import json
import logging
import os
from functools import lru_cache
from typing import TYPE_CHECKING

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse

from backend.app.schemas import ChatRequest, ChatResponse
from backend.app.schemas.chat import split_user_history
from backend.app.db.crud import background_save_chat_log
from backend.app.services.agents.chat import DEFAULT_SYSTEM_PROMPT, UNAVAILABLE_REPLY

logger = logging.getLogger("backend.app.api.routes.chat")
router = APIRouter(tags=["chat"])

if TYPE_CHECKING:
    from backend.app.services.agents.chat import ChatAgent

SYSTEM_PROMPT = DEFAULT_SYSTEM_PROMPT


@lru_cache
def get_chat_agent() -> "ChatAgent":
    from backend.app.services.agents.chat import ChatAgent

    return ChatAgent(
        space_id=os.getenv("HF_CHAT_SPACE_ID", "DeeplearningVN/VVA"),
        system_prompt=SYSTEM_PROMPT,
    )


def with_system_prompt(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Use one trusted tutor instruction for every request."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        *(message for message in messages if message.get("role") != "system"),
    ]


@router.post("/chat-bot", response_model=ChatResponse)
@router.post("/chat", response_model=ChatResponse)
async def chat_with_agent(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
):
    user_message, _ = split_user_history(request.messages)
    try:
        # Non-blocking async thread execution to avoid freezing the FastAPI event loop
        reply = await asyncio.to_thread(
            get_chat_agent().generate_response,
            with_system_prompt(request.messages),
        )
    except Exception as exc:
        logger.exception("Chatbot failed to generate response")
        raise HTTPException(status_code=500, detail=UNAVAILABLE_REPLY) from exc

    if not reply.strip() or reply == UNAVAILABLE_REPLY:
        raise HTTPException(status_code=503, detail=UNAVAILABLE_REPLY)

    background_tasks.add_task(
        background_save_chat_log,
        session_id=request.session_id,
        user_message=user_message,
        bot_response=reply,
        user_id=request.user_id,
        ip_address=http_request.client.host if http_request.client else None,
    )
    return ChatResponse(reply=reply)


@router.post("/chat/stream")
async def chat_stream_endpoint(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
):
    user_message, _ = split_user_history(request.messages)
    client_ip = http_request.client.host if http_request.client else None

    def event_stream():
        collected_chunks = []
        provider, model = "unavailable", None

        def record_provider(name: str, identifier: str | None) -> None:
            nonlocal provider, model
            provider, model = name, identifier

        try:
            for chunk in get_chat_agent().stream_response(
                with_system_prompt(request.messages), on_provider=record_provider
            ):
                if provider == "unavailable":
                    break
                if chunk:
                    collected_chunks.append(chunk)
                    event = {"content": chunk, "provider": provider, "model": model}
                    yield f"data: {json.dumps(event)}\n\n"
        except Exception:
            logger.exception("Error during stream generation")
            provider = "unavailable"

        full_reply = "".join(collected_chunks)
        if provider == "unavailable" or not full_reply.strip():
            event = {"error": UNAVAILABLE_REPLY, "provider": "unavailable", "model": None}
            yield f"data: {json.dumps(event)}\n\n"
            return

        background_tasks.add_task(
            background_save_chat_log,
            session_id=request.session_id,
            user_message=user_message,
            bot_response=full_reply,
            user_id=request.user_id,
            ip_address=client_ip,
        )
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/hf", response_model=ChatResponse)
@router.post("/chat-hf", response_model=ChatResponse)
async def chat_with_hf_space(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
):
    """
    Conversational tutor endpoint powered by Hugging Face Space (DeeplearningVN/chatbot-english).
    Uses gradio_client to interact with the remote chatbot space.
    """
    user_message, history = split_user_history(request.messages)
    if not user_message:
        raise HTTPException(status_code=400, detail="User message cannot be empty")

    try:
        from backend.app.services.agents.hf_space_client import call_hf_chatbot

        reply = await asyncio.to_thread(
            call_hf_chatbot,
            message=user_message,
            history=history,
            system_message=SYSTEM_PROMPT,
        )
        client_ip = http_request.client.host if http_request.client else None

        # Asynchronously persist chat log to database
        background_tasks.add_task(
            background_save_chat_log,
            session_id=request.session_id,
            user_message=user_message,
            bot_response=reply,
            user_id=request.user_id,
            ip_address=client_ip,
        )
        return ChatResponse(reply=reply)
    except Exception as exc:
        logger.error(f"Hugging Face Space Chatbot service error: {exc}")
        raise HTTPException(
            status_code=502,
            detail=f"Hugging Face Space Chatbot service error: {exc}",
        ) from exc

