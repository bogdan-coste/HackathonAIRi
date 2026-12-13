from __future__ import annotations

from fastapi import APIRouter

from ...agent import run_chat_agent
from ...chatbot import active_provider
from ..core.deps import BearerCredentials
from ..models.schemas import ChatRequest, ChatResponse, ChatStatusResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get(
    "/status",
    response_model=ChatStatusResponse,
    summary="Check active chatbot provider",
)
def chat_status() -> ChatStatusResponse:
    """Return whether the chatbot is backed by an LLM provider or local fallback."""
    provider = active_provider()
    return ChatStatusResponse(
        provider=provider,
        mode="llm" if provider is not None else "fallback",
    )


@router.post("", response_model=ChatResponse, summary="Ask the assistant")
def chat(payload: ChatRequest, credentials: BearerCredentials) -> ChatResponse:
    """Generate a reply for the conversation.

    The bearer token is optional. When present and valid, the LangGraph agent
    resolves the account with ``find_user_by_token`` and may call status-only
    account tools for that same user. The model never receives the user id or
    any account records; tool results are coarse statuses only. Without a token
    it answers naturally and no account tools are bound.
    """
    token = (
        credentials.credentials
        if credentials is not None and credentials.scheme.lower() == "bearer"
        else None
    )
    reply = run_chat_agent(
        token,
        [{"role": message.role, "content": message.content} for message in payload.messages],
    )
    return ChatResponse(reply=reply, provider=active_provider())
