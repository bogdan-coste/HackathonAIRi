"""Chatbot used by the authenticated ``/chat`` endpoint.

Only the conversation messages are sent to the provider; no account or
identity details are attached. The prompt and model are composed with a
LangChain LCEL chain (``langchain_core``), so enabling LangSmith tracing shows
the exact system prompt, message history, model call, and parsed output.

Uses DeepSeek or Anthropic when an API key is available. Without a key the
assistant falls back to answering a few common onboarding questions locally so
the UI stays usable during development.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import Runnable

Message = dict[str, str]

MAX_HISTORY_MESSAGES = 20

SYSTEM_PROMPT = (
    "You are the ROSPIN assistant, a friendly and concise helper inside a "
    "signup portal. You can explain account creation, identity verification "
    "(CNP and identity document), age rules, and how to use the portal. Do not "
    "invent personal data, policies, or events. Never ask for or repeat sensitive "
    "personal data such as CNP, identity document numbers, or addresses. If you "
    "do not know something, say so and suggest contacting the organisers. Keep "
    "answers short and practical."
)

# LangSmith will trace this prompt, the formatted messages, and the model call.
CHAT_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="history"),
    ]
)


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dotenv is a project dependency
        return
    load_dotenv()


def active_provider() -> str | None:
    """Return the configured chatbot provider, or ``None`` for local mode."""
    _load_env()
    if os.getenv("DEEPSEEK_API_KEY"):
        return "DeepSeek"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "Anthropic"
    return None


def generate_reply(messages: Sequence[Message]) -> str:
    """Generate the assistant reply from the conversation alone."""
    provider = active_provider()
    if provider is None:
        return _fallback_reply(messages)

    try:
        return _invoke_provider(provider, messages)
    except Exception as exc:  # noqa: BLE001 - surface the error in the chat UI
        return (
            "I couldn't reach the language model. Check that the API key and "
            f"model name are valid.\n\n`{type(exc).__name__}: {exc}`"
        )


def _invoke_provider(
    provider: str,
    messages: Sequence[Message],
) -> str:
    chain = _build_chain(provider)
    return chain.invoke({"history": _to_chat_history(messages)})


def _build_chain(provider: str) -> Runnable:
    """Compose prompt | model | parser as a traceable LangChain chain."""
    model = _build_model(provider)
    return (CHAT_PROMPT | model | StrOutputParser()).with_config(
        run_name="rospin_chat",
        tags=["rospin", "chat", provider.lower()],
        metadata={"provider": provider},
    )


def _build_model(provider: str) -> BaseChatModel:
    if provider == "DeepSeek":
        from langchain_deepseek import ChatDeepSeek

        return ChatDeepSeek(
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            temperature=0.3,
        )

    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5"),
        temperature=0.3,
    )


def _to_chat_history(messages: Sequence[Message]) -> list[HumanMessage | AIMessage]:
    history: list[HumanMessage | AIMessage] = []
    for message in list(messages)[-MAX_HISTORY_MESSAGES:]:
        content = message.get("content", "")
        if message.get("role") == "user":
            history.append(HumanMessage(content=content))
        else:
            history.append(AIMessage(content=content))
    return history


_GREETING_RE = re.compile(r"\b(hi|hello|hey|salut|bun[ăa])\b", re.IGNORECASE)
_PASSWORD_RE = re.compile(r"\b(password|parol[ăa]|login|log in|sign in)\b", re.IGNORECASE)
_IDENTITY_RE = re.compile(r"\b(cnp|identity|identitate|buletin|pa[șs]aport|document)\b", re.IGNORECASE)
_AGE_RE = re.compile(r"\b(age|minor|adult|v[âa]rst[ăa]|minor)\b", re.IGNORECASE)
_SIGNUP_RE = re.compile(r"\b(sign ?up|register|account|cont|înscriere|inscriere)\b", re.IGNORECASE)
_HELP_RE = re.compile(r"\b(help|ajutor|what can you do|ce po[țt]i face)\b", re.IGNORECASE)


def _fallback_reply(messages: Sequence[Message]) -> str:
    user_messages = [m for m in messages if m.get("role") == "user"]
    last = user_messages[-1]["content"].strip() if user_messages else ""

    if not last:
        return (
            "Hi! I'm the ROSPIN assistant. Ask me about signup, identity "
            "verification, or logging in."
        )
    if _GREETING_RE.search(last):
        return (
            "Hi! I'm the ROSPIN assistant. I can answer questions about "
            "signup, your CNP, age rules, or logging in."
        )
    if _PASSWORD_RE.search(last):
        return (
            "Log in with the username or email you registered and your password. "
            "Passwords must be at least 10 characters and include a letter and a "
            "digit. If a login fails, check that the backend is running and that "
            "you are using the exact username or email you signed up with."
        )
    if _AGE_RE.search(last):
        return (
            "Age is checked from the date of birth you enter, and it must match "
            "the date encoded in your CNP. Signups below the organiser's minimum "
            "age (18 by default) are rejected."
        )
    if _IDENTITY_RE.search(last) or _SIGNUP_RE.search(last):
        return (
            "To create an account you need your full name, CNP, identity document "
            "series and number, residential address, date of birth, email, phone, "
            "and a username and password. The CNP must contain exactly 13 digits; "
            "the checksum is not enforced."
        )
    if _HELP_RE.search(last):
        return (
            "I can help with creating an account, CNP and identity document "
            "requirements, age rules, and login problems. This local mode only "
            "covers common questions; set `DEEPSEEK_API_KEY` or "
            "`ANTHROPIC_API_KEY` before starting Streamlit to enable full "
            "conversations."
        )
    return (
        "I'm running in local mode without an LLM key, so I can only answer a few "
        "common questions. Ask me about signup, CNP or identity documents, age "
        "rules, or login. To enable full conversations, set "
        "`DEEPSEEK_API_KEY` or `ANTHROPIC_API_KEY` and restart Streamlit."
    )
