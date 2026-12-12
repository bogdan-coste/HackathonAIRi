from __future__ import annotations

from fastapi import APIRouter

from ..chatbot import active_provider, generate_reply
from .auth import CurrentUserId
from .schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, summary="Ask the assistant")
def chat(payload: ChatRequest, _user_id: CurrentUserId) -> ChatResponse:
    """Generate a reply for the conversation.

    The session token only authorizes the request; user profile fields are
    never read or forwarded to the language model.
    """
    reply = generate_reply(
        [{"role": message.role, "content": message.content} for message in payload.messages]
    )
    return ChatResponse(reply=reply, provider=active_provider())
