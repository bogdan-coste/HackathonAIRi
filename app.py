"""Responsive ROSPIN Streamlit frontend: auth, filled documents, admin layouts, FTS5 search, and i18n (RO/EN)."""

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

st.set_page_config(
    page_title="ROSPIN Platform – Documente Voluntariat",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="auto",
)

ROSPIN_BRAND_SVG = (
    '<svg width="34" height="34" viewBox="0 0 40 40" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<circle cx="20" cy="20" r="18" stroke="rgba(248,250,252,0.22)" stroke-width="1.2"/>'
    '<ellipse cx="20" cy="20" rx="16" ry="7" transform="rotate(-28 20 20)" stroke="#C8675E" stroke-width="2"/>'
    '<circle cx="20" cy="20" r="4.5" fill="#F8FAFC"/>'
    '<circle cx="31.5" cy="13.5" r="2.6" fill="#38BDF8"/>'
    "</svg>"
)

RESPONSIVE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

.stApp {
    background:
        radial-gradient(900px 480px at 85% -5%, rgba(56, 189, 248, 0.13), transparent 60%),
        radial-gradient(760px 420px at 10% 0%, rgba(200, 103, 94, 0.14), transparent 58%),
        linear-gradient(180deg, #060914 0%, #090F1E 55%, #060914 100%) !important;
    color: #F8FAFC !important;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
}

header[data-testid="stHeader"] {
    background: rgba(6, 9, 20, 0.72) !important;
    backdrop-filter: blur(10px);
    border-bottom: 1px solid rgba(148, 163, 184, 0.12);
}

/* Hide Streamlit Deploy button, developer menu, and footer */
.stAppDeployButton,
div[data-testid="stToolbarActions"],
div[data-testid="stMainMenu"],
#MainMenu,
footer {
    display: none !important;
    visibility: hidden !important;
}

section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B1222 0%, #070B16 100%) !important;
    border-right: 1px solid rgba(148, 163, 184, 0.14) !important;
}

.block-container {
    max-width: 1120px;
    padding-top: 2.25rem;
    padding-bottom: 3rem;
}

h1, h2, h3, h4 {
    font-family: 'Space Grotesk', 'Inter', sans-serif !important;
    letter-spacing: -0.02em;
    color: #F8FAFC !important;
}

.rospin-hero {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 1.25rem 1.5rem;
    margin-bottom: 1.25rem;
    border-radius: 14px;
    background:
        radial-gradient(480px 180px at 95% 15%, rgba(200, 103, 94, 0.22), transparent 65%),
        linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(11, 18, 34, 0.88));
    border: 1px solid rgba(148, 163, 184, 0.18);
    box-shadow: 0 12px 32px rgba(2, 6, 23, 0.45);
}
.rospin-hero-left { display: flex; align-items: center; gap: 0.9rem; }
.rospin-wordmark {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.35rem;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: #FFFFFF;
    line-height: 1.1;
}
.rospin-tagline {
    font-size: 0.78rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #94A3B8;
    margin-top: 0.15rem;
}
.rospin-pillars { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.rospin-pill {
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    padding: 0.25rem 0.65rem;
    border-radius: 999px;
    background: rgba(248, 250, 252, 0.06);
    border: 1px solid rgba(148, 163, 184, 0.22);
    color: #CBD5E1;
}
.rospin-pill-accent {
    background: rgba(200, 103, 94, 0.18);
    border-color: rgba(200, 103, 94, 0.48);
    color: #F8C4BD;
}

.rospin-sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding-bottom: 0.75rem;
    margin-bottom: 0.75rem;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

div[data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(15, 23, 42, 0.62) !important;
    border: 1px solid rgba(148, 163, 184, 0.18) !important;
    border-radius: 12px !important;
    backdrop-filter: blur(8px);
    transition: border-color 0.18s ease, box-shadow 0.18s ease;
}
div[data-testid="stVerticalBlockBorderWrapper"]:hover {
    border-color: rgba(200, 103, 94, 0.42) !important;
}

details[data-testid="stExpander"] {
    background: rgba(15, 23, 42, 0.52) !important;
    border: 1px solid rgba(148, 163, 184, 0.18) !important;
    border-radius: 12px !important;
}

button[kind="primary"] {
    background: linear-gradient(135deg, #C8675E 0%, #B2524A 100%) !important;
    border: 1px solid rgba(255, 255, 255, 0.14) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
    border-radius: 9px !important;
    box-shadow: 0 4px 14px rgba(200, 103, 94, 0.28);
}
button[kind="primary"]:hover {
    background: linear-gradient(135deg, #D9776E 0%, #C8675E 100%) !important;
}
button[kind="secondary"],
div[data-testid="stDownloadButton"] button {
    background: rgba(30, 41, 59, 0.75) !important;
    border: 1px solid rgba(148, 163, 184, 0.25) !important;
    color: #F1F5F9 !important;
    border-radius: 9px !important;
}
button[kind="secondary"]:hover,
div[data-testid="stDownloadButton"] button:hover {
    border-color: #C8675E !important;
    color: #FFFFFF !important;
}

div[data-testid="stSegmentedControl"] [role="radiogroup"],
div[data-testid="stButtonGroup"] {
    flex-wrap: wrap !important;
    gap: 0.4rem !important;
}
div[data-testid="stSegmentedControl"] button[aria-checked="true"],
div[data-testid="stButtonGroup"] button[aria-pressed="true"] {
    background: rgba(200, 103, 94, 0.22) !important;
    border-color: #C8675E !important;
    color: #FFFFFF !important;
}

div[data-testid="stMetric"] {
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 12px;
    padding: 0.85rem 1rem;
}

div[data-testid="stMarkdownContainer"] p,
div[data-testid="stMarkdownContainer"] code {
    overflow-wrap: anywhere;
    word-break: break-word;
}

button:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
    outline: 2px solid #38BDF8 !important;
    outline-offset: 2px !important;
}

mark {
    background-color: rgba(250, 204, 21, 0.92);
    color: #060914;
    padding: 0.05rem 0.25rem;
    border-radius: 4px;
    font-weight: 700;
}

@media (max-width: 640px) {
    .block-container {
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        padding-top: 2.75rem !important;
    }
    .rospin-hero {
        flex-direction: column;
        align-items: flex-start;
        padding: 1rem;
    }
    h1 { font-size: 1.45rem !important; line-height: 1.25 !important; }
    h2, h3 { font-size: 1.15rem !important; }
    div[data-testid="stHorizontalBlock"] {
        flex-direction: column !important;
        gap: 0.5rem !important;
    }
    div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }
    button[kind="primary"],
    button[kind="secondary"],
    div[data-testid="stDownloadButton"] button {
        min-height: 2.6rem !important;
        width: 100% !important;
    }
}
</style>
"""


def _lang() -> str:
    return str(st.session_state.get("lang", DEFAULT_LANG))


def _tr(key: str, **kwargs: Any) -> str:
    return t(key, _lang(), **kwargs)


def _doc_label(doc_type: str) -> str:
    return _tr(f"doc_{doc_type}")


@st.cache_resource
def _http_client() -> httpx.Client:
    return httpx.Client(base_url=API_URL, timeout=REQUEST_TIMEOUT)


def _init_state() -> None:
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("user", None)
    st.session_state.setdefault("lang", DEFAULT_LANG)


def _user_roles(user: dict[str, Any]) -> set[str]:
    return {r["role"] for r in user.get("roles", [])}


def _api_request(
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


@st.cache_data(ttl=20, show_spinner=False)
def _cached_get_json(
    path: str,
    token: str | None,
    params_items: tuple[tuple[str, str], ...] = (),
) -> tuple[int, Any]:
    params = dict(params_items) if params_items else None
    resp = _api_request("GET", path, token=token, params=params)
    try:
        body = resp.json()
    except ValueError:
        body = resp.text
    return resp.status_code, body


def _invalidate_data_cache() -> None:
    _cached_get_json.clear()


def _download_bytes_lazy(
    path: str,
    token: str,
    accept: str = "application/pdf",
    params: dict[str, str] | None = None,
) -> bytes:
    resp = _api_request("GET", path, token=token, accept=accept, params=params)
    if resp.status_code != 200:
        raise RuntimeError(_format_api_error(resp))
    return resp.content


def _store_session(data: dict[str, Any]) -> None:
    st.session_state.token = data["access_token"]
    st.session_state.user = data["user"]
    st.session_state.pop("nav_page", None)
    _invalidate_data_cache()


def _logout() -> None:
    token = st.session_state.get("token")
    if token:
        try:
            _api_request("POST", "/auth/logout", token=token)
        except httpx.HTTPError:
            pass
    st.session_state.token = None
    st.session_state.user = None
    st.session_state.pop("nav_page", None)
    _invalidate_data_cache()
    st.rerun()


def _render_language_picker(key: str) -> None:
    choice = st.segmented_control(
        _tr("language"),
        options=["RO", "EN"],
        default=_lang().upper(),
        key=key,
        label_visibility="collapsed",
    )
    if choice and choice.lower() != _lang():
        st.session_state.lang = choice.lower()
        st.session_state.pop("nav_page", None)
        st.session_state.pop("auth_mode", None)
        st.rerun()


def _render_hero_banner(subtitle: str, badge: str = "ROSPIN Platform") -> None:
    st.html(
        f"""
        <div class="rospin-hero">
            <div class="rospin-hero-left">
                {ROSPIN_BRAND_SVG}
                <div>
                    <div class="rospin-wordmark">ROSPIN</div>
                    <div class="rospin-tagline">{subtitle}</div>
                </div>
            </div>
            <div class="rospin-pillars">
                <span class="rospin-pill rospin-pill-accent">{badge}</span>
                <span class="rospin-pill">Technology</span>
                <span class="rospin-pill">Education</span>
                <span class="rospin-pill">Community</span>
            </div>
        </div>
        """
    )


# ---------------------------------------------------------------------------
# Public unique onboarding link (?onboarding=<token>)
# ---------------------------------------------------------------------------


def _render_onboarding_page(token: str) -> None:
    _render_hero_banner(_tr("onboarding_page_title"), badge="Fișa Voluntarului")
    _render_language_picker("lang_onboard")

    with st.container(border=True):
        with st.form("onboarding_public_form"):
            full_name = st.text_input(_tr("full_name"), placeholder="Ana Popescu", max_chars=120)
            c1, c2 = st.columns(2)
            cnp = c1.text_input(_tr("cnp"), placeholder="2990101123457", max_chars=13)
            dob = c2.date_input(
                _tr("dob"),
                value=date(2005, 1, 1),
                min_value=date(1900, 1, 1),
                max_value=date.today(),
                format="YYYY-MM-DD",
            )
            c1, c2 = st.columns(2)
            id_series = c1.text_input(_tr("id_series"), placeholder="CJ", max_chars=2)
            id_number = c2.text_input(_tr("id_number"), placeholder="123456", max_chars=9)
            address = st.text_input(
                _tr("address"),
                placeholder="Str. Florilor 12, Cluj-Napoca, Cluj",
                max_chars=250,
            )
            c1, c2 = st.columns(2)
            email = c1.text_input(_tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
            phone = c2.text_input(_tr("phone"), placeholder="+40712345678", max_chars=24)
            branch = st.selectbox(_tr("branch"), options=list(BRANCHES))

            st.caption(_tr("parent_section"))
            p1, p2 = st.columns(2)
            parent_name = p1.text_input(_tr("parent_name"), max_chars=120)
            parent_contact = p2.text_input(_tr("parent_contact"), max_chars=120)
            parent_consent = st.checkbox(_tr("parent_consent_cb"), value=False)

            submitted = st.form_submit_button(
                _tr("onboarding_submit_btn"), type="primary", width="stretch"
            )

        if submitted:
            payload = {
                "full_name": full_name,
                "cnp": cnp,
                "id_document_series": id_series,
                "id_document_number": id_number,
                "address": address,
                "date_of_birth": dob.isoformat(),
                "branch": branch,
                "email": email,
                "phone": phone,
                "parent_name": parent_name or None,
                "parent_contact": parent_contact or None,
                "parent_consent_given": parent_consent,
            }
            try:
                resp = _api_request("POST", f"/documents/onboarding/{token}", payload=payload)
            except httpx.HTTPError:
                st.error(_backend_error())
            else:
                if resp.status_code == 201:
                    st.success(_tr("onboarding_done"))
                else:
                    st.error(_format_api_error(resp))


# ---------------------------------------------------------------------------
# Auth screens (Demo Switcher, Login, Signup)
# ---------------------------------------------------------------------------


def _render_demo_login() -> None:
    try:
        status_code, body = _cached_get_json("/auth/demo-users", None)
    except httpx.HTTPError:
        st.error(_backend_error())
        return

    if status_code == 404:
        st.info(_tr("demo_disabled"))
        return
    if status_code != 200:
        st.error(str(body))
        return

    users = body
    if not users:
        st.warning(_tr("demo_empty"))
        return

    options = {
        f"{u['name']} (@{u['username']}) — {', '.join(r['role'] for r in u.get('roles', [])) or '—'}"
        + (" [minor]" if u["is_minor"] else ""): u["username"]
        for u in users
    }
    selected_label = st.selectbox(_tr("demo_select"), list(options.keys()))
    if st.button(_tr("demo_button"), type="primary", width="stretch"):
        try:
            login_resp = _api_request(
                "POST",
                "/auth/demo-login",
                payload={"username": options[selected_label]},
            )
        except httpx.HTTPError:
            st.error(_backend_error())
            return
        if login_resp.status_code == 200:
            _store_session(login_resp.json())
            st.rerun()
        else:
            st.error(_format_api_error(login_resp))


def _render_login_form() -> None:
    with st.form("login_form"):
        identifier = st.text_input(_tr("username_or_email"), placeholder="voluntar")
        password = st.text_input(_tr("password"), type="password")
        submitted = st.form_submit_button(_tr("login_button"), type="primary", width="stretch")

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
    st.caption(_tr("signup_caption"))

    with st.form("signup_form"):
        full_name = st.text_input(_tr("full_name"), placeholder="Ana Popescu", max_chars=120)

        col1, col2 = st.columns(2)
        cnp = col1.text_input(_tr("cnp"), placeholder="2990101123457", max_chars=13)
        date_of_birth = col2.date_input(
            _tr("dob"),
            value=date(2005, 1, 1),
            min_value=date(1900, 1, 1),
            max_value=date.today(),
            format="YYYY-MM-DD",
        )

        col1, col2 = st.columns(2)
        id_series = col1.text_input(_tr("id_series"), placeholder="CJ", max_chars=2)
        id_number = col2.text_input(_tr("id_number"), placeholder="123456", max_chars=9)

        address = st.text_input(
            _tr("address"),
            placeholder="Str. Florilor 12, ap. 3, Cluj-Napoca, Cluj",
            max_chars=250,
        )
        branch = st.selectbox(_tr("branch"), options=list(BRANCHES))

        col1, col2 = st.columns(2)
        email = col1.text_input(_tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
        phone = col2.text_input(_tr("phone"), placeholder="+40712345678", max_chars=24)

        col1, col2 = st.columns(2)
        username = col1.text_input(_tr("username"), placeholder="anapopescu", max_chars=32)
        password = col2.text_input(_tr("password"), type="password", max_chars=128)
        confirm_password = st.text_input(_tr("confirm_password"), type="password", max_chars=128)

        st.caption(_tr("parent_section"))
        p1, p2 = st.columns(2)
        parent_name = p1.text_input(_tr("parent_name"), max_chars=120)
        parent_contact = p2.text_input(_tr("parent_contact"), max_chars=120)
        parent_consent = st.checkbox(_tr("parent_consent_cb"), value=False)

        submitted = st.form_submit_button(_tr("signup_button"), type="primary", width="stretch")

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
        "branch": branch,
        "email": email,
        "phone": phone,
        "username": username,
        "password": password,
        "parent_name": parent_name or None,
        "parent_contact": parent_contact or None,
        "parent_consent_given": parent_consent,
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
    _render_hero_banner(_tr("hero_auth_subtitle"), badge=_tr("hero_auth_badge"))
    top_l, top_r = st.columns([4, 1], vertical_alignment="center")
    top_l.caption(_tr("auth_caption"))
    with top_r:
        _render_language_picker("lang_auth")

    auth_options = [_tr("auth_demo"), _tr("auth_login"), _tr("auth_signup")]
    if st.session_state.get("auth_mode") not in auth_options:
        st.session_state.auth_mode = auth_options[0]

    mode = (
        st.segmented_control(
            "Auth",
            options=auth_options,
            key="auth_mode",
            label_visibility="collapsed",
        )
        or auth_options[0]
    )

    with st.container(border=True):
        if mode == _tr("auth_login"):
            _render_login_form()
        elif mode == _tr("auth_signup"):
            _render_signup_form()
        else:
            _render_demo_login()


# ---------------------------------------------------------------------------
# Authenticated views: My Documents, Staff Management, Admin Layouts
# ---------------------------------------------------------------------------


def _render_document_list(
    docs: list[dict[str, Any]],
    key_prefix: str,
    *,
    search_query: str | None = None,
    allow_status_edit: bool = False,
) -> None:
    if not docs:
        st.info(_tr("no_docs"))
        return

    token = st.session_state.token
    for doc in docs:
        with st.container(border=True):
            info_col, action_col = st.columns([3.0, 1.5], vertical_alignment="center")
            label = _doc_label(doc["docType"])
            info_col.markdown(
                f"**{label}** · Nr. registru: `{doc['registryNumber']}`  \n"
                f"Voluntar: **{doc['userName']}** · Șablon: `v{doc['templateVersion']}` · "
                f"Status: `{doc['status']}` · Emis: `{doc['createdAt'][:10]}`"
            )
            snippet = doc.get("snippet")
            if snippet:
                info_col.markdown(
                    f"<div style='font-size:0.88rem;color:#CBD5E1;margin-top:0.35rem;line-height:1.45;'>{snippet}</div>",
                    unsafe_allow_html=True,
                )
            info_col.caption(f"SHA-256: `{doc['sha256Hash'][:16]}...`")

            safe_reg = doc["registryNumber"].replace("/", "_")
            dl_url = doc["downloadUrl"]
            if search_query:
                hl_url = f"/documents/{doc['id']}/highlight"
                action_col.download_button(
                    _tr("download_hl_pdf"),
                    icon=":material/ink_highlighter:",
                    data=lambda u=hl_url, t=token, q=search_query: _download_bytes_lazy(
                        u, t, params={"q": q}
                    ),
                    file_name=f"{safe_reg}_{doc['docType'].lower()}_highlighted.pdf",
                    mime="application/pdf",
                    key=f"{key_prefix}_hl_{doc['id']}",
                    on_click="ignore",
                    width="stretch",
                )
            action_col.download_button(
                _tr("download_pdf"),
                icon=":material/download:",
                data=lambda u=dl_url, t=token: _download_bytes_lazy(u, t),
                file_name=f"{safe_reg}_{doc['docType'].lower()}.pdf",
                mime="application/pdf",
                key=f"{key_prefix}_dl_{doc['id']}",
                on_click="ignore",
                width="stretch",
            )

            if allow_status_edit:
                s_col1, s_col2 = st.columns([2.2, 1.0], vertical_alignment="bottom")
                cur_idx = (
                    CONTRACT_STATUSES.index(doc["status"])
                    if doc["status"] in CONTRACT_STATUSES
                    else 1
                )
                new_status = s_col1.selectbox(
                    _tr("status_label"),
                    options=list(CONTRACT_STATUSES),
                    index=cur_idx,
                    key=f"{key_prefix}_st_sel_{doc['id']}",
                )
                if s_col2.button(
                    _tr("status_save"),
                    key=f"{key_prefix}_st_btn_{doc['id']}",
                    width="stretch",
                ):
                    st_resp = _api_request(
                        "PATCH",
                        f"/documents/{doc['id']}/status",
                        token=token,
                        payload={"status": new_status},
                    )
                    if st_resp.status_code == 200:
                        _invalidate_data_cache()
                        st.success(_tr("status_ok", status=new_status))
                        st.rerun(scope="fragment")
                    else:
                        st.error(_format_api_error(st_resp))

            if search_query:
                show_preview = st.toggle(
                    _tr("preview_highlights"),
                    key=f"{key_prefix}_prev_{doc['id']}",
                    value=False,
                )
                if show_preview:
                    try:
                        prev_resp = _api_request(
                            "GET",
                            f"/documents/{doc['id']}/highlight-preview",
                            token=token,
                            params={"q": search_query},
                            accept="image/png",
                        )
                    except httpx.HTTPError:
                        st.error(_backend_error())
                    else:
                        if prev_resp.status_code == 200:
                            pg = prev_resp.headers.get("X-Highlighted-Page", "1")
                            cnt = prev_resp.headers.get("X-Highlight-Count", "0")
                            st.caption(f"Pagina {pg} · {cnt} highlights (`{search_query}`)")
                            st.image(prev_resp.content, width="stretch")
                        else:
                            st.error(_format_api_error(prev_resp))


@st.fragment
def _render_my_documents(user: dict[str, Any]) -> None:
    st.subheader(_tr("my_docs_title"))
    st.caption(_tr("my_docs_caption"))

    try:
        hrs_status, hrs_body = _cached_get_json(
            f"/documents/users/{user['id']}/hours",
            st.session_state.token,
        )
        if hrs_status == 200:
            st.metric(_tr("my_hours_metric"), f"{hrs_body['totalHours']} h")
    except httpx.HTTPError:
        pass

    st.divider()
    is_staff = bool(_user_roles(user) & STAFF_ROLES)
    filter_params = (
        (("created_by", str(user["id"])),)
        if is_staff
        else (("user_id", str(user["id"])),)
    )
    try:
        status_code, body = _cached_get_json(
            "/documents",
            st.session_state.token,
            params_items=filter_params,
        )
    except httpx.HTTPError:
        st.error(_backend_error())
        return

    if status_code == 401:
        _logout()
    if status_code == 200:
        sorted_docs = sorted(
            body,
            key=lambda d: (d.get("createdAt", ""), d.get("id", 0)),
            reverse=True,
        )
        _render_document_list(sorted_docs, key_prefix="my")
    else:
        st.error(str(body))


@st.fragment
def _render_staff_panel() -> None:
    st.subheader(_tr("staff_title"))
    token = st.session_state.token

    # Add new volunteer ("Fișa voluntarului") or generate unique onboarding link
    with st.expander(_tr("add_volunteer_expander"), expanded=False):
        with st.form("staff_add_volunteer_form"):
            v_name = st.text_input(_tr("full_name"), placeholder="Ana Popescu", max_chars=120)
            c1, c2 = st.columns(2)
            v_cnp = c1.text_input(_tr("cnp"), placeholder="2990101123457", max_chars=13)
            v_dob = c2.date_input(
                _tr("dob"),
                value=date(2002, 5, 10),
                min_value=date(1900, 1, 1),
                max_value=date.today(),
                format="YYYY-MM-DD",
            )
            c1, c2 = st.columns(2)
            v_series = c1.text_input(_tr("id_series"), placeholder="CJ", max_chars=2)
            v_number = c2.text_input(_tr("id_number"), placeholder="123456", max_chars=9)
            v_address = st.text_input(
                _tr("address"),
                placeholder="Str. Universității 10, Cluj-Napoca, Cluj",
                max_chars=250,
            )
            c1, c2, c3 = st.columns(3)
            v_email = c1.text_input(_tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
            v_phone = c2.text_input(_tr("phone"), placeholder="+40723000111", max_chars=24)
            v_branch = c3.selectbox(_tr("branch"), options=list(BRANCHES), index=1)

            st.caption(_tr("parent_section"))
            p1, p2 = st.columns(2)
            vp_name = p1.text_input(_tr("parent_name"), max_chars=120, key="st_vp_name")
            vp_contact = p2.text_input(_tr("parent_contact"), max_chars=120, key="st_vp_contact")
            vp_consent = st.checkbox(_tr("parent_consent_cb"), value=False, key="st_vp_consent")

            add_v_btn = st.form_submit_button(
                _tr("add_volunteer_btn"), type="primary", width="stretch"
            )

        if add_v_btn:
            resp = _api_request(
                "POST",
                "/documents/volunteers",
                token=token,
                payload={
                    "full_name": v_name,
                    "cnp": v_cnp,
                    "id_document_series": v_series,
                    "id_document_number": v_number,
                    "address": v_address,
                    "date_of_birth": v_dob.isoformat(),
                    "branch": v_branch,
                    "email": v_email,
                    "phone": v_phone,
                    "parent_name": vp_name or None,
                    "parent_contact": vp_contact or None,
                    "parent_consent_given": vp_consent,
                },
            )
            if resp.status_code == 201:
                _invalidate_data_cache()
                st.success(_tr("add_volunteer_ok", name=resp.json()["name"]))
            else:
                st.error(_format_api_error(resp))

        st.divider()
        lc1, lc2 = st.columns([2, 1.5], vertical_alignment="bottom")
        link_branch = lc1.selectbox(_tr("branch"), options=list(BRANCHES), index=1, key="link_br")
        if lc2.button(_tr("onboarding_link_btn"), width="stretch"):
            l_resp = _api_request(
                "POST",
                "/documents/onboarding-links",
                token=token,
                payload={"branch": link_branch},
            )
            if l_resp.status_code == 201:
                tok = l_resp.json()["token"]
                st.info(_tr("onboarding_link_created", url=f"http://localhost:8501/?onboarding={tok}"))
            else:
                st.error(_format_api_error(l_resp))

    try:
        vol_status, volunteers = _cached_get_json("/documents/volunteers", token)
    except httpx.HTTPError:
        st.error(_backend_error())
        return
    if vol_status == 401:
        _logout()
    if vol_status != 200:
        st.error(str(volunteers))
        return

    if not volunteers:
        st.info("Nu există utilizatori înregistrați.")
        return

    vol_map = {
        f"{v['name']} (@{v['username']}) · {v['branch'] or '—'}"
        + (" [MINOR]" if v["is_minor"] else ""): v
        for v in volunteers
    }
    selected_label = st.selectbox(_tr("select_volunteer"), list(vol_map.keys()))
    target = vol_map[selected_label]
    target_id = target["id"]

    col_gen, col_hours = st.columns(2)

    with col_gen:
        st.markdown(f"#### {_tr('gen_section')}")
        doc_type = st.selectbox(
            _tr("doc_type"),
            options=list(DOC_TYPES),
            format_func=_doc_label,
            key="staff_doc_type",
        )
        include_annexes = False
        if doc_type == "CONTRACT":
            include_annexes = st.checkbox(
                _tr("inc_annex_contract"),
                value=True,
                key="staff_include_annexes_contract",
            )
        elif doc_type == "CERTIFICAT":
            include_annexes = st.checkbox(
                _tr("inc_annex_cert"),
                value=True,
                key="staff_include_annexes_cert",
            )

        show_staff_activity = doc_type in {
            "CONTRACT",
            "FISA_VOLUNTARIAT",
            "RAPORT_ACTIVITATE",
        } or (doc_type == "CERTIFICAT" and include_annexes)

        with st.form("staff_generate_form"):
            coordinator = st.text_input(
                _tr("coordinator"),
                value=st.session_state.user["name"],
            )
            activities = ""
            competencies = ""
            if show_staff_activity:
                activities = st.text_input(
                    _tr("activities_opt"),
                    placeholder="Activități educaționale și organizare evenimente",
                )
                competencies = st.text_input(
                    _tr("competencies_opt"),
                    placeholder="Comunicare, lucru în echipă, STEM",
                )
            gen_btn = st.form_submit_button(
                _tr("generate_pdf_btn"), type="primary", width="stretch"
            )

        if gen_btn:
            resp = _api_request(
                "POST",
                "/documents/generate",
                token=token,
                payload={
                    "docType": doc_type,
                    "userId": target_id,
                    "includeAnnexes": include_annexes,
                    "coordinatorName": coordinator or None,
                    "activitiesSummary": activities or None,
                    "competencies": competencies or None,
                },
            )
            if resp.status_code == 201:
                nums = ", ".join(d["registryNumber"] for d in resp.json())
                _invalidate_data_cache()
                st.success(_tr("generated_ok", nums=nums))
            else:
                st.error(_format_api_error(resp))

        if target["is_minor"]:
            st.markdown(f"#### {_tr('parent_section')}")
            with st.form("parent_consent_form"):
                p_name = st.text_input(_tr("parent_name"), placeholder="Maria Popescu")
                p_cnp = st.text_input(_tr("parent_cnp"), max_chars=13)
                p_contact = st.text_input(_tr("parent_contact"), placeholder="+40722000000")
                p_given = st.checkbox(_tr("parent_consent_cb"), value=True)
                p_submit = st.form_submit_button(_tr("save_consent_btn"), width="stretch")

            if p_submit:
                c_resp = _api_request(
                    "PUT",
                    f"/documents/users/{target_id}/parental-consent",
                    token=token,
                    payload={
                        "parentName": p_name,
                        "parentCnp": p_cnp,
                        "parentContact": p_contact,
                        "consentGiven": p_given,
                    },
                )
                if c_resp.status_code == 200:
                    _invalidate_data_cache()
                    st.success(_tr("consent_ok"))
                else:
                    st.error(_format_api_error(c_resp))

    with col_hours:
        st.markdown(f"#### {_tr('hours_section')}")
        with st.form("log_hours_form"):
            act_date = st.date_input(_tr("activity_date"), value=date.today())
            hours_val = st.number_input(_tr("hours_count"), min_value=0.5, max_value=200.0, value=2.0, step=0.5)
            desc = st.text_input(_tr("activity_desc"), placeholder="Atelier rachetomodelism Cluj")
            resp_txt = st.text_input(_tr("responsibilities"), placeholder="Coordonare participanți")
            comp_txt = st.text_input(_tr("competencies_acq"), placeholder="Public speaking, organizare")
            h_submit = st.form_submit_button(_tr("add_hours_btn"), width="stretch")

        if h_submit:
            h_resp = _api_request(
                "POST",
                f"/documents/users/{target_id}/hours",
                token=token,
                payload={
                    "activityDate": act_date.isoformat(),
                    "hours": float(hours_val),
                    "activityDescription": desc,
                    "responsibilities": resp_txt,
                    "competenciesAcquired": comp_txt,
                },
            )
            if h_resp.status_code == 201:
                _invalidate_data_cache()
                st.success(_tr("hours_ok", hours=hours_val, name=target["name"]))
            else:
                st.error(_format_api_error(h_resp))

    st.divider()
    header_col, export_col = st.columns([3, 1.3], vertical_alignment="center")
    header_col.markdown(f"#### {_tr('search_and_registry')}")
    export_col.download_button(
        _tr("export_csv"),
        icon=":material/table_view:",
        data=lambda t=token: _download_bytes_lazy(
            "/documents/registry/export.csv", t, accept="text/csv"
        ),
        file_name="rospin_registry.csv",
        mime="text/csv",
        on_click="ignore",
        width="stretch",
    )

    search_query = st.text_input(
        _tr("search_label"),
        placeholder=_tr("search_placeholder"),
        help=_tr("search_help"),
        key="staff_pdf_search",
    ).strip()

    if search_query:
        search_status, search_body = _cached_get_json(
            "/documents/search",
            token,
            params_items=(("q", search_query),),
        )
        if search_status == 200:
            st.caption(_tr("search_count", count=len(search_body), q=search_query))
            _render_document_list(
                search_body,
                key_prefix="search",
                search_query=search_query,
                allow_status_edit=True,
            )
        elif search_status == 404:
            st.error(
                "Endpoint `/documents/search` not found. Restart FastAPI "
                "(`uv run uvicorn hackathon.api.main:app --reload --port 8000`)."
            )
        else:
            detail = (
                search_body.get("detail")
                if isinstance(search_body, dict)
                else search_body
            )
            st.error(str(detail))
    else:
        docs_status, docs_body = _cached_get_json("/documents", token)
        if docs_status == 200:
            _render_document_list(docs_body, key_prefix="staff", allow_status_edit=True)


@st.fragment
def _render_admin_layouts() -> None:
    st.subheader(_tr("admin_title"))
    st.caption(_tr("admin_caption"))
    token = st.session_state.token

    with st.container(border=True):
        st.markdown(f"#### {_tr('upload_header')}")
        with st.form("upload_template_form"):
            doc_type = st.selectbox(
                _tr("upload_doc_type"),
                options=list(DOC_TYPES),
                format_func=_doc_label,
            )
            title = st.text_input(_tr("upload_title_opt"))
            description = st.text_input(_tr("upload_desc_opt"))
            uploaded_pdf = st.file_uploader(_tr("upload_file"), type=["pdf"])
            upload_btn = st.form_submit_button(
                _tr("upload_btn"), type="primary", width="stretch"
            )

        if upload_btn:
            if uploaded_pdf is None:
                st.error("Select a PDF file first.")
            else:
                files = {
                    "file": (uploaded_pdf.name, uploaded_pdf.getvalue(), "application/pdf")
                }
                form_data = {}
                if title.strip():
                    form_data["title"] = title.strip()
                if description.strip():
                    form_data["description"] = description.strip()

                resp = _api_request(
                    "POST",
                    f"/documents/templates/{doc_type}/upload",
                    token=token,
                    files=files,
                    data=form_data,
                )
                if resp.status_code == 201:
                    tpl = resp.json()
                    _invalidate_data_cache()
                    st.success(_tr("upload_ok", version=tpl["version"]))
                else:
                    st.error(_format_api_error(resp))

    st.divider()
    show_history = st.checkbox(_tr("show_history"), value=False)
    tpl_status, tpls = _cached_get_json(
        "/documents/templates",
        token,
        params_items=(("include_history", str(show_history).lower()),),
    )
    if tpl_status == 200:
        for tpl in tpls:
            with st.container(border=True):
                info_col, action_col = st.columns([3.2, 1.3], vertical_alignment="center")
                badge = "PDF Personalizat (Admin)" if tpl["isCustomUpload"] else "PDF Inițial ROSPIN"
                status_txt = "Activ" if tpl["isActive"] else "Arhivat"
                info_col.markdown(
                    f"**{tpl['title']}** (`{tpl['docType']}`) · **v{tpl['version']}** · `{status_txt}` · `{badge}`  \n"
                    f"{tpl['description']}"
                )
                dl_url = tpl["downloadUrl"]
                action_col.download_button(
                    _tr("preview_tpl"),
                    icon=":material/visibility:",
                    data=lambda u=dl_url, t=token: _download_bytes_lazy(u, t),
                    file_name=f"template_{tpl['docType'].lower()}_v{tpl['version']}.pdf",
                    mime="application/pdf",
                    key=f"tpl_dl_{tpl['id']}",
                    on_click="ignore",
                    width="stretch",
                )
    else:
        st.error(str(tpls))

    st.divider()
    st.markdown(f"#### {_tr('policies_header')}")
    pol_status, policies = _cached_get_json("/documents/settings", token)
    if pol_status == 200:
        for pol in policies:
            with st.container(border=True):
                pc1, pc2, pc3 = st.columns([2.2, 1.2, 1.1], vertical_alignment="bottom")
                pc1.markdown(f"**`{pol['key']}`**")
                new_val = pc2.text_input(
                    pol["key"],
                    value=pol["value"],
                    key=f"pol_val_{pol['key']}",
                    label_visibility="collapsed",
                )
                if pc3.button(_tr("policy_save_btn"), key=f"pol_btn_{pol['key']}", width="stretch"):
                    p_resp = _api_request(
                        "PATCH",
                        f"/documents/settings/{pol['key']}",
                        token=token,
                        payload={"value": new_val},
                    )
                    if p_resp.status_code == 200:
                        _invalidate_data_cache()
                        st.success(_tr("policy_ok", key=pol["key"], value=new_val))
                    else:
                        st.error(_format_api_error(p_resp))


def _render_sidebar(user: dict[str, Any]) -> None:
    with st.sidebar:
        st.html(
            f"""
            <div class="rospin-sidebar-brand">
                {ROSPIN_BRAND_SVG}
                <div>
                    <div style="font-family:'Space Grotesk',sans-serif;font-weight:700;letter-spacing:0.12em;font-size:1.05rem;color:#FFFFFF;">ROSPIN</div>
                    <div style="font-size:0.7rem;letter-spacing:0.06em;text-transform:uppercase;color:#94A3B8;">Space Initiative</div>
                </div>
            </div>
            """
        )
        _render_language_picker("lang_sidebar")
        st.write(f"**{user['name']}**")
        st.caption(f"@{user['username']}")
        roles = ", ".join(r["role"] for r in user.get("roles", [])) or "—"
        st.caption(f"{_tr('roles')}: {roles}")
        if st.button(_tr("logout"), type="secondary", width="stretch"):
            _logout()

        st.divider()
        with st.expander(_tr("profile_details")):
            st.write(f"**{_tr('email')}:** {user['email']}")
            st.write(f"**{_tr('phone')}:** {user['phone']}")
            st.write(f"**CNP:** {user['cnp']}")
            st.write(f"**CI:** {user['id_document_series']} {user['id_document_number']}")
            st.write(f"**{_tr('address')}:** {user['address']}")
            st.write(f"**{_tr('dob')}:** {user['birthDate'] or '—'}")
            st.write(f"**{_tr('branch')}:** {user['branch'] or '—'}")


def _render_landing() -> None:
    user = st.session_state.user
    roles = _user_roles(user)
    is_staff = bool(roles & STAFF_ROLES)
    is_admin = "ADMIN" in roles

    _render_sidebar(user)

    first_name = user["name"].split()[0]
    branch_label = user.get("branch") or "ROSPIN"
    _render_hero_banner(
        _tr("hero_welcome", name=first_name),
        badge=str(branch_label).replace("_", " "),
    )

    my_docs_lbl = _tr("nav_my_docs")
    staff_lbl = _tr("nav_staff")
    admin_lbl = _tr("nav_admin")

    pages = [my_docs_lbl]
    if is_staff:
        pages.append(staff_lbl)
    if is_admin:
        pages.append(admin_lbl)

    if len(pages) == 1:
        _render_my_documents(user)
        return

    if st.session_state.get("nav_page") not in pages:
        st.session_state.nav_page = pages[0]

    active = (
        st.segmented_control(
            "Navigare",
            options=pages,
            key="nav_page",
            label_visibility="collapsed",
        )
        or pages[0]
    )

    if active == my_docs_lbl:
        _render_my_documents(user)
    elif active == staff_lbl and is_staff:
        _render_staff_panel()
    elif active == admin_lbl and is_admin:
        _render_admin_layouts()


st.markdown(RESPONSIVE_CSS, unsafe_allow_html=True)
_init_state()

onboarding_token = st.query_params.get("onboarding")
if onboarding_token:
    _render_onboarding_page(str(onboarding_token))
elif st.session_state.token and st.session_state.user:
    _render_landing()
else:
    _render_auth()
