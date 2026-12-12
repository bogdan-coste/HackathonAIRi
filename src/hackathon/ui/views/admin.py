"""Admin view: PDF template layout uploads, policy settings, role management, and AuditLog."""

from __future__ import annotations

import streamlit as st

from ..api_client import (
    ALL_ROLES,
    BRANCHES,
    DOC_TYPES,
    api_request,
    cached_get_json,
    doc_label,
    download_bytes_lazy,
    format_api_error,
    invalidate_data_cache,
    tr,
)


@st.fragment
def render_admin_panel() -> None:
    st.subheader(tr("admin_title"))
    st.caption(tr("admin_caption"))
    token = st.session_state.token

    with st.container(border=True):
        st.markdown(f"#### {tr('upload_header')}")
        with st.form("upload_template_form"):
            doc_type = st.selectbox(
                tr("upload_doc_type"),
                options=list(DOC_TYPES),
                format_func=doc_label,
            )
            title = st.text_input(tr("upload_title_opt"))
            description = st.text_input(tr("upload_desc_opt"))
            uploaded_pdf = st.file_uploader(tr("upload_file"), type=["pdf"])
            upload_btn = st.form_submit_button(
                tr("upload_btn"), type="primary", width="stretch"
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

                resp = api_request(
                    "POST",
                    f"/documents/templates/{doc_type}/upload",
                    token=token,
                    files=files,
                    data=form_data,
                )
                if resp.status_code == 201:
                    tpl = resp.json()
                    invalidate_data_cache()
                    st.success(tr("upload_ok", version=tpl["version"]))
                else:
                    st.error(format_api_error(resp))

    st.divider()
    show_history = st.checkbox(tr("show_history"), value=False)
    tpl_status, tpls = cached_get_json(
        "/documents/templates",
        token,
        params_items=(("include_history", str(show_history).lower()),),
    )
    if tpl_status == 200:
        templates_by_type = {doc_type: [] for doc_type in DOC_TYPES}
        for tpl in tpls:
            templates_by_type.setdefault(tpl["docType"], []).append(tpl)

        defined = sum(1 for doc_type in DOC_TYPES if templates_by_type.get(doc_type))
        st.caption(tr("tpl_summary", defined=defined, total=len(DOC_TYPES)))

        for doc_type in DOC_TYPES:
            entries = templates_by_type.get(doc_type, [])
            if not entries:
                with st.container(border=True):
                    info_col, _ = st.columns([3.2, 1.3], vertical_alignment="center")
                    info_col.markdown(
                        f"**{doc_label(doc_type)}** (`{doc_type}`) · `{tr('tpl_missing_state')}`"
                    )
                    info_col.caption(tr("tpl_missing_hint"))
                continue

            for tpl in entries:
                with st.container(border=True):
                    info_col, action_col = st.columns([3.2, 1.3], vertical_alignment="center")
                    badge = (
                        "PDF Personalizat (Admin)"
                        if tpl["isCustomUpload"]
                        else "PDF Inițial ROSPIN"
                    )
                    status_txt = "Activ" if tpl["isActive"] else "Arhivat"
                    info_col.markdown(
                        f"**{tpl['title']}** (`{tpl['docType']}`) · **v{tpl['version']}** · `{status_txt}` · `{badge}`  \n"
                        f"{tpl['description']}"
                    )
                    dl_url = tpl["downloadUrl"]
                    action_col.download_button(
                        tr("preview_tpl"),
                        icon=":material/visibility:",
                        data=lambda u=dl_url, t=token: download_bytes_lazy(u, t),
                        file_name=f"template_{tpl['docType'].lower()}_v{tpl['version']}.pdf",
                        mime="application/pdf",
                        key=f"tpl_dl_{tpl['id']}",
                        on_click="ignore",
                        width="stretch",
                    )
    else:
        st.error(str(tpls))

    st.divider()
    st.markdown(f"#### {tr('policies_header')}")
    pol_status, policies = cached_get_json("/documents/settings", token)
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
                if pc3.button(tr("policy_save_btn"), key=f"pol_btn_{pol['key']}", width="stretch"):
                    p_resp = api_request(
                        "PATCH",
                        f"/documents/settings/{pol['key']}",
                        token=token,
                        payload={"value": new_val},
                    )
                    if p_resp.status_code == 200:
                        invalidate_data_cache()
                        st.success(tr("policy_ok", key=pol["key"], value=new_val))
                    else:
                        st.error(format_api_error(p_resp))

    st.divider()
    st.markdown("#### Administrare Roluri (ADMIN)")
    u_status, admin_users = cached_get_json("/admin/users", token)
    if u_status == 200 and admin_users:
        u_map = {f"{u['name']} (@{u['username']})": u for u in admin_users}
        sel_u_lbl = st.selectbox("Utilizator", list(u_map.keys()), key="admin_role_user")
        sel_u = u_map[sel_u_lbl]
        with st.form("assign_role_form"):
            rc1, rc2 = st.columns(2)
            r_choice = rc1.selectbox("Rol", options=list(ALL_ROLES))
            b_choice = rc2.selectbox("Filială (gol = toate)", options=["(Toate)", *BRANCHES])
            if st.form_submit_button("Atribuie rol", type="primary", width="stretch"):
                r_resp = api_request(
                    "POST",
                    f"/admin/users/{sel_u['id']}/roles",
                    token=token,
                    payload={
                        "role": r_choice,
                        "branch": None if b_choice == "(Toate)" else b_choice,
                    },
                )
                if r_resp.status_code == 201:
                    invalidate_data_cache()
                    st.success(f"Rolul {r_choice} a fost atribuit.")
                else:
                    st.error(format_api_error(r_resp))

        for role_item in sel_u.get("roles", []):
            rr1, rr2 = st.columns([3, 1], vertical_alignment="center")
            rr1.write(f"• `{role_item['role']}` ({role_item['branch'] or 'toate filialele'})")
            if rr2.button("Șterge", key=f"rm_role_{role_item['id']}", width="stretch"):
                d_resp = api_request(
                    "DELETE",
                    f"/admin/users/{sel_u['id']}/roles/{role_item['id']}",
                    token=token,
                )
                if d_resp.status_code == 204:
                    invalidate_data_cache()
                    st.rerun(scope="fragment")

    st.divider()
    st.markdown("#### AuditLog (ultimele acțiuni)")
    al_status, audit_rows = cached_get_json(
        "/admin/audit-logs", token, params_items=(("limit", "30"),)
    )
    if al_status == 200:
        for entry in audit_rows[:15]:
            st.caption(
                f"`{entry['createdAt'][:19]}` · **{entry['action']}** · "
                f"{entry['entity']}#{entry['entityId']} (actor={entry['actorId']})"
            )
