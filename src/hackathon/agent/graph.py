"""LangGraph wiring for the chat agent.

The graph has three steps:

``identify``  resolves the bearer token with
              :func:`hackathon.find_user.find_user_by_token`. The resolved user
              id is kept in a per-request closure used only by the tools; the
              graph state receives just a coarse ``status``. Without a
              valid token the assistant answers naturally and no tools are
              bound.
``assistant`` calls the chat model and either produces an answer or requests
              tool calls.
``tools``     executes the status-only account tools through LangGraph's
              ``ToolNode`` and returns to ``assistant`` until it produces a
              final answer.

The model never receives the user id or account records — only statuses such
as ``authenticated``, ``found``, or ``empty``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode

from ..chatbot import (
    CHAT_PROMPT,
    _build_model,
    _fallback_reply,
    _to_chat_history,
    active_provider,
)
from ..find_user import find_user_by_token
from .prompts import AGENT_PROMPT
from .state import AgentState, Message
from .tools import build_account_tools


def build_agent_graph(
    token: str | None,
    *,
    model: BaseChatModel | None = None,
) -> CompiledStateGraph:
    """Compile the graph for one request.

    The raw token and the resolved user id are captured in this function's
    closure and never enter ``AgentState``, so they cannot reach the model or
    trace payloads. Pass ``model`` to inject a fake model in tests.
    """
    principal: dict[str, int | None] = {"user_id": None}
    account_tools = build_account_tools(principal)

    def identify(state: AgentState) -> dict[str, Any]:
        resolved: dict[str, Any] | None = None
        if token and token.strip():
            try:
                resolved = find_user_by_token(token)
            except (FileNotFoundError, ValueError, sqlite3.Error):
                resolved = None
        principal["user_id"] = int(resolved["id"]) if resolved is not None else None
        return {"status": "authenticated" if resolved is not None else "anonymous"}

    def assistant(state: AgentState) -> dict[str, Any]:
        chat_model: BaseChatModel = model or _build_model("DeepSeek")
        prompt = CHAT_PROMPT
        if state.get("status") == "authenticated":
            chat_model = chat_model.bind_tools(account_tools)  # type: ignore[assignment]
            prompt = AGENT_PROMPT
        reply = (prompt | chat_model).invoke({"history": state.get("messages", [])})
        return {"messages": [reply]}

    def next_step(state: AgentState) -> str:
        messages = state.get("messages") or []
        if not messages:
            return END
        last = messages[-1]
        return "tools" if getattr(last, "tool_calls", None) else END

    builder = StateGraph(AgentState)
    builder.add_node("identify", identify)
    builder.add_node("assistant", assistant)
    builder.add_node("tools", ToolNode(account_tools))
    builder.add_edge(START, "identify")
    builder.add_edge("identify", "assistant")
    builder.add_conditional_edges(
        "assistant",
        next_step,
        {"tools": "tools", END: END},
    )
    builder.add_edge("tools", "assistant")
    return builder.compile()


def run_chat_agent(token: str | None, messages: Sequence[Message]) -> str:
    """Run the agent and return the final assistant text.

    Without an API key the existing regex fallback answers instead, so the chat
    endpoint keeps working during local development.
    """
    if active_provider() is None:
        return _fallback_reply(messages)

    graph = build_agent_graph(token)
    try:
        result = graph.invoke({"messages": _to_chat_history(messages)})
    except Exception as exc:  # noqa: BLE001 - surface the error in the chat UI
        return (
            "I couldn't reach the language model. Check that the API key and "
            f"model name are valid.\n\n`{type(exc).__name__}: {exc}`"
        )

    reply = result["messages"][-1]
    content = reply.content
    return content if isinstance(content, str) else str(content)
