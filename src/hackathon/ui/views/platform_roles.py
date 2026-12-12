"""Platform role views: Deconturi, Evenimente & QR, Cursuri/Jocuri/Puncte, and Știri."""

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
def render_expenses_panel(user: dict[str, Any]) -> None:
    st.subheader("Deconturi (Cheltuieli rambursabile)")
    token = st.session_state.token
    roles = user_roles(user)

    if roles & {"VOLUNTAR", "ADMIN"}:
        with st.expander("Depune un decont nou", expanded=False), st.form("submit_expense_form"):
            e1, e2 = st.columns(2)
            amount = e1.number_input("Sumă (RON)", min_value=1.0, max_value=50000.0, value=50.0)
            iban = e2.text_input("IBAN (date de test)", placeholder="RO49AAAA1B31007593840000")
            desc = st.text_input("Descriere cheltuială", placeholder="Materiale atelier spațial")
            br = st.selectbox("Filială", options=list(BRANCHES), index=1)
            if st.form_submit_button("Trimite decont", type="primary", width="stretch"):
                resp = api_request(
                    "POST",
                    "/platform/expenses",
                    token=token,
                    payload={"amount": float(amount), "iban": iban, "description": desc, "branch": br},
                )
                if resp.status_code == 201:
                    invalidate_data_cache()
                    st.success("Decontul a fost depus!")
                else:
                    st.error(format_api_error(resp))

    st_code, claims = cached_get_json("/platform/expenses", token)
    if st_code != 200:
        st.error(str(claims))
        return
    if not claims:
        st.info("Nu există deconturi înregistrate.")
        return

    can_approve = bool(roles & {"COORDONATOR_FILIALA", "FINANCIAR", "ADMIN"})
    can_pay = bool(roles & {"FINANCIAR", "ADMIN"})

    for c in claims:
        with st.container(border=True):
            c1, c2 = st.columns([3, 1.5], vertical_alignment="center")
            c1.markdown(
                f"**{c['description']}** · `{c['amount']} RON` · Status: `{c['status']}`  \n"
                f"Solicitant: **{c['userName']}** · Filială: `{c['branch'] or '—'}` · IBAN: `{c['iban']}`"
            )
            if can_approve and c["status"] == "SUBMITTED" and c["userId"] != user["id"]:
                if c2.button("Aprobă", key=f"exp_app_{c['id']}", type="primary", width="stretch"):
                    r = api_request("PATCH", f"/platform/expenses/{c['id']}/approve", token=token)
                    if r.status_code == 200:
                        invalidate_data_cache()
                        st.rerun(scope="fragment")
                    else:
                        st.error(format_api_error(r))
                if c2.button("Respinge", key=f"exp_rej_{c['id']}", width="stretch"):
                    r = api_request("PATCH", f"/platform/expenses/{c['id']}/reject", token=token)
                    if r.status_code == 200:
                        invalidate_data_cache()
                        st.rerun(scope="fragment")
                    else:
                        st.error(format_api_error(r))
            elif (
                can_pay
                and c["status"] == "APPROVED"
                and c["userId"] != user["id"]
                and c2.button("Marchează Plătit", key=f"exp_pay_{c['id']}", type="primary", width="stretch")
            ):
                r = api_request("PATCH", f"/platform/expenses/{c['id']}/pay", token=token)
                if r.status_code == 200:
                    invalidate_data_cache()
                    st.rerun(scope="fragment")
                else:
                    st.error(format_api_error(r))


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


@st.fragment
def render_courses_games_panel(user: dict[str, Any]) -> None:
    st.subheader("Cursuri, Jocuri & Puncte")
    token = st.session_state.token
    roles = user_roles(user)

    bal_status, bal_body = cached_get_json("/points/me/balance", token)
    if bal_status == 200:
        st.metric("Punctele mele (ROSPIN Points)", f"{bal_body['balance']} pts")

    if roles & {"EDITOR_CURS", "ADMIN"}:
        with st.expander("Creează curs nou (EDITOR_CURS)", expanded=False), st.form("create_course_form"):
            ct = st.text_input("Titlu curs", placeholder="Introducere în CubeSat")
            cd = st.text_input("Descriere", placeholder="Bazele proiectării nanosateliților")
            cb = st.selectbox("Filială", options=["(Toate)", *BRANCHES])
            if st.form_submit_button("Creează curs", type="primary", width="stretch"):
                r = api_request(
                    "POST",
                    "/platform/courses",
                    token=token,
                    payload={"title": ct, "description": cd, "branch": None if cb == "(Toate)" else cb},
                )
                if r.status_code == 201:
                    invalidate_data_cache()
                    st.success("Curs creat!")
                else:
                    st.error(format_api_error(r))

    st.markdown("#### Cursuri disponibile")
    c_status, courses = cached_get_json("/platform/courses", token)
    if c_status == 200 and courses:
        for crs in courses:
            with st.container(border=True):
                c1, c2 = st.columns([3, 1.4], vertical_alignment="center")
                c1.markdown(f"**{crs['title']}** (`{crs['branch'] or 'Global'}`)  \n{crs['description']}")
                if c2.button("Finalizează lecția (+20 pts)", key=f"crs_done_{crs['id']}", width="stretch"):
                    r = api_request("POST", f"/platform/courses/{crs['id']}/complete", token=token)
                    if r.status_code == 200:
                        invalidate_data_cache()
                        st.success("+20 puncte acordate!" if r.json()["created"] else "Lecția era deja finalizată.")
                if roles & {"EDITOR_CURS", "ADMIN"}:
                    rc1, rc2, rc3 = st.columns([1.2, 1.2, 1.0], vertical_alignment="bottom")
                    cu_id = rc1.number_input("User ID", min_value=1, step=1, value=1, key=f"cr_uid_{crs['id']}")
                    cu_role = rc2.selectbox("Rol curs", ["STUDENT", "INSTRUCTOR"], key=f"cr_rl_{crs['id']}")
                    if rc3.button("Atribuie", key=f"cr_btn_{crs['id']}", width="stretch"):
                        rr = api_request(
                            "POST",
                            f"/platform/courses/{crs['id']}/roles",
                            token=token,
                            payload={"userId": int(cu_id), "courseRole": cu_role},
                        )
                        if rr.status_code == 201:
                            invalidate_data_cache()
                            st.success("Rol de curs atribuit!")
    else:
        st.info("Nu există cursuri încă.")

    st.divider()
    st.markdown("#### Joc educațional: ROSPIN Space Quiz (+10 pts / întrebare)")
    q_status, quizzes = cached_get_json("/platform/games/space-quiz", token)
    if q_status == 200:
        for q in quizzes:
            with st.form(f"quiz_{q['quizId']}"):
                st.write(f"**{q['question']}**")
                ans = st.text_input("Răspunsul tău", key=f"ans_{q['quizId']}")
                if st.form_submit_button("Verifică răspunsul", width="stretch"):
                    r = api_request(
                        "POST",
                        "/platform/games/space-quiz",
                        token=token,
                        payload={"quizId": q["quizId"], "answer": ans},
                    )
                    if r.status_code == 200:
                        res = r.json()
                        if res["correct"]:
                            invalidate_data_cache()
                            st.success(
                                "Corect! +10 puncte!"
                                if res["pointsAwarded"]
                                else "Corect! (Punctele au fost deja acordate.)"
                            )
                        else:
                            st.warning(res["message"])


@st.fragment
def render_news_panel(user: dict[str, Any]) -> None:
    st.subheader("Știri ROSPIN & Ecosistemul Spațial")
    token = st.session_state.token
    roles = user_roles(user)
    can_edit = bool(roles & {"EDITOR_STIRI", "ADMIN"})

    if can_edit:
        with st.expander("Scrie o știre nouă (EDITOR_STIRI)", expanded=False), st.form("create_news_form"):
            nt = st.text_input("Titlu știre", placeholder="ROSPIN lansează noua ediție Academy")
            nb = st.text_area("Conținut", placeholder="Detalii despre program...")
            if st.form_submit_button("Salvează ciornă (DRAFT)", type="primary", width="stretch"):
                r = api_request("POST", "/platform/news", token=token, payload={"title": nt, "body": nb})
                if r.status_code == 201:
                    invalidate_data_cache()
                    st.success("Articol salvat ca DRAFT!")
                else:
                    st.error(format_api_error(r))

    n_status, articles = cached_get_json("/platform/news", token)
    if n_status == 200 and articles:
        for art in articles:
            with st.container(border=True):
                st.markdown(f"#### {art['title']}  \n`{art['status']}` · Autor: **{art['authorName'] or '—'}**")
                st.write(art["body"])
                if can_edit:
                    nc1, nc2 = st.columns([2, 1], vertical_alignment="bottom")
                    nst = nc1.selectbox(
                        "Status editorial",
                        ["DRAFT", "REVIEW", "PUBLISHED"],
                        index=["DRAFT", "REVIEW", "PUBLISHED"].index(art["status"]),
                        key=f"news_st_{art['id']}",
                    )
                    if nc2.button("Actualizează", key=f"news_btn_{art['id']}", width="stretch"):
                        r = api_request(
                            "PATCH",
                            f"/platform/news/{art['id']}/status",
                            token=token,
                            payload={"status": nst},
                        )
                        if r.status_code == 200:
                            invalidate_data_cache()
                            st.rerun(scope="fragment")
    else:
        st.info("Nu există știri publicate încă.")
