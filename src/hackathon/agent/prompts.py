"""Prompt used by the account-aware chat agent."""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from ..chatbot import SYSTEM_PROMPT

AGENT_SYSTEM_PROMPT = SYSTEM_PROMPT + (
    "\n\nYou may have account tools for the signed-in user. Their results are "
    "statuses only, such as authenticated, found, empty, or unauthenticated; "
    "they never include identifiers, records, or personal data. Call the "
    "matching tool before answering whether something exists. Never invent or "
    "state specific account values (points totals, document numbers, dates, "
    "names); tell the user to open the relevant page to see the details. Only "
    "discuss the signed-in user's own account and never reveal CNP, identity "
    "document numbers, addresses, passwords, or session tokens."
)

AGENT_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", AGENT_SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="history"),
    ]
)
