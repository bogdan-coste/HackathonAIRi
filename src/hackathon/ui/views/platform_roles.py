"""Platform role views: Evenimente & QR."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from ..api_client import (
    BRANCHES,
    api_request,
    cached_get_json,
    format_api_error,
    invalidate_data_cache,
    user_roles,
)


@st.fragment
def render_events_panel(user: dict[str, Any]) -> None:
    st.subheader("Evenimente & Check-in cod QR")
    token = st.session_state.token
    roles = user_roles(user)

    if roles & {"COORDONATOR_FILIALA", "ADMIN"}:
        with (
            st.expander("Creează eveniment nou (COORDONATOR_FILIALA / ADMIN)", expanded=False),
            st.form("create_event_form"),
        ):
            ev_title = st.text_input("Titlu eveniment", placeholder="ROSPIN Space Meetup Cluj")
            e1, e2 = st.columns(2)
            ev_date = e1.date_input("Data", value=date.today())
            ev_branch = e2.selectbox("Filială", options=list(BRANCHES), index=1)
            if st.form_submit_button("Creează eveniment", type="primary", width="stretch"):
                r = api_request(
                    "POST",
                    "/platform/events",
                    token=token,
                    payload={"title": ev_title, "eventDate": ev_date.isoformat(), "branch": ev_branch},
                )
                if r.status_code == 201:
                    invalidate_data_cache()
                    st.success(f"Eveniment creat! Cod QR: `{r.json()['qrCode']}`")
                else:
                    st.error(format_api_error(r))

    if roles & {"STAFF_EVENIMENT", "COORDONATOR_FILIALA", "ADMIN"}:
        with st.container(border=True):
            st.markdown("#### Scanează check-in QR (STAFF_EVENIMENT)")
            with st.form("qr_checkin_form"):
                q1, q2 = st.columns(2)
                qr_input = q1.text_input("Cod QR eveniment", placeholder="ROSPIN-EVT-...")
                uid_input = q2.number_input("ID Participant / Voluntar", min_value=1, step=1, value=1)
                if st.form_submit_button("Înregistrează prezența (+15 puncte)", type="primary", width="stretch"):
                    r = api_request(
                        "POST",
                        "/platform/events/checkin",
                        token=token,
                        payload={"qrCode": qr_input, "userId": int(uid_input)},
                    )
                    if r.status_code == 200:
                        body = r.json()
                        invalidate_data_cache()
                        msg = (
                            "Prezență înregistrată (+15 puncte)!"
                            if body["pointsAwarded"]
                            else "Prezență deja înregistrată (punctele nu se acordă de două ori)."
                        )
                        st.success(msg)
                    else:
                        st.error(format_api_error(r))

    ev_status, events = cached_get_json("/platform/events", token)
    if ev_status == 200 and events:
        for ev in events:
            with st.container(border=True):
                st.markdown(
                    f"**{ev['title']}** · `{ev['eventDate']}` · Filială: `{ev['branch'] or '—'}`  \n"
                    f"Cod QR: `{ev['qrCode']}` · Prezențe înregistrate: **{ev['checkinsCount']}**"
                )
    else:
        st.info("Nu există evenimente create încă.")
