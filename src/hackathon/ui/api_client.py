"""Shared HTTP client, session helpers, caching, and i18n shortcuts for the UI."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import httpx
import streamlit as st
from dotenv import load_dotenv

from hackathon.i18n import DEFAULT_LANG, t

load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
REQUEST_TIMEOUT = 30.0

DOC_TYPES = (
    "CONTRACT",
    "FISA_VOLUNTARIAT",
    "FISA_PROTECTIE",
    "CERTIFICAT",
    "RAPORT_ACTIVITATE",
)
CONTRACT_STATUSES = ("DRAFT", "GENERATED", "SIGNED", "ACTIVE", "ENDED")
BRANCHES = ("BUCURESTI", "CLUJ_NAPOCA", "TIMISOARA", "PITESTI", "BUZAU")
STAFF_ROLES = {"ADMIN", "RESPONSABIL_VOLUNTARI", "COORDONATOR_FILIALA"}
ALL_ROLES = (
    "ADMIN",
    "COORDONATOR_FILIALA",
    "RESPONSABIL_VOLUNTARI",
    "FINANCIAR",
    "EDITOR_CURS",
    "EDITOR_STIRI",
    "STAFF_EVENIMENT",
    "VOLUNTAR",
    "PARTICIPANT",
)


def current_lang() -> str:
    return str(st.session_state.get("lang", DEFAULT_LANG))


def tr(key: str, **kwargs: Any) -> str:
    return t(key, current_lang(), **kwargs)


def doc_label(doc_type: str) -> str:
    return tr(f"doc_{doc_type}")


def user_roles(user: dict[str, Any]) -> set[str]:
    return {r["role"] for r in user.get("roles", [])}


def age_on(birth_date: date) -> int:
    today = date.today()
    had_birthday = (today.month, today.day) >= (birth_date.month, birth_date.day)
    return today.year - birth_date.year - (0 if had_birthday else 1)


@st.cache_resource
def _http_client() -> httpx.Client:
    return httpx.Client(base_url=API_URL, timeout=REQUEST_TIMEOUT)


def init_state() -> None:
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("user", None)
    st.session_state.setdefault("lang", DEFAULT_LANG)


def api_request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    accept: str = "application/json",
) -> httpx.Response:
    headers = {"Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return _http_client().request(
        method,
        path,
        headers=headers,
        json=payload,
        files=files,
        data=data,
        params=params,
    )


def backend_error() -> str:
    return (
        f"Cannot reach the API at {API_URL}. Start it with "
        "`uv run uvicorn hackathon.api.main:app --reload --port 8000`."
    )


def format_api_error(response: httpx.Response) -> str:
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


@st.cache_data(ttl=20, show_spinner=False)
def cached_get_json(
    path: str,
    token: str | None,
    params_items: tuple[tuple[str, str], ...] = (),
) -> tuple[int, Any]:
    params = dict(params_items) if params_items else None
    resp = api_request("GET", path, token=token, params=params)
    try:
        body = resp.json()
    except ValueError:
        body = resp.text
    return resp.status_code, body


def invalidate_data_cache() -> None:
    cached_get_json.clear()


def download_bytes_lazy(
    path: str,
    token: str,
    accept: str = "application/pdf",
    params: dict[str, str] | None = None,
) -> bytes:
    resp = api_request("GET", path, token=token, accept=accept, params=params)
    if resp.status_code != 200:
        raise RuntimeError(format_api_error(resp))
    return resp.content


def store_session(data: dict[str, Any]) -> None:
    st.session_state.token = data["access_token"]
    st.session_state.user = data["user"]
    st.session_state.pop("nav_page", None)
    invalidate_data_cache()


def logout() -> None:
    token = st.session_state.get("token")
    if token:
        try:
            api_request("POST", "/auth/logout", token=token)
        except httpx.HTTPError:
            pass
    st.session_state.token = None
    st.session_state.user = None
    st.session_state.pop("nav_page", None)
    invalidate_data_cache()
    st.rerun()
