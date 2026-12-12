from __future__ import annotations

from fastapi import APIRouter

from ...chatbot import active_provider, generate_reply
from ..core.deps import CurrentUserId
from ..models.schemas import ChatRequest, ChatResponse, ChatStatusResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get(
    "/status",
    response_model=ChatStatusResponse,
    summary="Check active chatbot provider",
)
def chat_status(_user_id: CurrentUserId) -> ChatStatusResponse:
    """Return whether the chatbot is backed by an LLM provider or local fallback."""
    provider = active_provider()
    return ChatStatusResponse(
        provider=provider,
        mode="llm" if provider is not None else "fallback",
    )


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
