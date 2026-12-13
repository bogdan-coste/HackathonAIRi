"""PDF template listing, download, and admin replacement uploads."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from ...core.database import utcnow
from ...core.deps import (
    CurrentUser,
    DbConnection,
)
from ...models.domain import (
    DocumentType,
    log_audit,
)
from ...models.schemas import (
    DocumentTemplatePublic,
)
from ...services.pdf_decompose import (
    decompose_pdf,
    is_digital_pdf,
    render_decomposition,
    write_layout_sidecar,
)
from ...services.pdf_templates import (
    TEMPLATE_SPEC_MAP,
    ensure_default_templates,
    layouts_dir,
    refresh_layout_manifest,
    sha256_bytes,
    templates_dir,
)
from .common import (
    AdminUser,
)

router = APIRouter()

MAX_TEMPLATE_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


def _template_from_row(row: sqlite3.Row) -> DocumentTemplatePublic:
    return DocumentTemplatePublic(
        id=int(row["id"]),
        docType=DocumentType(row["docType"]),
        version=int(row["version"]),
        title=row["title"],
        description=row["description"],
        sha256Hash=row["sha256Hash"],
        isCustomUpload=bool(row["isCustomUpload"]),
        isActive=bool(row["isActive"]),
        uploadedBy=row["uploadedBy"],
        createdAt=datetime.fromisoformat(row["createdAt"]),
        downloadUrl=f"/documents/templates/{row['id']}/download",
    )


@router.get(
    "/templates",
    response_model=list[DocumentTemplatePublic],
    summary="List document templates (active by default, or full version history)",
)
def list_templates(
    _user: CurrentUser,
    db: DbConnection,
    include_history: bool = Query(default=False),
) -> list[DocumentTemplatePublic]:
    ensure_default_templates(db, seed_missing=False)
    if include_history:
        rows = db.execute(
            'SELECT * FROM "DocumentTemplate" ORDER BY docType, version DESC'
        ).fetchall()
    else:
        rows = db.execute(
            'SELECT * FROM "DocumentTemplate" WHERE isActive = 1 ORDER BY id'
        ).fetchall()
    return [_template_from_row(row) for row in rows]


@router.get(
    "/templates/{template_id}/download",
    summary="Download/preview a template PDF",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_template(
    template_id: int,
    _user: CurrentUser,
    db: DbConnection,
) -> FileResponse:
    row = db.execute(
        'SELECT * FROM "DocumentTemplate" WHERE id = ?',
        (template_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Template not found.")

    file_path = Path(row["filePath"])
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Template PDF file is missing.")

    filename = f"template_{row['docType'].lower()}_v{row['version']}.pdf"
    return FileResponse(file_path, media_type="application/pdf", filename=filename)


@router.post(
    "/templates/{doc_type}/upload",
    response_model=DocumentTemplatePublic,
    status_code=status.HTTP_201_CREATED,
    summary=(
        "Upload a new PDF layout (stored as a blank, text-free rebuild) to "
        "substitute the active template (ADMIN only)"
    ),
)
def upload_template_pdf(
    doc_type: DocumentType,
    admin: AdminUser,
    db: DbConnection,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
) -> DocumentTemplatePublic:
    filename = Path(file.filename or "template.pdf").name
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only PDF (.pdf) files can be uploaded as document templates.",
        )

    pdf_bytes = file.file.read(MAX_TEMPLATE_PDF_BYTES + 1)
    if not pdf_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded PDF is empty.",
        )
    if len(pdf_bytes) > MAX_TEMPLATE_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Template PDF exceeds 25 MB limit.",
        )
    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="File content is not a valid PDF document.",
        )

    spec = TEMPLATE_SPEC_MAP[doc_type]
    now = utcnow().isoformat()
    source_digest = sha256_bytes(pdf_bytes)

    row_max = db.execute(
        'SELECT COALESCE(MAX(version), 0) AS max_ver FROM "DocumentTemplate" WHERE docType = ?',
        (doc_type.value,),
    ).fetchone()
    next_version = int(row_max["max_ver"]) + 1

    target_path = templates_dir() / f"{spec.slug}_v{next_version}.pdf"
    target_path.write_bytes(pdf_bytes)

    # A scan or image-only export has no spans to blank, so it would bake the
    # sample values into the stored template. Reject it with a clear message.
    if not is_digital_pdf(target_path, min_chars=1):
        target_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "The uploaded PDF has no usable text layer. Upload a digital "
                "PDF (not a scan or image-only export) so the template can be "
                "reduced to a blank layout."
            ),
        )

    # Reduce the upload to its layout before storing it: decompose the PDF,
    # drop value-like text spans, and keep the rebuilt blank form as template.
    # Images are included so logos/borders survive the rebuild.
    try:
        layout_document = decompose_pdf(target_path, include_images=True)
        blank_bytes = render_decomposition(layout_document, blank=True)
        if not blank_bytes:
            raise ValueError("the blank rebuild produced an empty PDF")
        target_path.write_bytes(blank_bytes)
        # ``min_chars=1`` keeps small text layers (e.g. one-heading forms).
        layout_path = write_layout_sidecar(
            target_path, min_chars=1, output_dir=layouts_dir()
        )
    except (RuntimeError, ValueError, OSError) as exc:
        target_path.unlink(missing_ok=True)
        target_path.with_suffix(".layout.json").unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Template PDF could not be reduced to a blank layout: {exc}",
        ) from exc

    digest = sha256_bytes(blank_bytes)
    text_span_count = sum(
        len(page.get("text") or [])
        for page in layout_document.get("pages") or []
        if isinstance(page, dict)
    )

    try:
        db.execute(
            'UPDATE "DocumentTemplate" SET isActive = 0 WHERE docType = ? AND isActive = 1',
            (doc_type.value,),
        )
        cursor = db.execute(
            """
            INSERT INTO "DocumentTemplate" (
                docType, version, title, description, filePath,
                sha256Hash, isCustomUpload, isActive, uploadedBy, createdAt
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
            """,
            (
                doc_type.value,
                next_version,
                (title or "").strip() or spec.title,
                (description or "").strip() or spec.description,
                str(target_path),
                digest,
                admin["id"],
                now,
            ),
        )
        template_id = int(cursor.lastrowid or 0)
        log_audit(
            db,
            actor_id=admin["id"],
            action="template.uploaded",
            entity="DocumentTemplate",
            entity_id=template_id,
            details={
                "docType": doc_type.value,
                "version": next_version,
                "filename": filename,
                "sha256": digest,
                "sourceSha256": source_digest,
                "blanked": True,
                "textSpans": text_span_count,
                "layoutExtracted": layout_path is not None,
            },
        )
        db.commit()
        try:
            refresh_layout_manifest(db)
        except OSError:
            pass
    except Exception:
        db.rollback()
        target_path.unlink(missing_ok=True)
        if layout_path is not None:
            layout_path.unlink(missing_ok=True)
        raise

    created = db.execute(
        'SELECT * FROM "DocumentTemplate" WHERE id = ?',
        (template_id,),
    ).fetchone()
    return _template_from_row(created)
