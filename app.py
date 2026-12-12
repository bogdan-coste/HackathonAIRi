"""Streamlit frontend: signup/login, authenticated landing page, and chatbot."""

from __future__ import annotations

import os
from datetime import date

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
REQUEST_TIMEOUT = 20.0

st.set_page_config(
    page_title="ROSPIN Assistant",
    page_icon="🤖",
    layout="wide",
)


def _init_state() -> None:
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("user", None)
    st.session_state.setdefault("messages", None)


def _api_request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    payload: dict | None = None,
) -> httpx.Response:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.request(
        method,
        f"{API_URL}{path}",
        headers=headers,
        json=payload,
        timeout=REQUEST_TIMEOUT,
    )


def _backend_error() -> str:
    return (
        f"Cannot reach the API at {API_URL}. Start it with "
        "`uv run uvicorn hackathon.api.main:app --reload --port 8000`."
    )


def _format_api_error(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"Request failed ({response.status_code})."

    detail = body.get("detail") if isinstance(body, dict) else body
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        return str(detail.get("message") or detail)
    if isinstance(detail, list):
        lines = []
        for item in detail:
            if not isinstance(item, dict):
                lines.append(str(item))
                continue
            location = ".".join(
                str(part)
                for part in item.get("loc", ())
                if part not in {"body", "query", "path"}
            )
            message = str(item.get("msg", "Invalid value")).removeprefix(
                "Value error, "
            )
            lines.append(f"{location}: {message}" if location else message)
        return "\n\n".join(f"- {line}" for line in lines)
    return f"Request failed ({response.status_code})."


def _store_session(data: dict) -> None:
    st.session_state.token = data["access_token"]
    st.session_state.user = data["user"]
    st.session_state.messages = None


def _logout() -> None:
    token = st.session_state.get("token")
    if token:
        try:
            _api_request("POST", "/auth/logout", token=token)
        except httpx.HTTPError:
            pass
    st.session_state.token = None
    st.session_state.user = None
    st.session_state.messages = None
    st.rerun()


def _render_login_form() -> None:
    with st.form("login_form"):
        identifier = st.text_input(
            "Username or email",
            placeholder="ionpopescu",
        )
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary")

    if not submitted:
        return
    if not identifier.strip() or not password:
        st.error("Enter your username or email and your password.")
        return

    try:
        response = _api_request(
            "POST",
            "/auth/login",
            payload={"username": identifier.strip(), "password": password},
        )
    except httpx.HTTPError:
        st.error(_backend_error())
        return

    if response.status_code == 200:
        _store_session(response.json())
        st.rerun()
    else:
        st.error(_format_api_error(response))


def _render_signup_form() -> None:
    st.caption(
        "All fields are required. Your CNP must contain exactly 13 digits; "
        "the checksum is not enforced."
    )

    with st.form("signup_form"):
        full_name = st.text_input(
            "Full name (Nume și prenume)",
            placeholder="Ion Popescu",
            max_chars=120,
        )

        col1, col2 = st.columns(2)
        cnp = col1.text_input(
            "CNP",
            placeholder="1900101123457",
            max_chars=13,
            help="13 digits. The format is checked; the checksum is not enforced.",
        )
        date_of_birth = col2.date_input(
            "Date of birth",
            value=date(2000, 1, 1),
            min_value=date(1900, 1, 1),
            max_value=date.today(),
            format="YYYY-MM-DD",
        )

        col1, col2 = st.columns(2)
        id_series = col1.text_input(
            "ID series (Serie CI / pașaport)",
            placeholder="RR",
            max_chars=2,
        )
        id_number = col2.text_input(
            "ID number (Număr CI / pașaport)",
            placeholder="123456",
            max_chars=9,
        )

        address = st.text_input(
            "Full residential address (Adresă de domiciliu)",
            placeholder="Str. Florilor 12, ap. 3, Cluj-Napoca, Cluj",
            max_chars=250,
        )

        col1, col2 = st.columns(2)
        email = col1.text_input(
            "Email",
            placeholder="ion.popescu@example.com",
            max_chars=254,
        )
        phone = col2.text_input(
            "Phone",
            placeholder="+40712345678",
            max_chars=24,
        )

        col1, col2 = st.columns(2)
        username = col1.text_input(
            "Username",
            placeholder="ionpopescu",
            max_chars=32,
        )
        password = col2.text_input(
            "Password",
            type="password",
            help="At least 10 characters, including a letter and a digit.",
            max_chars=128,
        )
        confirm_password = st.text_input(
            "Confirm password",
            type="password",
            max_chars=128,
        )

        submitted = st.form_submit_button("Sign up", type="primary")

    if not submitted:
        return
    if password != confirm_password:
        st.error("Passwords do not match.")
        return

    payload = {
        "full_name": full_name,
        "cnp": cnp,
        "id_document_series": id_series,
        "id_document_number": id_number,
        "address": address,
        "date_of_birth": date_of_birth.isoformat(),
        "email": email,
        "phone": phone,
        "username": username,
        "password": password,
    }

    try:
        response = _api_request("POST", "/auth/signup", payload=payload)
    except httpx.HTTPError:
        st.error(_backend_error())
        return

    if response.status_code != 201:
        st.error(_format_api_error(response))
        return

    try:
        login_response = _api_request(
            "POST",
            "/auth/login",
            payload={"username": username, "password": password},
        )
    except httpx.HTTPError:
        login_response = None

    if login_response is not None and login_response.status_code == 200:
        _store_session(login_response.json())
        st.rerun()

    st.success("Account created. Log in with your new credentials.")


def _render_auth() -> None:
    st.title("ROSPIN Assistant")
    st.caption("Sign in or create an account to continue.")

    _, center, _ = st.columns([1, 1.4, 1])
    with center:
        login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
        with login_tab:
            _render_login_form()
        with signup_tab:
            _render_signup_form()


def _render_sidebar(user: dict) -> None:
    with st.sidebar:
        st.subheader("ROSPIN")
        st.write(f"**{user['name']}**")
        st.caption(f"@{user['username']}")
        if st.button("Log out", type="secondary"):
            _logout()

        st.divider()
        st.caption("Chatbot: authenticated backend session")


def _request_chat_reply(messages: list[dict]) -> tuple[str | None, str | None]:
    """Send the conversation to the backend using the stored session token."""
    payload = {
        "messages": [
            {"role": message["role"], "content": message["content"]}
            for message in messages
        ]
    }
    try:
        response = _api_request(
            "POST",
            "/chat",
            token=st.session_state.token,
            payload=payload,
        )
    except httpx.HTTPError:
        return None, _backend_error()

    if response.status_code == 401:
        _logout()

    if response.status_code != 200:
        return None, _format_api_error(response)

    return response.json().get("reply"), None


def _render_chat() -> None:
    st.subheader("ROSPIN Assistant")
    st.caption(
        "Every message is sent to the backend with your session token. "
        "Profile details are never attached to the request."
    )

    if not st.session_state.messages:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Hi! I'm the ROSPIN assistant. Ask me about your account, "
                    "identity verification, or how to get started."
                ),
            }
        ]

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask me anything...")
    if not prompt:
        return

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            reply, error = _request_chat_reply(st.session_state.messages)
        if error:
            st.error(error)
        else:
            st.markdown(reply)

    if reply is not None:
        st.session_state.messages.append({"role": "assistant", "content": reply})


def _render_landing() -> None:
    user = st.session_state.user
    first_name = user["name"].split()[0]

    _render_sidebar(user)

    st.title(f"Welcome, {first_name} 👋")
    st.caption("You are signed in. Your account is ready to use.")

    with st.container(border=True):
        col1, col2, col3 = st.columns(3)
        col1.markdown(f"**Email**  \n{user['email']}")
        col2.markdown(f"**Phone**  \n{user['phone']}")
        col3.markdown(f"**Username**  \n{user['username']}")

    with st.expander("Profile details"):
        st.write(f"**Name:** {user['name']}")
        st.write(f"**CNP:** {user['cnp']}")
        st.write(
            "**Identity document:** "
            f"{user['id_document_series']} {user['id_document_number']}"
        )
        st.write(f"**Address:** {user['address']}")
        st.write(f"**Date of birth:** {user['birthDate'] or '—'}")
        st.write(f"**Branch:** {user['branch'] or '—'}")
        role_labels = [
            f"{role['role']} ({role['branch'] or 'all branches'})"
            for role in user.get("roles", [])
        ]
        st.write(f"**Roles:** {', '.join(role_labels) or '—'}")

    st.divider()
    _render_chat()


_init_state()

if st.session_state.token and st.session_state.user:
    _render_landing()
else:
    _render_auth()
