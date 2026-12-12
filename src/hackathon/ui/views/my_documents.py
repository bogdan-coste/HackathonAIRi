"""My Documents view (own documents for volunteers; generated-by-me documents for staff)."""

from __future__ import annotations

from typing import Any

import httpx
import streamlit as st

from ..api_client import (
    STAFF_ROLES,
    backend_error,
    cached_get_json,
    logout,
    tr,
    user_roles,
)
from ..components.document_list import render_document_list


@st.fragment
def render_my_documents(user: dict[str, Any]) -> None:
    st.subheader(tr("my_docs_title"))
    st.caption(tr("my_docs_caption"))

    try:
        hrs_status, hrs_body = cached_get_json(
            f"/documents/users/{user['id']}/hours",
            st.session_state.token,
        )
        if hrs_status == 200:
            st.metric(tr("my_hours_metric"), f"{hrs_body['totalHours']} h")
    except httpx.HTTPError:
        pass

    st.divider()
    is_staff = bool(user_roles(user) & STAFF_ROLES)
    filter_params = (
        (("created_by", str(user["id"])),)
        if is_staff
        else (("user_id", str(user["id"])),)
    )
    try:
        status_code, body = cached_get_json(
            "/documents",
            st.session_state.token,
            params_items=filter_params,
        )
    except httpx.HTTPError:
        st.error(backend_error())
        return

    if status_code == 401:
        logout()
    if status_code == 200:
        sorted_docs = sorted(
            body,
            key=lambda d: (d.get("createdAt", ""), d.get("id", 0)),
            reverse=True,
        )
        render_document_list(sorted_docs, key_prefix="my")
    else:
        st.error(str(body))
