"""Sidebar component (brand header, RO/EN switcher, profile summary, logout)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from ..api_client import current_lang, logout, tr
from ..theme import ROSPIN_BRAND_SVG


def render_language_picker(key: str) -> None:
    choice = st.segmented_control(
        tr("language"),
        options=["RO", "EN"],
        default=current_lang().upper(),
        key=key,
        label_visibility="collapsed",
    )
    if choice and choice.lower() != current_lang():
        st.session_state.lang = choice.lower()
        st.session_state.pop("nav_page", None)
        st.session_state.pop("auth_mode", None)
        st.rerun()


def render_sidebar(user: dict[str, Any]) -> None:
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
        render_language_picker("lang_sidebar")
        st.write(f"**{user['name']}**")
        st.caption(f"@{user['username']}")
        roles = ", ".join(r["role"] for r in user.get("roles", [])) or "—"
        st.caption(f"{tr('roles')}: {roles}")
        if st.button(tr("logout"), type="secondary", width="stretch"):
            logout()

        st.divider()
        with st.expander(tr("profile_details")):
            st.write(f"**{tr('email')}:** {user['email']}")
            st.write(f"**{tr('phone')}:** {user['phone']}")
            st.write(f"**CNP:** {user['cnp']}")
            st.write(f"**CI:** {user['id_document_series']} {user['id_document_number']}")
            st.write(f"**{tr('address')}:** {user['address']}")
            st.write(f"**{tr('dob')}:** {user['birthDate'] or '—'}")
            st.write(f"**{tr('branch')}:** {user['branch'] or '—'}")
