"""Generated-document listing, full-text search, status, and downloads."""

from __future__ import annotations

import csv
import html
import io
import re
import sqlite3
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from ...core.deps import (
    CurrentUser,
    DbConnection,
)
from ...models.domain import (
    ContractStatus,
    DocumentType,
    log_audit,
    user_has_role,
)
from ...models.schemas import (
    DocumentSearchResult,
    DocumentStatusUpdate,
    GeneratedDocumentPublic,
)
from ...services.pdf_templates import (
    backfill_search_index,
    document_slug,
    documents_dir,
    render_highlighted_page_png,
    render_highlighted_pdf,
    sha256_bytes,
)
from .common import (
    STAFF_ROLES,
    StaffUser,
    _can_staff_access_branch,
    _doc_from_row,
    _require_staff_branch_access,
    _staff_allowed_branches,
)

router = APIRouter()


def _is_staff(db: sqlite3.Connection, user_id: int) -> bool:
    return any(user_has_role(db, user_id, role) for role in STAFF_ROLES)


@router.get(
    "",
    response_model=list[GeneratedDocumentPublic],
    summary="List generated documents (own for volunteers, branch-scoped for coordinators)",
)
def list_documents(
    user: CurrentUser,
    db: DbConnection,
    user_id: Annotated[int | None, Query()] = None,
    created_by: Annotated[int | None, Query()] = None,
    doc_type: Annotated[DocumentType | None, Query()] = None,
) -> list[GeneratedDocumentPublic]:
    staff = _is_staff(db, int(user["id"]))
    clauses: list[str] = []
    params: list[Any] = []

    if not staff:
        if user_id is not None and user_id != int(user["id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Volunteers can only view their own documents.",
            )
        user_id = int(user["id"])
        created_by = None
    else:
        allowed_branches = _staff_allowed_branches(db, int(user["id"]))
        if allowed_branches is not None:
            placeholders = ", ".join("?" for _ in allowed_branches)
            clauses.append(f"(u.branch IN ({placeholders}) OR d.userId = ? OR d.createdBy = ?)")
            params.extend(sorted(allowed_branches))
            params.append(int(user["id"]))
            params.append(int(user["id"]))

    if user_id is not None:
        clauses.append("d.userId = ?")
        params.append(user_id)
    if created_by is not None:
        clauses.append("d.createdBy = ?")
        params.append(created_by)
    if doc_type is not None:
        clauses.append("d.docType = ?")
        params.append(doc_type.value)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.execute(
        f"""
        SELECT d.*, u.name AS userName
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        {where}
        ORDER BY d.createdAt DESC, d.id DESC
        """,
        params,
    ).fetchall()
    return [_doc_from_row(row) for row in rows]


_FTS_TOKEN_RE = re.compile(r'"([^"]+)"|(\S+)')

_FTS_SIMPLE_WORD_RE = re.compile(r"^[0-9A-Za-zÀ-ÿșȘțȚăĂâÂîÎ_]+$")

_FTS_OPERATORS = {"AND", "OR", "NOT"}

_MARK_START = "__ROSPIN_MARK_START__"

_MARK_END = "__ROSPIN_MARK_END__"


def _build_fts5_query(raw: str) -> str:
    """Convert user search text into a safe SQLite FTS5 MATCH expression.

    Supports exact phrases ("Ana Popescu"), boolean operators (AND/OR/NOT),
    automatic prefix matching on plain words and partial emails (e.g. admin@ex),
    and punctuation tokens (e.g. 2026/001).
    """
    parts: list[str] = []
    for phrase, token in _FTS_TOKEN_RE.findall(raw):
        if phrase:
            clean_phrase = phrase.replace('"', " ").strip()
            if clean_phrase:
                parts.append(f'"{clean_phrase}"')
            continue

        if token in _FTS_OPERATORS and parts and parts[-1] not in _FTS_OPERATORS:
            parts.append(token)
            continue

        if token.endswith("*") and len(token) > 1:
            stem = token[:-1]
            if _FTS_SIMPLE_WORD_RE.fullmatch(stem):
                parts.append(f"{stem}*")
                continue

        if _FTS_SIMPLE_WORD_RE.fullmatch(token):
            parts.append(f"{token}*" if len(token) >= 2 else token)
        else:
            # Handle partial emails / punctuated terms like "admin@ex" or "2026/001"
            subtokens = re.findall(r"[0-9A-Za-zÀ-ÿșȘțȚăĂâÂîÎ_]+", token)
            if subtokens:
                for idx, sub in enumerate(subtokens):
                    is_last = idx == len(subtokens) - 1
                    parts.append(f"{sub}*" if (is_last and len(sub) >= 2) else sub)
            else:
                escaped = token.replace('"', " ").strip()
                if escaped:
                    parts.append(f'"{escaped}"')

    while parts and parts[-1] in _FTS_OPERATORS:
        parts.pop()
    return " ".join(parts)


def _format_safe_snippet(raw_snippet: str | None) -> str:
    if not raw_snippet:
        return ""
    escaped = html.escape(raw_snippet)
    return escaped.replace(_MARK_START, "<mark>").replace(_MARK_END, "</mark>")


@router.get(
    "/search",
    response_model=list[DocumentSearchResult],
    summary="Full-text keyword search across generated PDFs (branch-scoped for coordinators)",
)
def search_documents(
    staff: StaffUser,
    db: DbConnection,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DocumentSearchResult]:
    backfill_search_index(db)

    fts_query = _build_fts5_query(q.strip())
    if not fts_query:
        return []

    allowed_branches = _staff_allowed_branches(db, int(staff["id"]))
    branch_clause = ""
    params: list[Any] = [_MARK_START, _MARK_END, fts_query]
    if allowed_branches is not None:
        placeholders = ", ".join("?" for _ in allowed_branches)
        branch_clause = f"AND u.branch IN ({placeholders})"
        params.extend(sorted(allowed_branches))
    params.append(limit)

    try:
        rows = db.execute(
            f"""
            SELECT
                d.*,
                u.name AS userName,
                bm25("DocumentSearchIndex") AS rank,
                snippet(
                    "DocumentSearchIndex",
                    5,
                    ?,
                    ?,
                    ' … ',
                    28
                ) AS snippet
            FROM "DocumentSearchIndex"
            JOIN "GeneratedDocument" d ON d.id = "DocumentSearchIndex".documentId
            JOIN "User" u ON u.id = d.userId
            WHERE "DocumentSearchIndex" MATCH ?
            {branch_clause}
            ORDER BY rank
            LIMIT ?
            """,
            params,
        ).fetchall()
    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid search query: {exc}",
        ) from exc

    results: list[DocumentSearchResult] = []
    for row in rows:
        base = _doc_from_row(row)
        results.append(
            DocumentSearchResult(
                **base.model_dump(),
                rank=round(float(row["rank"]), 4),
                snippet=_format_safe_snippet(row["snippet"]),
            )
        )
    return results


@router.get(
    "/registry/export.csv",
    summary="Export the document registry as CSV (branch-scoped for coordinators)",
    responses={200: {"content": {"text/csv": {}}}},
)
def export_registry_csv(
    staff: StaffUser,
    db: DbConnection,
) -> Response:
    allowed_branches = _staff_allowed_branches(db, int(staff["id"]))
    where_clause = ""
    params: list[Any] = []
    if allowed_branches is not None:
        placeholders = ", ".join("?" for _ in allowed_branches)
        where_clause = f"WHERE u.branch IN ({placeholders})"
        params.extend(sorted(allowed_branches))

    rows = db.execute(
        f"""
        SELECT
            d.registryNumber,
            d.createdAt,
            d.docType,
            d.templateVersion,
            u.name AS userName,
            u.email AS userEmail,
            u.branch AS branch,
            d.status,
            d.sha256Hash
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        {where_clause}
        ORDER BY d.registryYear, d.registrySequence
        """,
        params,
    ).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "registryNumber",
            "createdAt",
            "docType",
            "templateVersion",
            "volunteerName",
            "volunteerEmail",
            "branch",
            "status",
            "sha256Hash",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["registryNumber"],
                r["createdAt"],
                r["docType"],
                r["templateVersion"],
                r["userName"],
                r["userEmail"],
                r["branch"] or "",
                r["status"],
                r["sha256Hash"],
            ]
        )

    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="rospin_registry.csv"'},
    )


def _load_authorized_document(
    db: sqlite3.Connection,
    doc_id: int,
    user: sqlite3.Row,
) -> sqlite3.Row:
    row = db.execute(
        """
        SELECT d.*, u.name AS userName, u.branch AS userBranch
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id = ?
        """,
        (doc_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    is_owner = int(row["userId"]) == int(user["id"])
    if not is_owner and not _can_staff_access_branch(db, int(user["id"]), row["userBranch"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this document.",
        )
    return row


@router.patch(
    "/{doc_id}/status",
    response_model=GeneratedDocumentPublic,
    summary="Update a document/contract lifecycle status (DRAFT/GENERATED/SIGNED/ACTIVE/ENDED)",
)
def update_document_status(
    doc_id: int,
    payload: DocumentStatusUpdate,
    staff: StaffUser,
    db: DbConnection,
) -> GeneratedDocumentPublic:
    row = db.execute(
        """
        SELECT d.*, u.name AS userName, u.branch AS userBranch
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id = ?
        """,
        (doc_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    _require_staff_branch_access(db, int(staff["id"]), row["userBranch"])
    previous = row["status"]
    db.execute(
        'UPDATE "GeneratedDocument" SET status = ? WHERE id = ?',
        (payload.status.value, doc_id),
    )
    log_audit(
        db,
        actor_id=int(staff["id"]),
        action="document.status_updated",
        entity="GeneratedDocument",
        entity_id=doc_id,
        details={
            "registryNumber": row["registryNumber"],
            "from": previous,
            "to": payload.status.value,
        },
    )
    db.commit()

    updated = db.execute(
        """
        SELECT d.*, u.name AS userName
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id = ?
        """,
        (doc_id,),
    ).fetchone()
    return _doc_from_row(updated)


@router.get(
    "/{doc_id}/download",
    summary="Download a generated PDF document (owner or branch-authorized staff only)",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_document(
    doc_id: int,
    user: CurrentUser,
    db: DbConnection,
) -> FileResponse:
    row = _load_authorized_document(db, doc_id, user)
    file_path = Path(row["filePath"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")

    safe_reg = row["registryNumber"].replace("/", "_")
    filename = f"{safe_reg}_{row['docType'].lower()}.pdf"
    return FileResponse(file_path, media_type="application/pdf", filename=filename)


@router.get(
    "/{doc_id}/highlight",
    summary="Download a generated PDF with search terms visually highlighted (staff or owner)",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_highlighted_document(
    doc_id: int,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    user: CurrentUser,
    db: DbConnection,
) -> Response:
    row = _load_authorized_document(db, doc_id, user)
    file_path = Path(row["filePath"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")

    pdf_bytes = render_highlighted_pdf(file_path, q)
    safe_reg = row["registryNumber"].replace("/", "_")
    filename = f"{safe_reg}_{row['docType'].lower()}_highlighted.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/{doc_id}/highlight-preview",
    summary="Render a PNG preview of a PDF page with search terms highlighted",
    responses={200: {"content": {"image/png": {}}}},
)
def preview_highlighted_document(
    doc_id: int,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    user: CurrentUser,
    db: DbConnection,
    page: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    row = _load_authorized_document(db, doc_id, user)
    file_path = Path(row["filePath"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")

    png_bytes, rendered_page, match_count = render_highlighted_page_png(
        file_path, q, page_number=page
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "X-Highlighted-Page": str(rendered_page),
            "X-Highlight-Count": str(match_count),
        },
    )


_MAX_SIGNED_PDF_BYTES = 20 * 1024 * 1024


@router.post(
    "/{doc_id}/signed-upload",
    response_model=GeneratedDocumentPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a signed scan of a generated PDF and mark it SIGNED",
)
async def upload_signed_document(
    doc_id: int,
    user: CurrentUser,
    db: DbConnection,
    file: Annotated[UploadFile, File(description="Signed PDF scan")],
) -> GeneratedDocumentPublic:
    """Replace a document's file with an uploaded signed scan.

    The owner or branch-authorized staff may upload. The stored PDF becomes the
    canonical artifact for downloads, its digest is recomputed, the lifecycle
    status moves to ``SIGNED``, and the superseded digest is recorded in the
    audit trail so the generated original stays traceable.
    """
    row = _load_authorized_document(db, doc_id, user)
    if row["status"] == ContractStatus.SIGNED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documentul este deja marcat ca semnat.",
        )

    payload = await file.read()
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fișierul încărcat este gol.",
        )
    if len(payload) > _MAX_SIGNED_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Fișierul depășește limita de 20 MB.",
        )
    if not payload.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fișierul încărcat nu este un PDF valid.",
        )

    safe_reg = row["registryNumber"].replace("/", "_")
    signed_path = documents_dir() / (
        f"{safe_reg}_{document_slug(DocumentType(row['docType']))}"
        f"_u{int(row['userId'])}_signed.pdf"
    )
    signed_path.write_bytes(payload)

    previous_hash = row["sha256Hash"]
    previous_status = row["status"]
    new_hash = sha256_bytes(payload)

    db.execute(
        'UPDATE "GeneratedDocument" SET filePath = ?, sha256Hash = ?, status = ? WHERE id = ?',
        (
            str(signed_path),
            new_hash,
            ContractStatus.SIGNED.value,
            doc_id,
        ),
    )
    log_audit(
        db,
        actor_id=int(user["id"]),
        action="document.signed_uploaded",
        entity="GeneratedDocument",
        entity_id=doc_id,
        details={
            "registryNumber": row["registryNumber"],
            "from": previous_status,
            "to": ContractStatus.SIGNED.value,
            "previousSha256": previous_hash,
            "sha256": new_hash,
            "bytes": len(payload),
        },
    )
    db.commit()

    updated = db.execute(
        """
        SELECT d.*, u.name AS userName
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id = ?
        """,
        (doc_id,),
    ).fetchone()
    return _doc_from_row(updated)
