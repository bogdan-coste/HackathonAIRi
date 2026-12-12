"""Staff panel: add volunteers, onboarding links, volunteer/coordinator pickers, PDF generation, hours, FTS5 search."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import streamlit as st

from ..api_client import (
    BRANCHES,
    DOC_TYPES,
    api_request,
    backend_error,
    cached_get_json,
    doc_label,
    download_bytes_lazy,
    format_api_error,
    invalidate_data_cache,
    logout,
    tr,
)
from ..components.document_list import render_document_list


def _render_add_volunteer_section(token: str) -> None:
    with st.expander(tr("add_volunteer_expander"), expanded=False):
        with st.form("staff_add_volunteer_form"):
            v_name = st.text_input(tr("full_name"), placeholder="Ana Popescu", max_chars=120)
            c1, c2 = st.columns(2)
            v_cnp = c1.text_input(tr("cnp"), placeholder="2990101123457", max_chars=13)
            v_dob = c2.date_input(
                tr("dob"),
                value=date(2002, 5, 10),
                min_value=date(1900, 1, 1),
                max_value=date.today(),
                format="YYYY-MM-DD",
            )
            c1, c2 = st.columns(2)
            v_series = c1.text_input(tr("id_series"), placeholder="CJ", max_chars=2)
            v_number = c2.text_input(tr("id_number"), placeholder="123456", max_chars=9)
            v_address = st.text_input(
                tr("address"),
                placeholder="Str. Universității 10, Cluj-Napoca, Cluj",
                max_chars=250,
            )
            c1, c2, c3 = st.columns(3)
            v_email = c1.text_input(tr("email"), placeholder="ana.popescu@example.com", max_chars=254)
            v_phone = c2.text_input(tr("phone"), placeholder="+40723000111", max_chars=24)
            v_branch = c3.selectbox(tr("branch"), options=list(BRANCHES), index=1)

            st.caption(tr("parent_section"))
            p1, p2 = st.columns(2)
            vp_name = p1.text_input(tr("parent_name"), max_chars=120, key="st_vp_name")
            vp_contact = p2.text_input(tr("parent_contact"), placeholder="parinte@example.com", max_chars=120, key="st_vp_contact")
            vp_consent = st.checkbox(tr("parent_consent_cb"), value=False, key="st_vp_consent")

            add_v_btn = st.form_submit_button(
                tr("add_volunteer_btn"), type="primary", width="stretch"
            )

        if add_v_btn:
            resp = api_request(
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
                invalidate_data_cache()
                st.success(tr("add_volunteer_ok", name=resp.json()["name"]))
            else:
                st.error(format_api_error(resp))

        st.divider()
        lc1, lc2 = st.columns([2, 1.5], vertical_alignment="bottom")
        link_branch = lc1.selectbox(tr("branch"), options=list(BRANCHES), index=1, key="link_br")
        if lc2.button(tr("onboarding_link_btn"), width="stretch"):
            l_resp = api_request(
                "POST",
                "/documents/onboarding-links",
                token=token,
                payload={"branch": link_branch},
            )
            if l_resp.status_code == 201:
                tok = l_resp.json()["token"]
                st.info(tr("onboarding_link_created", url=f"http://localhost:8501/?onboarding={tok}"))
            else:
                st.error(format_api_error(l_resp))


def _render_volunteer_picker(token: str) -> dict[str, Any] | None:
    vol_search = st.text_input(
        tr("search_volunteer_label"),
        placeholder=tr("search_volunteer_placeholder"),
        key="staff_volunteer_search",
    ).strip()

    page_size = 20
    if st.session_state.get("vol_search_prev") != vol_search:
        st.session_state.vol_search_prev = vol_search
        st.session_state.vol_limit = page_size
    st.session_state.setdefault("vol_limit", page_size)

    vol_params: list[tuple[str, str]] = [
        ("limit", str(st.session_state.vol_limit + 1)),
        ("offset", "0"),
    ]
    if vol_search:
        vol_params.append(("q", vol_search))

    try:
        vol_status, raw_volunteers = cached_get_json(
            "/documents/volunteers",
            token,
            params_items=tuple(vol_params),
        )
    except httpx.HTTPError:
        st.error(backend_error())
        return None
    if vol_status == 401:
        logout()
    if vol_status != 200:
        st.error(str(raw_volunteers))
        return None

    has_more = len(raw_volunteers) > st.session_state.vol_limit
    volunteers = raw_volunteers[: st.session_state.vol_limit]
    if not volunteers:
        st.info("Nu există voluntari care să corespundă căutării.")
        return None

    vol_by_id = {v["id"]: v for v in volunteers}
    if st.session_state.get("selected_volunteer_id") not in vol_by_id:
        st.session_state.selected_volunteer_id = volunteers[0]["id"]

    with st.container(height=230, border=True):
        for v in volunteers:
            is_selected = v["id"] == st.session_state.selected_volunteer_id
            minor_tag = " [MINOR]" if v["is_minor"] else ""
            roles_str = ", ".join(r["role"] for r in v.get("roles", [])) or "—"
            label = f"{v['name']} (@{v['username']}) · {v['email']} · {v['branch'] or '—'} · {roles_str}{minor_tag}"
            if st.button(
                label,
                key=f"pick_vol_{v['id']}",
                type="primary" if is_selected else "secondary",
                width="stretch",
            ):
                st.session_state.selected_volunteer_id = v["id"]
                st.rerun(scope="fragment")
        if has_more and st.button(
            tr("load_more_volunteers"),
            key="load_more_vols_btn",
            width="stretch",
        ):
            st.session_state.vol_limit += page_size
            st.rerun(scope="fragment")

    return vol_by_id[st.session_state.selected_volunteer_id]


def _render_coordinator_picker(token: str) -> str:
    coord_search = st.text_input(
        tr("search_coordinator_label"),
        placeholder=tr("search_coordinator_placeholder"),
        key="staff_coord_search",
    ).strip()
    coord_page_size = 15
    if st.session_state.get("coord_search_prev") != coord_search:
        st.session_state.coord_search_prev = coord_search
        st.session_state.coord_limit = coord_page_size
    st.session_state.setdefault("coord_limit", coord_page_size)

    coord_params: list[tuple[str, str]] = [
        ("limit", str(st.session_state.coord_limit + 1)),
        ("offset", "0"),
    ]
    if coord_search:
        coord_params.append(("q", coord_search))

    c_status, raw_coords = cached_get_json(
        "/documents/coordinators",
        token,
        params_items=tuple(coord_params),
    )
    coords = raw_coords[: st.session_state.coord_limit] if c_status == 200 else []
    has_more_coords = c_status == 200 and len(raw_coords) > st.session_state.coord_limit
    coord_by_id = {c["id"]: c for c in coords}
    if coords and st.session_state.get("selected_coordinator_id") not in coord_by_id:
        st.session_state.selected_coordinator_id = coords[0]["id"]

    if coords:
        with st.container(height=150, border=True):
            for c in coords:
                c_selected = c["id"] == st.session_state.selected_coordinator_id
                c_roles = ", ".join(r["role"] for r in c.get("roles", [])) or "—"
                c_lbl = f"{c['name']} · {c['branch'] or 'Toate filialele'} · {c_roles}"
                if st.button(
                    c_lbl,
                    key=f"pick_coord_{c['id']}",
                    type="primary" if c_selected else "secondary",
                    width="stretch",
                ):
                    st.session_state.selected_coordinator_id = c["id"]
                    st.rerun(scope="fragment")
            if has_more_coords and st.button(
                tr("load_more_coordinators"),
                key="load_more_coords_btn",
                width="stretch",
            ):
                st.session_state.coord_limit += coord_page_size
                st.rerun(scope="fragment")

    selected_coord = coord_by_id.get(st.session_state.get("selected_coordinator_id"))
    return selected_coord["name"] if selected_coord else st.session_state.user["name"]


@st.fragment
def render_staff_panel() -> None:
    st.subheader(tr("staff_title"))
    token = st.session_state.token

    _render_add_volunteer_section(token)
    target = _render_volunteer_picker(token)
    if target is None:
        return
    target_id = target["id"]

    col_gen, col_hours = st.columns(2)

    with col_gen:
        st.markdown(f"#### {tr('gen_section')}")
        doc_type = st.selectbox(
            tr("doc_type"),
            options=list(DOC_TYPES),
            format_func=doc_label,
            key="staff_doc_type",
        )
        include_annexes = False
        if doc_type == "CONTRACT":
            include_annexes = st.checkbox(
                tr("inc_annex_contract"),
                value=True,
                key="staff_include_annexes_contract",
            )
        elif doc_type == "CERTIFICAT":
            include_annexes = st.checkbox(
                tr("inc_annex_cert"),
                value=True,
                key="staff_include_annexes_cert",
            )

        show_staff_activity = doc_type in {
            "CONTRACT",
            "FISA_VOLUNTARIAT",
            "RAPORT_ACTIVITATE",
        } or (doc_type == "CERTIFICAT" and include_annexes)

        selected_coord_name = _render_coordinator_picker(token)

        with st.form("staff_generate_form"):
            st.markdown(
                f"**{tr('selected_volunteer_field')}:** `{target['name']}` ({target['email']})"
            )
            st.markdown(f"**{tr('coordinator')}:** `{selected_coord_name}`")
            allow_dup = False
            if doc_type == "CONTRACT":
                allow_dup = st.checkbox(tr("allow_duplicate_contract"), value=False)
            activities = ""
            competencies = ""
            if show_staff_activity:
                activities = st.text_input(
                    tr("activities_opt"),
                    placeholder="Activități educaționale și organizare evenimente",
                )
                competencies = st.text_input(
                    tr("competencies_opt"),
                    placeholder="Comunicare, lucru în echipă, STEM",
                )
            gen_btn = st.form_submit_button(
                tr("generate_pdf_btn"), type="primary", width="stretch"
            )

        if gen_btn:
            resp = api_request(
                "POST",
                "/documents/generate",
                token=token,
                payload={
                    "docType": doc_type,
                    "userId": target_id,
                    "includeAnnexes": include_annexes,
                    "allowDuplicate": allow_dup,
                    "coordinatorName": selected_coord_name,
                    "activitiesSummary": activities or None,
                    "competencies": competencies or None,
                },
            )
            if resp.status_code == 201:
                nums = ", ".join(d["registryNumber"] for d in resp.json())
                invalidate_data_cache()
                st.success(tr("generated_ok", nums=nums))
            else:
                st.error(format_api_error(resp))

        if target["is_minor"]:
            st.markdown(f"#### {tr('parent_section')}")
            with st.form("parent_consent_form"):
                p_name = st.text_input(tr("parent_name"), placeholder="Maria Popescu")
                p_cnp = st.text_input(tr("parent_cnp"), max_chars=13)
                p_contact = st.text_input(tr("parent_contact"), placeholder="parinte@example.com")
                p_given = st.checkbox(tr("parent_consent_cb"), value=True)
                p_submit = st.form_submit_button(tr("save_consent_btn"), width="stretch")

            if p_submit:
                c_resp = api_request(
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
                    invalidate_data_cache()
                    st.success(tr("consent_ok"))
                else:
                    st.error(format_api_error(c_resp))

    with col_hours:
        st.markdown(f"#### {tr('hours_section')}")
        with st.form("log_hours_form"):
            st.markdown(
                f"**{tr('selected_volunteer_field')}:** `{target['name']}` ({target['email']})"
            )
            act_date = st.date_input(tr("activity_date"), value=date.today())
            hours_val = st.number_input(tr("hours_count"), min_value=0.5, max_value=200.0, value=2.0, step=0.5)
            desc = st.text_input(tr("activity_desc"), placeholder="Atelier rachetomodelism Cluj")
            resp_txt = st.text_input(tr("responsibilities"), placeholder="Coordonare participanți")
            comp_txt = st.text_input(tr("competencies_acq"), placeholder="Public speaking, organizare")
            h_submit = st.form_submit_button(tr("add_hours_btn"), width="stretch")

        if h_submit:
            if len(desc.strip()) < 3:
                st.error(tr("activity_desc_required"))
            else:
                h_resp = api_request(
                    "POST",
                    f"/documents/users/{target_id}/hours",
                    token=token,
                    payload={
                        "activityDate": act_date.isoformat(),
                        "hours": float(hours_val),
                        "activityDescription": desc.strip(),
                        "responsibilities": resp_txt.strip(),
                        "competenciesAcquired": comp_txt.strip(),
                    },
                )
                if h_resp.status_code == 201:
                    invalidate_data_cache()
                    st.success(tr("hours_ok", hours=hours_val, name=target["name"]))
                else:
                    st.error(format_api_error(h_resp))

    st.divider()
    header_col, export_col = st.columns([3, 1.3], vertical_alignment="center")
    header_col.markdown(f"#### {tr('search_and_registry')}")
    export_col.download_button(
        tr("export_csv"),
        icon=":material/table_view:",
        data=lambda t=token: download_bytes_lazy(
            "/documents/registry/export.csv", t, accept="text/csv"
        ),
        file_name="rospin_registry.csv",
        mime="text/csv",
        on_click="ignore",
        width="stretch",
    )

    search_query = st.text_input(
        tr("search_label"),
        placeholder=tr("search_placeholder"),
        help=tr("search_help"),
        key="staff_pdf_search",
    ).strip()

    if search_query:
        search_status, search_body = cached_get_json(
            "/documents/search",
            token,
            params_items=(("q", search_query),),
        )
        if search_status == 200:
            st.caption(tr("search_count", count=len(search_body), q=search_query))
            render_document_list(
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
        docs_status, docs_body = cached_get_json("/documents", token)
        if docs_status == 200:
            render_document_list(docs_body, key_prefix="staff", allow_status_edit=True)
