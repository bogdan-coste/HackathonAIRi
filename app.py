"""Responsive Streamlit frontend: auth, filled document generation/download, and admin layout upload."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
REQUEST_TIMEOUT = 30.0

DOC_TYPE_LABELS = {
    "CONTRACT": "Contract de voluntariat",
    "FISA_VOLUNTARIAT": "Anexa 1 – Fișa de voluntariat",
    "FISA_PROTECTIE": "Anexa 2 – Fișa de protecție",
    "CERTIFICAT": "Certificat (Adeverință) de voluntariat",
    "RAPORT_ACTIVITATE": "Raport de activitate",
}
STAFF_ROLES = {"ADMIN", "RESPONSABIL_VOLUNTARI", "COORDONATOR_FILIALA"}

st.set_page_config(
    page_title="ROSPIN Platform – Documente Voluntariat",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="auto",
)

ROSPIN_BRAND_SVG = """
<svg width="34" height="34" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="20" cy="20" r="18" stroke="rgba(248,250,252,0.22)" stroke-width="1.2"/>
  <ellipse cx="20" cy="20" rx="16" ry="7" transform="rotate(-28 20 20)" stroke="#C8675E" stroke-width="2"/>
  <circle cx="20" cy="20" r="4.5" fill="#F8FAFC"/>
  <circle cx="31.5" cy="13.5" r="2.6" fill="#38BDF8"/>
</svg>
"""

RESPONSIVE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

/* Deep-space ROSPIN canvas with subtle orbital nebula glow */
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

/* Sidebar: deep midnight panel */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B1222 0%, #070B16 100%) !important;
    border-right: 1px solid rgba(148, 163, 184, 0.14) !important;
}

/* Container width & spacing */
.block-container {
    max-width: 1120px;
    padding-top: 2.25rem;
    padding-bottom: 3rem;
}

/* Typography */
h1, h2, h3, h4 {
    font-family: 'Space Grotesk', 'Inter', sans-serif !important;
    letter-spacing: -0.02em;
    color: #F8FAFC !important;
}

/* ROSPIN Hero Banner */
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
.rospin-hero-left {
    display: flex;
    align-items: center;
    gap: 0.9rem;
}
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
.rospin-pillars {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
}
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

/* Sidebar brand block */
.rospin-sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding-bottom: 0.75rem;
    margin-bottom: 0.75rem;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

/* Glassmorphic bordered cards */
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

/* Expander styling */
details[data-testid="stExpander"] {
    background: rgba(15, 23, 42, 0.52) !important;
    border: 1px solid rgba(148, 163, 184, 0.18) !important;
    border-radius: 12px !important;
}

/* Buttons */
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

/* Segmented navigation pills */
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

/* Metric card */
div[data-testid="stMetric"] {
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 12px;
    padding: 0.85rem 1rem;
}

/* Prevent long strings (emails, hashes, filenames) from causing horizontal scroll */
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stMarkdownContainer"] code {
    overflow-wrap: anywhere;
    word-break: break-word;
}

/* Keyboard accessibility: clear focus ring */
button:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
    outline: 2px solid #38BDF8 !important;
    outline-offset: 2px !important;
}

/* Highlighted search snippets */
mark {
    background-color: rgba(250, 204, 21, 0.92);
    color: #060914;
    padding: 0.05rem 0.25rem;
    border-radius: 4px;
    font-weight: 700;
}

/* Mobile responsiveness (down to 360px width) */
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
    h1 {
        font-size: 1.45rem !important;
        line-height: 1.25 !important;
    }
    h2, h3 {
        font-size: 1.15rem !important;
    }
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


@st.cache_resource
def _http_client() -> httpx.Client:
    """Reuse a single pooled HTTP client across reruns to avoid per-call TCP overhead."""
    return httpx.Client(base_url=API_URL, timeout=REQUEST_TIMEOUT)


def _init_state() -> None:
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("user", None)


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
    """Fetched only when the user actually clicks a Download button."""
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
        st.info("Demo login is disabled (`DEMO_MODE=false`).")
        return
    if status_code != 200:
        st.error(str(body))
        return

    users = body
    if not users:
        st.warning(
            "No demo users found yet. Run `uv run python -m hackathon.api.seed` first."
        )
        return

    options = {
        f"{u['name']} (@{u['username']}) — {', '.join(r['role'] for r in u.get('roles', [])) or '—'}"
        + (" [minor]" if u["is_minor"] else ""): u["username"]
        for u in users
    }
    selected_label = st.selectbox("Intră ca... (demo account)", list(options.keys()))
    if st.button("Log in as selected demo user", type="primary", width="stretch"):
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
        identifier = st.text_input("Username or email", placeholder="ionpopescu")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary", width="stretch")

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
            placeholder="Ana Popescu",
            max_chars=120,
        )

        col1, col2 = st.columns(2)
        cnp = col1.text_input(
            "CNP",
            placeholder="2990101123457",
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
            placeholder="CJ",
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
            placeholder="ana.popescu@example.com",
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
            placeholder="anapopescu",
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

        submitted = st.form_submit_button("Sign up", type="primary", width="stretch")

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


def _render_auth() -> None:
    _render_hero_banner(
        "Romanian Space Initiative · Contracte de Voluntariat & Adeverințe",
        badge="Portal Voluntari",
    )
    st.caption(
        "București · Cluj-Napoca · Timișoara · Pitești · Buzău — "
        "Autentifică-te, alege un cont demo sau creează un cont nou."
    )

    auth_options = ["Demo Login (Intră ca...)", "Log in", "Sign up"]
    if st.session_state.get("auth_mode") not in auth_options:
        st.session_state.auth_mode = auth_options[0]

    mode = (
        st.segmented_control(
            "Autentificare",
            options=auth_options,
            key="auth_mode",
            label_visibility="collapsed",
        )
        or auth_options[0]
    )

    with st.container(border=True):
        if mode == "Log in":
            _render_login_form()
        elif mode == "Sign up":
            _render_signup_form()
        else:
            _render_demo_login()


# ---------------------------------------------------------------------------
# Authenticated views: My Documents, Staff Management, Admin Layouts
# ---------------------------------------------------------------------------


def _render_document_list(
    docs: list[dict[str, Any]],
    key_prefix: str,
    search_query: str | None = None,
) -> None:
    if not docs:
        st.info("Nu există documente generate încă.")
        return

    token = st.session_state.token
    for doc in docs:
        with st.container(border=True):
            info_col, action_col = st.columns([3.0, 1.5], vertical_alignment="center")
            label = DOC_TYPE_LABELS.get(doc["docType"], doc["docType"])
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
                    "Download Highlighted PDF",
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
                "Download PDF",
                icon=":material/download:",
                data=lambda u=dl_url, t=token: _download_bytes_lazy(u, t),
                file_name=f"{safe_reg}_{doc['docType'].lower()}.pdf",
                mime="application/pdf",
                key=f"{key_prefix}_dl_{doc['id']}",
                on_click="ignore",
                width="stretch",
            )

            if search_query:
                show_preview = st.toggle(
                    "Previzualizează PDF cu evidențiere (highlights)",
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
                            st.caption(
                                f"Pagina {pg} · {cnt} potriviri evidențiate pentru `{search_query}`"
                            )
                            st.image(prev_resp.content, width="stretch")
                        else:
                            st.error(_format_api_error(prev_resp))


@st.fragment
def _render_my_documents(user: dict[str, Any]) -> None:
    st.subheader("Documentele mele completate automat")
    st.caption(
        "Aplicația completează automat documentele ROSPIN (Legea 78/2014) cu datele "
        "tale din profil, numărul din registru și orele de voluntariat."
    )

    with st.expander("Generează un document nou cu datele mele", expanded=True):
        doc_type = st.selectbox(
            "Tip document",
            options=list(DOC_TYPE_LABELS.keys()),
            format_func=lambda k: DOC_TYPE_LABELS[k],
            key="self_doc_type",
        )

        include_annexes = False
        if doc_type == "CONTRACT":
            include_annexes = st.checkbox(
                "Include anexele obligatorii (generează 3 PDF-uri: Contract + Fișa de voluntariat + Fișa de protecție)",
                value=True,
                key="self_include_annexes_contract",
            )
        elif doc_type == "CERTIFICAT":
            include_annexes = st.checkbox(
                "Include anexa obligatorie (generează 2 PDF-uri: Certificat + Raport de activitate)",
                value=True,
                key="self_include_annexes_cert",
            )

        show_activity_fields = doc_type in {
            "CONTRACT",
            "FISA_VOLUNTARIAT",
            "RAPORT_ACTIVITATE",
        } or (doc_type == "CERTIFICAT" and include_annexes)

        with st.form("self_generate_doc"):
            activities = ""
            competencies = ""
            if show_activity_fields:
                activities = st.text_input(
                    "Activități principale (opțional)",
                    placeholder="Organizare ateliere și evenimente educaționale spațiale ROSPIN",
                )
                competencies = st.text_input(
                    "Competențe (opțional)",
                    placeholder="Lucru în echipă, comunicare, educație STEM",
                )
            submitted = st.form_submit_button(
                "Generează PDF completat", type="primary", width="stretch"
            )

        if submitted:
            payload = {
                "docType": doc_type,
                "includeAnnexes": include_annexes,
                "activitiesSummary": activities or None,
                "competencies": competencies or None,
            }
            try:
                resp = _api_request(
                    "POST",
                    "/documents/generate",
                    token=st.session_state.token,
                    payload=payload,
                )
            except httpx.HTTPError:
                st.error(_backend_error())
            else:
                if resp.status_code == 201:
                    created = resp.json()
                    nums = ", ".join(d["registryNumber"] for d in created)
                    _invalidate_data_cache()
                    st.success(f"Document(e) generate cu succes! Nr. registru: {nums}")
                else:
                    st.error(_format_api_error(resp))

    try:
        hrs_status, hrs_body = _cached_get_json(
            f"/documents/users/{user['id']}/hours",
            st.session_state.token,
        )
        if hrs_status == 200:
            st.metric("Ore de voluntariat înregistrate", f"{hrs_body['totalHours']} ore")
    except httpx.HTTPError:
        pass

    st.divider()
    try:
        status_code, body = _cached_get_json(
            "/documents",
            st.session_state.token,
            params_items=(("user_id", str(user["id"])),),
        )
    except httpx.HTTPError:
        st.error(_backend_error())
        return

    if status_code == 401:
        _logout()
    if status_code == 200:
        _render_document_list(body, key_prefix="my")
    else:
        st.error(str(body))


@st.fragment
def _render_staff_panel() -> None:
    st.subheader("Management Voluntari, Ore & Registru")
    token = st.session_state.token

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
    selected_label = st.selectbox("Selectează voluntarul", list(vol_map.keys()))
    target = vol_map[selected_label]
    target_id = target["id"]

    col_gen, col_hours = st.columns(2)

    with col_gen:
        st.markdown("#### 1. Generează documente pentru voluntar")
        doc_type = st.selectbox(
            "Tip document",
            options=list(DOC_TYPE_LABELS.keys()),
            format_func=lambda k: DOC_TYPE_LABELS[k],
            key="staff_doc_type",
        )
        include_annexes = False
        if doc_type == "CONTRACT":
            include_annexes = st.checkbox(
                "Include anexele obligatorii (Contract + Fișa de voluntariat + Fișa de protecție)",
                value=True,
                key="staff_include_annexes_contract",
            )
        elif doc_type == "CERTIFICAT":
            include_annexes = st.checkbox(
                "Include anexa obligatorie (Certificat + Raport de activitate)",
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
                "Coordonator",
                value=st.session_state.user["name"],
            )
            activities = ""
            if show_staff_activity:
                activities = st.text_input(
                    "Activități (opțional)",
                    placeholder="Activități educaționale și organizare evenimente",
                )
            gen_btn = st.form_submit_button("Generează PDF", type="primary", width="stretch")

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
                },
            )
            if resp.status_code == 201:
                nums = ", ".join(d["registryNumber"] for d in resp.json())
                _invalidate_data_cache()
                st.success(f"Generat cu succes ({nums}).")
            else:
                st.error(_format_api_error(resp))

        if target["is_minor"]:
            st.markdown("#### Acord părinte (voluntar minor)")
            with st.form("parent_consent_form"):
                p_name = st.text_input("Nume părinte / tutore", placeholder="Maria Popescu")
                p_cnp = st.text_input("CNP părinte (opțional, date test)", max_chars=13)
                p_contact = st.text_input("Contact părinte", placeholder="+40722000000")
                p_given = st.checkbox("Acordul părintelui a fost primit", value=True)
                p_submit = st.form_submit_button(
                    "Salvează acordul părintelui", width="stretch"
                )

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
                    st.success("Acordul părintelui a fost salvat.")
                else:
                    st.error(_format_api_error(c_resp))

    with col_hours:
        st.markdown("#### 2. Înregistrează ore de voluntariat")
        with st.form("log_hours_form"):
            act_date = st.date_input("Data activității", value=date.today())
            hours_val = st.number_input("Număr ore", min_value=0.5, max_value=200.0, value=2.0, step=0.5)
            desc = st.text_input("Descriere activitate", placeholder="Atelier rachetomodelism Cluj")
            resp_txt = st.text_input("Responsabilități", placeholder="Coordonare participanți")
            comp_txt = st.text_input("Competențe dobândite", placeholder="Public speaking, organizare")
            h_submit = st.form_submit_button("Adaugă ore", width="stretch")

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
                st.success(f"Au fost adăugate {hours_val} ore pentru {target['name']}.")
            else:
                st.error(_format_api_error(h_resp))

    st.divider()
    header_col, export_col = st.columns([3, 1.3], vertical_alignment="center")
    header_col.markdown("#### Căutare în PDF-uri & Registru documente")
    export_col.download_button(
        "Export Registru CSV",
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
        "Caută după cuvinte cheie în conținutul PDF-urilor",
        placeholder='ex: educatie spatiala, 2026/001, "10 ore", volunt*',
        help=(
            "Căutare full-text fără sensibilitate la diacritice (SQLite FTS5). "
            'Suportă fraze exacte ("Ana Popescu"), prefixe (volunt*) și operatori (AND, OR).'
        ),
        key="staff_pdf_search",
    ).strip()

    if search_query:
        search_status, search_body = _cached_get_json(
            "/documents/search",
            token,
            params_items=(("q", search_query),),
        )
        if search_status == 200:
            st.caption(f"{len(search_body)} rezultat(e) găsite pentru `{search_query}`.")
            _render_document_list(
                search_body, key_prefix="search", search_query=search_query
            )
        elif search_status == 404:
            st.error(
                "Endpoint-ul `/documents/search` nu a fost găsit pe backend. "
                "Repornește serverul FastAPI (`uv run uvicorn hackathon.api.main:app --reload --port 8000`)."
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
            _render_document_list(docs_body, key_prefix="staff")


@st.fragment
def _render_admin_layouts() -> None:
    st.subheader("Administrare Layout Documente (Șabloane PDF)")
    st.caption(
        "Inițial platforma generează automat cele 5 șabloane ROSPIN (Legea 78/2014). "
        "Ca ADMIN poți încărca un PDF nou pentru a înlocui layout-ul oricărui document."
    )
    token = st.session_state.token

    with st.container(border=True):
        st.markdown("#### Încarcă un PDF nou pentru a înlocui un layout existent")
        with st.form("upload_template_form"):
            doc_type = st.selectbox(
                "Documentul pe care îl înlocuiești",
                options=list(DOC_TYPE_LABELS.keys()),
                format_func=lambda k: DOC_TYPE_LABELS[k],
            )
            title = st.text_input(
                "Titlu șablon (opțional – păstrează titlul implicit dacă e gol)",
            )
            description = st.text_input("Descriere / note versiune (opțional)")
            uploaded_pdf = st.file_uploader(
                "Selectează noul fișier PDF",
                type=["pdf"],
            )
            upload_btn = st.form_submit_button(
                "Încarcă și activează noul layout PDF",
                type="primary",
                width="stretch",
            )

        if upload_btn:
            if uploaded_pdf is None:
                st.error("Selectează un fișier PDF mai întâi.")
            else:
                files = {
                    "file": (
                        uploaded_pdf.name,
                        uploaded_pdf.getvalue(),
                        "application/pdf",
                    )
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
                    st.success(
                        f"Layout-ul pentru {DOC_TYPE_LABELS[doc_type]} a fost înlocuit! "
                        f"Versiune activă: v{tpl['version']}."
                    )
                else:
                    st.error(_format_api_error(resp))

    st.divider()
    show_history = st.checkbox("Arată toate versiunile anterioare (istoric)", value=False)
    tpl_status, tpls = _cached_get_json(
        "/documents/templates",
        token,
        params_items=(("include_history", str(show_history).lower()),),
    )
    if tpl_status != 200:
        st.error(str(tpls))
        return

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
                "Preview / Download PDF",
                icon=":material/visibility:",
                data=lambda u=dl_url, t=token: _download_bytes_lazy(u, t),
                file_name=f"template_{tpl['docType'].lower()}_v{tpl['version']}.pdf",
                mime="application/pdf",
                key=f"tpl_dl_{tpl['id']}",
                on_click="ignore",
                width="stretch",
            )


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
        st.write(f"**{user['name']}**")
        st.caption(f"@{user['username']}")
        roles = ", ".join(r["role"] for r in user.get("roles", [])) or "—"
        st.caption(f"Roles: {roles}")
        if st.button("Log out", type="secondary", width="stretch"):
            _logout()

        st.divider()
        with st.expander("Profile details"):
            st.write(f"**Email:** {user['email']}")
            st.write(f"**Phone:** {user['phone']}")
            st.write(f"**CNP:** {user['cnp']}")
            st.write(f"**CI:** {user['id_document_series']} {user['id_document_number']}")
            st.write(f"**Address:** {user['address']}")
            st.write(f"**Birth date:** {user['birthDate'] or '—'}")
            st.write(f"**Branch:** {user['branch'] or '—'}")


def _render_landing() -> None:
    user = st.session_state.user
    roles = _user_roles(user)
    is_staff = bool(roles & STAFF_ROLES)
    is_admin = "ADMIN" in roles

    _render_sidebar(user)

    first_name = user["name"].split()[0]
    branch_label = user.get("branch") or "ROSPIN"
    _render_hero_banner(
        f"Bun venit, {first_name} · Contracte de voluntariat & adeverințe",
        badge=str(branch_label).replace("_", " "),
    )

    pages = [":material/description: Documentele mele"]
    if is_staff:
        pages.append(":material/group: Voluntari & Registru")
    if is_admin:
        pages.append(":material/tune: Admin: Layout PDF")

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

    if active == ":material/description: Documentele mele":
        _render_my_documents(user)
    elif active == ":material/group: Voluntari & Registru" and is_staff:
        _render_staff_panel()
    elif active == ":material/tune: Admin: Layout PDF" and is_admin:
        _render_admin_layouts()


st.markdown(RESPONSIVE_CSS, unsafe_allow_html=True)
_init_state()

if st.session_state.token and st.session_state.user:
    _render_landing()
else:
    _render_auth()
