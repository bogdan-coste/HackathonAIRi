"""Shared state types for the chat agent."""

from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Message = dict[str, str]


class AgentState(TypedDict, total=False):
    """State shared by the agent nodes.

    The state deliberately contains no user identifier and no account records:
    only the conversation and a coarse ``status``. The resolved user id
    lives in a per-request closure owned by the tools.
    """

    messages: Annotated[list[AnyMessage], add_messages]
    status: str | None
