"""Floating ROSPIN chatbot: a bottom-right icon that opens a small chat window."""

from __future__ import annotations

import httpx
import streamlit as st

from ..api_client import api_request, format_api_error, tr

_MAX_CONTEXT_MESSAGES = 20
_MAX_VISIBLE_MESSAGES = 8

_CHAT_CSS = """
<style>
.st-key-rospin_chat_widget {
    position: fixed !important;
    right: 1.25rem;
    bottom: 1.25rem;
    z-index: 1000;
    width: max-content;
    max-width: calc(100vw - 2rem);
}

/* Floating action button */
.st-key-rospin_chat_fab button {
    width: 3.6rem !important;
    height: 3.6rem !important;
    min-height: 3.6rem !important;
    padding: 0 !important;
    border-radius: 50% !important;
    border: 1px solid rgba(248, 250, 252, 0.2) !important;
    background: linear-gradient(135deg, #C8675E 0%, #38BDF8 120%) !important;
    color: #FFFFFF !important;
    font-size: 1.5rem !important;
    line-height: 1 !important;
    box-shadow: 0 14px 34px rgba(2, 6, 23, 0.55) !important;
    transition: transform 120ms ease, box-shadow 120ms ease;
}
.st-key-rospin_chat_fab button:hover {
    transform: translateY(-2px);
    box-shadow: 0 18px 40px rgba(56, 189, 248, 0.35) !important;
}

/* Popover panel */
.st-key-rospin_chat_panel {
    width: min(23rem, calc(100vw - 2rem));
    padding: 0.85rem 0.95rem 0.95rem;
    border-radius: 16px !important;
    border: 1px solid rgba(148, 163, 184, 0.24) !important;
    background: rgba(9, 15, 30, 0.97) !important;
    box-shadow: 0 24px 60px rgba(2, 6, 23, 0.65) !important;
    backdrop-filter: blur(14px);
}
.st-key-rospin_chat_panel [data-testid="stForm"] {
    border: none !important;
    padding: 0 !important;
}
.st-key-rospin_chat_history {
    margin-top: 0.35rem;
}
</style>
"""


def _ask(token: str, message: str) -> None:
    """Append the user message, call ``/chat``, and store the assistant reply."""
    messages: list[tuple[str, str]] = st.session_state.rospin_chat_messages
    messages.append(("user", message))

    payload = {
        "messages": [
            {"role": role, "content": content}
            for role, content in messages[-_MAX_CONTEXT_MESSAGES:]
        ]
    }
    try:
        response = api_request("POST", "/chat", token=token, payload=payload)
    except httpx.HTTPError:
        messages.append(("assistant", tr("chat_error")))
    else:
        if response.status_code == 200:
            try:
                reply = str(response.json().get("reply") or "").strip()
            except ValueError:
                reply = ""
            messages.append(("assistant", reply or tr("chat_error")))
        else:
            messages.append(("assistant", format_api_error(response)))

    st.rerun()


def _render_panel(token: str) -> None:
    with st.container(key="rospin_chat_panel", border=True):
        title_col, close_col = st.columns([5, 1], vertical_alignment="center")
        title_col.markdown(f"**🤖 {tr('chat_title')}**")
        if close_col.button(
            "✕",
            key="rospin_chat_close",
            help=tr("chat_close"),
            width="stretch",
        ):
            st.session_state.rospin_chat_open = False
            st.rerun()

        with st.container(height=280, border=False, key="rospin_chat_history"):
            for role, content in st.session_state.rospin_chat_messages[
                -_MAX_VISIBLE_MESSAGES:
            ]:
                with st.chat_message(role):
                    st.markdown(content)

        with st.form("rospin_chat_form", clear_on_submit=True, border=False):
            message = st.text_input(
                tr("chat_placeholder"),
                placeholder=tr("chat_placeholder"),
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button(
                tr("chat_send"),
                type="primary",
                width="stretch",
            )

        if submitted and message.strip():
            _ask(token, message.strip())


def render_chat_widget(token: str | None) -> None:
    """Render the floating chatbot button/panel when a session token exists."""
    if not token:
        return

    st.session_state.setdefault("rospin_chat_open", False)
    st.session_state.setdefault(
        "rospin_chat_messages",
        [("assistant", tr("chat_welcome"))],
    )

    st.markdown(_CHAT_CSS, unsafe_allow_html=True)

    with st.container(key="rospin_chat_widget"):
        if st.session_state.rospin_chat_open:
            _render_panel(token)
        elif st.button(
            "💬",
            key="rospin_chat_fab",
            help=tr("chat_fab_help"),
        ):
            st.session_state.rospin_chat_open = True
            st.rerun()
