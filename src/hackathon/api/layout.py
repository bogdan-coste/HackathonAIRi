"""Document layout analysis, PDF conversion, and dynamic schema validation endpoints."""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import ValidationError

from .auth import CurrentUser, DbConnection, require_any_role
from .config import settings
from .database import utcnow
from .domain import Role, log_audit, user_has_role
from .reproduce_layout import (
    DOCUMENT_SUFFIXES,
    IMAGE_NAMES,
    PIPELINE_LOCK,
    _page_number,
    _to_pascal_case,
    build_dynamic_pydantic_model,
    convert_to_pdf,
    get_pipeline,
    save_page,
)
from .schemas import (
    LayoutAnalyzeResponse,
    LayoutPageSummary,
    LayoutValidationResponse,
)

router = APIRouter(prefix="/layout", tags=["layout"])

STAFF_ROLES = (
    Role.ADMIN,
    Role.RESPONSABIL_VOLUNTARI,
    Role.COORDONATOR_FILIALA,
)
StaffUser = Annotated[sqlite3.Row, Depends(require_any_role(*STAFF_ROLES))]

ALLOWED_ANALYZE_SUFFIXES = DOCUMENT_SUFFIXES | {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
_DOC_ID_RE = re.compile(r"^[a-f0-9]{32}$")

ImageKind = Literal["layout_order", "layout_boxes", "ocr_boxes"]
IMAGE_KIND_FILES: dict[ImageKind, str] = {
    "layout_order": "layout_order.png",
    "layout_boxes": "layout_boxes.png",
    "ocr_boxes": "ocr_boxes.png",
}


def _layout_root() -> Path:
    return settings.database_path.parent / "layout_output"


def _doc_dir(doc_id: str) -> Path:
    if not _DOC_ID_RE.fullmatch(doc_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    path = _layout_root() / doc_id
    if not path.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return path


def _load_meta(doc_dir: Path) -> dict[str, Any]:
    meta_path = doc_dir / "meta.json"
    if not meta_path.is_file():
        return {}
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def _authorize_document_access(
    doc_id: str,
    user: sqlite3.Row,
    db: sqlite3.Connection,
) -> Path:
    doc_dir = _doc_dir(doc_id)
    meta = _load_meta(doc_dir)
    is_owner = meta.get("owner_id") == user["id"]
    is_staff = any(user_has_role(db, user["id"], role) for role in STAFF_ROLES)
    if not (is_owner or is_staff):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this document.",
        )
    return doc_dir


def _page_dir(doc_dir: Path, page: int) -> Path:
    if page < 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Page not found.",
        )
    target = doc_dir / f"page_{page:03d}"
    if not target.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Page not found.",
        )
    return target


def _read_upload_bytes(upload: UploadFile, allowed_suffixes: set[str]) -> tuple[str, str, bytes]:
    filename = Path(upload.filename or "document").name
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed_suffixes:
        allowed = ", ".join(sorted(allowed_suffixes))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported file type '{suffix or 'none'}'. Allowed: {allowed}.",
        )

    data = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file is empty.",
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    return filename, suffix, data


@router.post(
    "/convert-to-pdf",
    summary="Convert a Word/ODT/RTF document to PDF",
    responses={200: {"content": {"application/pdf": {}}}},
)
def convert_document_to_pdf(
    user: StaffUser,
    db: DbConnection,
    file: Annotated[UploadFile, File(...)],
) -> Response:
    filename, suffix, data = _read_upload_bytes(file, DOCUMENT_SUFFIXES)
    stem = Path(filename).stem or "document"

    with tempfile.TemporaryDirectory(prefix="rospin-convert-") as tmp:
        tmp_dir = Path(tmp)
        source_path = tmp_dir / f"input{suffix}"
        source_path.write_bytes(data)
        try:
            pdf_path = convert_to_pdf(source_path, tmp_dir)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            ) from exc
        pdf_bytes = pdf_path.read_bytes()

    log_audit(
        db,
        actor_id=user["id"],
        action="layout.converted_to_pdf",
        entity="Document",
        entity_id=filename,
        details={"filename": filename, "sizeBytes": len(pdf_bytes)},
        commit=True,
    )
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("_") or "document"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_stem}.pdf"'},
    )


@router.post(
    "/analyze",
    response_model=LayoutAnalyzeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run layout detection, OCR, and Pydantic schema extraction on a document",
)
def analyze_layout(
    user: StaffUser,
    db: DbConnection,
    file: Annotated[UploadFile, File(...)],
) -> LayoutAnalyzeResponse:
    filename, suffix, data = _read_upload_bytes(file, ALLOWED_ANALYZE_SUFFIXES)

    doc_id = uuid.uuid4().hex
    output_dir = _layout_root() / doc_id
    output_dir.mkdir(parents=True, exist_ok=True)

    source_path = output_dir / f"source{suffix}"
    source_path.write_bytes(data)

    if suffix in DOCUMENT_SUFFIXES:
        try:
            source_path = convert_to_pdf(source_path, output_dir)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            ) from exc

    with PIPELINE_LOCK:
        pipeline = get_pipeline()
        results = pipeline.predict(str(source_path))

    if not results:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No pages were detected in the uploaded document.",
        )

    pages: list[LayoutPageSummary] = []
    for fallback, result in enumerate(results, start=1):
        page_number = _page_number(result, fallback)
        page_dir = output_dir / f"page_{page_number:03d}"
        save_page(result, page_dir)

        fields_path = page_dir / "fields.json"
        fields_schema = (
            json.loads(fields_path.read_text(encoding="utf-8"))
            if fields_path.is_file()
            else None
        )
        blocks = result.get("parsing_res_list", []) if hasattr(result, "get") else []
        available_images = {
            kind: f"/layout/{doc_id}/pages/{page_number}/image/{kind}"
            for kind, img_name in IMAGE_KIND_FILES.items()
            if (page_dir / img_name).is_file()
        }
        pages.append(
            LayoutPageSummary(
                page=page_number,
                blocks_count=len(blocks),
                fields_schema=fields_schema,
                layout_url=f"/layout/{doc_id}/pages/{page_number}/layout",
                markdown_url=f"/layout/{doc_id}/pages/{page_number}/markdown",
                schema_url=f"/layout/{doc_id}/pages/{page_number}/schema",
                validate_url=f"/layout/{doc_id}/pages/{page_number}/validate",
                images=available_images,
            )
        )

    meta = {
        "document_id": doc_id,
        "owner_id": user["id"],
        "filename": filename,
        "pages_count": len(pages),
        "created_at": utcnow().isoformat(),
    }
    (output_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    log_audit(
        db,
        actor_id=user["id"],
        action="layout.analyzed",
        entity="LayoutDocument",
        entity_id=doc_id,
        details={"filename": filename, "pagesCount": len(pages)},
        commit=True,
    )

    return LayoutAnalyzeResponse(
        document_id=doc_id,
        filename=filename,
        pages_count=len(pages),
        pages=pages,
    )


@router.get(
    "/{doc_id}/pages/{page}/schema",
    summary="Get the dynamically extracted Pydantic JSON Schema for a page",
)
def get_page_schema(
    doc_id: str,
    page: int,
    user: CurrentUser,
    db: DbConnection,
) -> dict[str, Any]:
    doc_dir = _authorize_document_access(doc_id, user, db)
    page_dir = _page_dir(doc_dir, page)

    fields_path = page_dir / "fields.json"
    if fields_path.is_file():
        return json.loads(fields_path.read_text(encoding="utf-8"))

    layout_path = page_dir / "layout.json"
    if not layout_path.is_file():
        raise HTTPException(status_code=404, detail="Schema not found.")

    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    if not isinstance(layout, dict):
        raise HTTPException(status_code=404, detail="Schema not available for this page.")

    model = build_dynamic_pydantic_model(layout, model_name=f"{_to_pascal_case(doc_id)}Form")
    return model.model_json_schema()


@router.post(
    "/{doc_id}/pages/{page}/validate",
    response_model=LayoutValidationResponse,
    summary="Validate submitted form data against the page's dynamic Pydantic model",
)
def validate_page_form(
    doc_id: str,
    page: int,
    payload: dict[str, Any],
    user: CurrentUser,
    db: DbConnection,
) -> LayoutValidationResponse:
    doc_dir = _authorize_document_access(doc_id, user, db)
    page_dir = _page_dir(doc_dir, page)

    layout_path = page_dir / "layout.json"
    if not layout_path.is_file():
        raise HTTPException(status_code=404, detail="Layout not found.")

    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    if not isinstance(layout, dict):
        raise HTTPException(status_code=422, detail="Layout format cannot build a form schema.")

    meta = _load_meta(doc_dir)
    stem = Path(str(meta.get("filename") or doc_id)).stem
    dynamic_model = build_dynamic_pydantic_model(
        layout,
        model_name=f"{_to_pascal_case(stem)}Form",
    )

    try:
        validated = dynamic_model.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.errors(),
        ) from exc

    return LayoutValidationResponse(valid=True, data=validated.model_dump())


@router.get(
    "/{doc_id}/pages/{page}/layout",
    summary="Get raw layout.json for a page",
)
def get_page_layout(
    doc_id: str,
    page: int,
    user: CurrentUser,
    db: DbConnection,
) -> Any:
    doc_dir = _authorize_document_access(doc_id, user, db)
    page_dir = _page_dir(doc_dir, page)

    layout_path = page_dir / "layout.json"
    if not layout_path.is_file():
        raise HTTPException(status_code=404, detail="Layout JSON not found.")
    return json.loads(layout_path.read_text(encoding="utf-8"))


@router.get(
    "/{doc_id}/pages/{page}/markdown",
    response_class=PlainTextResponse,
    summary="Get reconstructed Markdown for a page",
)
def get_page_markdown(
    doc_id: str,
    page: int,
    user: CurrentUser,
    db: DbConnection,
) -> PlainTextResponse:
    doc_dir = _authorize_document_access(doc_id, user, db)
    page_dir = _page_dir(doc_dir, page)

    md_path = page_dir / "document.md"
    if not md_path.is_file():
        raise HTTPException(status_code=404, detail="Markdown not found.")
    return PlainTextResponse(
        content=md_path.read_text(encoding="utf-8"),
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/{doc_id}/pages/{page}/image/{kind}",
    summary="Get annotated layout or OCR highlight image for a page",
    responses={200: {"content": {"image/png": {}}}},
)
def get_page_image(
    doc_id: str,
    page: int,
    kind: ImageKind,
    user: CurrentUser,
    db: DbConnection,
) -> FileResponse:
    doc_dir = _authorize_document_access(doc_id, user, db)
    page_dir = _page_dir(doc_dir, page)

    filename = IMAGE_KIND_FILES[kind]
    if filename not in IMAGE_NAMES.values():  # defensive consistency check
        raise HTTPException(status_code=404, detail="Image kind not found.")

    image_path = page_dir / filename
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Annotated image not found.")
    return FileResponse(image_path, media_type="image/png")
