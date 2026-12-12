"""Scrollable, paginated PDF document list component with highlight preview and status editing."""

from __future__ import annotations

from typing import Any

import httpx
import streamlit as st

from ..api_client import (
    CONTRACT_STATUSES,
    api_request,
    backend_error,
    doc_label,
    download_bytes_lazy,
    format_api_error,
    invalidate_data_cache,
    tr,
)


def render_document_list(
    docs: list[dict[str, Any]],
    key_prefix: str,
    *,
    search_query: str | None = None,
    allow_status_edit: bool = False,
    page_size: int = 10,
    box_height: int = 480,
) -> None:
    if not docs:
        st.info(tr("no_docs"))
        return

    limit_key = f"{key_prefix}_docs_limit"
    query_key = f"{key_prefix}_docs_query"
    if st.session_state.get(query_key) != (search_query or ""):
        st.session_state[query_key] = search_query or ""
        st.session_state[limit_key] = page_size
    st.session_state.setdefault(limit_key, page_size)

    visible_limit = int(st.session_state[limit_key])
    visible_docs = docs[:visible_limit]
    remaining = max(0, len(docs) - len(visible_docs))

    token = st.session_state.token
    with st.container(height=box_height, border=True):
        for doc in visible_docs:
            with st.container(border=True):
                info_col, action_col = st.columns([3.0, 1.5], vertical_alignment="center")
                label = doc_label(doc["docType"])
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
                        tr("download_hl_pdf"),
                        icon=":material/ink_highlighter:",
                        data=lambda u=hl_url, t=token, q=search_query: download_bytes_lazy(
                            u, t, params={"q": q}
                        ),
                        file_name=f"{safe_reg}_{doc['docType'].lower()}_highlighted.pdf",
                        mime="application/pdf",
                        key=f"{key_prefix}_hl_{doc['id']}",
                        on_click="ignore",
                        width="stretch",
                    )
                action_col.download_button(
                    tr("download_pdf"),
                    icon=":material/download:",
                    data=lambda u=dl_url, t=token: download_bytes_lazy(u, t),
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
                        tr("status_label"),
                        options=list(CONTRACT_STATUSES),
                        index=cur_idx,
                        key=f"{key_prefix}_st_sel_{doc['id']}",
                    )
                    if s_col2.button(
                        tr("status_save"),
                        key=f"{key_prefix}_st_btn_{doc['id']}",
                        width="stretch",
                    ):
                        st_resp = api_request(
                            "PATCH",
                            f"/documents/{doc['id']}/status",
                            token=token,
                            payload={"status": new_status},
                        )
                        if st_resp.status_code == 200:
                            invalidate_data_cache()
                            st.success(tr("status_ok", status=new_status))
                            st.rerun(scope="fragment")
                        else:
                            st.error(format_api_error(st_resp))

                if search_query:
                    show_preview = st.toggle(
                        tr("preview_highlights"),
                        key=f"{key_prefix}_prev_{doc['id']}",
                        value=False,
                    )
                    if show_preview:
                        try:
                            prev_resp = api_request(
                                "GET",
                                f"/documents/{doc['id']}/highlight-preview",
                                token=token,
                                params={"q": search_query},
                                accept="image/png",
                            )
                        except httpx.HTTPError:
                            st.error(backend_error())
                        else:
                            if prev_resp.status_code == 200:
                                pg = prev_resp.headers.get("X-Highlighted-Page", "1")
                                cnt = prev_resp.headers.get("X-Highlight-Count", "0")
                                st.caption(f"Pagina {pg} · {cnt} highlights (`{search_query}`)")
                                st.image(prev_resp.content, width="stretch")
                            else:
                                st.error(format_api_error(prev_resp))

        if remaining > 0 and st.button(
            tr("load_more_docs", remaining=remaining),
            key=f"{key_prefix}_load_more_docs",
            width="stretch",
        ):
            st.session_state[limit_key] = visible_limit + page_size
            st.rerun(scope="fragment")
