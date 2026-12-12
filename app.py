"""Thin Streamlit entry point for the ROSPIN Platform UI."""

from __future__ import annotations

import streamlit as st

from hackathon.ui.api_client import STAFF_ROLES, init_state, tr, user_roles
from hackathon.ui.components.chat_widget import render_chat_widget
from hackathon.ui.components.sidebar import render_sidebar
from hackathon.ui.theme import inject_theme, render_hero_banner
from hackathon.ui.views.admin import render_admin_panel
from hackathon.ui.views.auth import render_auth, render_onboarding_page
from hackathon.ui.views.my_documents import render_my_documents
from hackathon.ui.views.platform_roles import (
    render_courses_games_panel,
    render_events_panel,
    render_expenses_panel,
    render_news_panel,
)
from hackathon.ui.views.staff_volunteers import render_staff_panel

st.set_page_config(
    page_title="ROSPIN Platform – Documente Voluntariat",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="auto",
)


def _render_authenticated_shell() -> None:
    user = st.session_state.user
    roles = user_roles(user)
    is_staff = bool(roles & STAFF_ROLES)
    is_admin = "ADMIN" in roles

    render_sidebar(user)

    first_name = user["name"].split()[0]
    branch_label = user.get("branch") or "ROSPIN"
    render_hero_banner(
        tr("hero_welcome", name=first_name),
        badge=str(branch_label).replace("_", " "),
    )

    my_docs_lbl = tr("nav_my_docs")
    staff_lbl = tr("nav_staff")
    expenses_lbl = tr("nav_expenses")
    events_lbl = tr("nav_events")
    courses_lbl = tr("nav_courses")
    news_lbl = tr("nav_news")
    admin_lbl = tr("nav_admin")

    pages: list[str] = []
    if roles & {"VOLUNTAR", "RESPONSABIL_VOLUNTARI", "COORDONATOR_FILIALA", "ADMIN"}:
        pages.append(my_docs_lbl)
    if is_staff:
        pages.append(staff_lbl)
    if roles & {"VOLUNTAR", "COORDONATOR_FILIALA", "FINANCIAR", "ADMIN"}:
        pages.append(expenses_lbl)
    if roles & {"COORDONATOR_FILIALA", "STAFF_EVENIMENT", "PARTICIPANT", "VOLUNTAR", "ADMIN"}:
        pages.append(events_lbl)
    if roles & {"EDITOR_CURS", "PARTICIPANT", "VOLUNTAR", "ADMIN"}:
        pages.append(courses_lbl)
    pages.append(news_lbl)
    if is_admin:
        pages.append(admin_lbl)

    if len(pages) == 1:
        active = pages[0]
    else:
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
        render_my_documents(user)
    elif active == staff_lbl and is_staff:
        render_staff_panel()
    elif active == expenses_lbl:
        render_expenses_panel(user)
    elif active == events_lbl:
        render_events_panel(user)
    elif active == courses_lbl:
        render_courses_games_panel(user)
    elif active == news_lbl:
        render_news_panel(user)
    elif active == admin_lbl and is_admin:
        render_admin_panel()

    render_chat_widget(st.session_state.token)


def main() -> None:
    inject_theme()
    init_state()

    onboarding_token = st.query_params.get("onboarding")
    if onboarding_token:
        render_onboarding_page(str(onboarding_token))
    elif st.session_state.token and st.session_state.user:
        _render_authenticated_shell()
    else:
        render_auth()


main()
