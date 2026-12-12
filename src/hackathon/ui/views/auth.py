"""Authentication views: Demo Login, Password Login, GDPR Signup, and Public Onboarding Link."""

from __future__ import annotations

from datetime import date

import httpx
import streamlit as st

from ..api_client import (
    BRANCHES,
    age_on,
    api_request,
    backend_error,
    cached_get_json,
    format_api_error,
    store_session,
    tr,
)
from ..components.sidebar import render_language_picker
from ..theme import render_hero_banner


def render_onboarding_page(token: str) -> None:
    render_hero_banner(tr("onboarding_page_title"), badge="Fișa Voluntarului")
    render_language_picker("lang_onboard")

    with st.container(border=True):
        dob = st.date_input(
            tr("dob"),
            value=date(2005, 1, 1),
            min_value=date(1900, 1, 1),
            max_value=date.today(),
            format="YYYY-MM-DD",
            key="onboard_dob",
        )
        needs_parent = age_on(dob) < 17

        with st.form("onboarding_public_form"):
            c1, c2 = st.columns(2)
            full_name = c1.text_input(tr("full_name"), placeholder="Ana Popescu", max_chars=120)
            cnp = c2.text_input(tr("cnp"), placeholder="2990101123457", max_chars=13)

            c1, c2 = st.columns(2)
            id_series = c1.text_input(tr("id_series"), placeholder="CJ", max_chars=2)
            id_number = c2.text_input(tr("id_number"), placeholder="123456", max_chars=9)
            address = st.text_input(
                tr("address"),
                placeholder="Str. Florilor 12, Cluj-Napoca, Cluj",
                max_chars=250,
            )
            c1, c2 = st.columns(2)
            email = c1.text_input(tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
            phone = c2.text_input(tr("phone"), placeholder="+40712345678", max_chars=24)
            branch = st.selectbox(tr("branch"), options=list(BRANCHES))

            parent_name = ""
            parent_contact = ""
            parent_consent = False
            if needs_parent:
                st.caption(tr("parent_section"))
                p1, p2 = st.columns(2)
                parent_name = p1.text_input(tr("parent_name"), max_chars=120)
                parent_contact = p2.text_input(tr("parent_contact"), placeholder="parinte@example.com", max_chars=120)
                parent_consent = st.checkbox(tr("parent_consent_cb"), value=False)

            submitted = st.form_submit_button(
                tr("onboarding_submit_btn"), type="primary", width="stretch"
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
                resp = api_request("POST", f"/documents/onboarding/{token}", payload=payload)
            except httpx.HTTPError:
                st.error(backend_error())
            else:
                if resp.status_code == 201:
                    st.success(tr("onboarding_done"))
                else:
                    st.error(format_api_error(resp))


def _render_demo_login() -> None:
    try:
        status_code, body = cached_get_json("/auth/demo-users", None)
    except httpx.HTTPError:
        st.error(backend_error())
        return

    if status_code == 404:
        st.info(tr("demo_disabled"))
        return
    if status_code != 200:
        st.error(str(body))
        return

    users = body
    if not users:
        st.warning(tr("demo_empty"))
        return

    options = {
        f"{u['name']} (@{u['username']}) — {', '.join(r['role'] for r in u.get('roles', [])) or '—'}"
        + (" [minor]" if u["is_minor"] else ""): u["username"]
        for u in users
    }
    selected_label = st.selectbox(tr("demo_select"), list(options.keys()))
    if st.button(tr("demo_button"), type="primary", width="stretch"):
        try:
            login_resp = api_request(
                "POST",
                "/auth/demo-login",
                payload={"username": options[selected_label]},
            )
        except httpx.HTTPError:
            st.error(backend_error())
            return
        if login_resp.status_code == 200:
            store_session(login_resp.json())
            st.rerun()
        else:
            st.error(format_api_error(login_resp))


def _render_login_form() -> None:
    with st.form("login_form"):
        identifier = st.text_input(tr("username_or_email"), placeholder="voluntar")
        password = st.text_input(tr("password"), type="password")
        submitted = st.form_submit_button(tr("login_button"), type="primary", width="stretch")

    if not submitted:
        return
    if not identifier.strip() or not password:
        st.error("Enter your username or email and your password.")
        return

    try:
        response = api_request(
            "POST",
            "/auth/login",
            payload={"username": identifier.strip(), "password": password},
        )
    except httpx.HTTPError:
        st.error(backend_error())
        return

    if response.status_code == 200:
        store_session(response.json())
        st.rerun()
    else:
        st.error(format_api_error(response))


def _render_signup_form() -> None:
    st.caption(tr("signup_caption"))

    date_of_birth = st.date_input(
        tr("dob"),
        value=date(2005, 1, 1),
        min_value=date(1900, 1, 1),
        max_value=date.today(),
        format="YYYY-MM-DD",
        key="signup_dob",
    )
    needs_parent_fields = age_on(date_of_birth) < 17

    with st.form("signup_form"):
        col1, col2 = st.columns(2)
        full_name = col1.text_input(tr("full_name"), placeholder="Ana Popescu", max_chars=120)
        cnp = col2.text_input(tr("cnp"), placeholder="2990101123457", max_chars=13)

        col1, col2 = st.columns(2)
        id_series = col1.text_input(tr("id_series"), placeholder="CJ", max_chars=2)
        id_number = col2.text_input(tr("id_number"), placeholder="123456", max_chars=9)

        address = st.text_input(
            tr("address"),
            placeholder="Str. Florilor 12, ap. 3, Cluj-Napoca, Cluj",
            max_chars=250,
        )
        branch = st.selectbox(tr("branch"), options=list(BRANCHES))

        col1, col2 = st.columns(2)
        email = col1.text_input(tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
        phone = col2.text_input(tr("phone"), placeholder="+40712345678", max_chars=24)

        col1, col2 = st.columns(2)
        username = col1.text_input(tr("username"), placeholder="anapopescu", max_chars=32)
        password = col2.text_input(tr("password"), type="password", max_chars=128)
        confirm_password = st.text_input(tr("confirm_password"), type="password", max_chars=128)

        parent_name = ""
        parent_contact = ""
        parent_consent = False
        if needs_parent_fields:
            st.caption(tr("parent_section"))
            p1, p2 = st.columns(2)
            parent_name = p1.text_input(tr("parent_name"), max_chars=120)
            parent_contact = p2.text_input(tr("parent_contact"), placeholder="parinte@example.com", max_chars=120)
            parent_consent = st.checkbox(tr("parent_consent_cb"), value=False)

        submitted = st.form_submit_button(tr("signup_button"), type="primary", width="stretch")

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
        response = api_request("POST", "/auth/signup", payload=payload)
    except httpx.HTTPError:
        st.error(backend_error())
        return

    if response.status_code != 201:
        st.error(format_api_error(response))
        return

    try:
        login_response = api_request(
            "POST",
            "/auth/login",
            payload={"username": username, "password": password},
        )
    except httpx.HTTPError:
        login_response = None

    if login_response is not None and login_response.status_code == 200:
        store_session(login_response.json())
        st.rerun()

    st.success("Account created. Log in with your new credentials.")


def render_auth() -> None:
    render_hero_banner(tr("hero_auth_subtitle"), badge=tr("hero_auth_badge"))
    top_l, top_r = st.columns([4, 1], vertical_alignment="center")
    top_l.caption(tr("auth_caption"))
    with top_r:
        render_language_picker("lang_auth")

    auth_options = [tr("auth_demo"), tr("auth_login"), tr("auth_signup")]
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
        if mode == tr("auth_login"):
            _render_login_form()
        elif mode == tr("auth_signup"):
            _render_signup_form()
        else:
            _render_demo_login()
