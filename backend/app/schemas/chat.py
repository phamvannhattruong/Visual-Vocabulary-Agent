"""Conversation request and response contracts."""
from typing import Dict, List, Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    messages: List[Dict[str, str]]
    session_id: Optional[str] = None
    user_id: Optional[int] = None


class ChatResponse(BaseModel):
    reply: str


def split_user_history(messages: list[dict[str, str]]) -> tuple[str, list[dict[str, str]]]:
    """Return the last user turn and the conversation leading up to it."""
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "user":
            history = [
                message for message in messages[:index]
                if message.get("role") in ("user", "assistant") and message.get("content")
            ]
            return messages[index].get("content", "").strip(), history
    return "", []
