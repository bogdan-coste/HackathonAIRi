"""Document templates, user-filled PDF generation, registry, hours, and consent API."""

from __future__ import annotations

import csv
import html
import io
import re
import secrets
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from . import security, validation
from .auth import (
    CurrentUser,
    DbConnection,
    require_any_role,
    require_role,
    user_from_row,
)
from .database import utcnow
from .domain import (
    ContractStatus,
    DocumentType,
    Role,
    list_user_roles,
    log_audit,
    user_has_role,
)
from .pdf_engine import (
    TEMPLATE_SPEC_MAP,
    backfill_search_index,
    documents_dir,
    ensure_default_templates,
    extract_pdf_text,
    index_generated_document,
    render_bundled_standard_pdf,
    render_custom_template_pdf,
    render_highlighted_page_png,
    render_highlighted_pdf,
    sha256_bytes,
    templates_dir,
)
from .schemas import (
    DemoUserPublic,
    DocumentSearchResult,
    DocumentStatusUpdate,
    DocumentTemplatePublic,
    GeneratedDocumentPublic,
    GenerateDocumentRequest,
    OnboardingLinkPublic,
    OnboardingLinkRequest,
    ParentalConsentPublic,
    ParentalConsentRequest,
    PolicySettingPublic,
    PolicySettingUpdate,
    StaffCreateVolunteerRequest,
    UserPublic,
    UserRolePublic,
    VolunteerHoursPublic,
    VolunteerHoursRequest,
    VolunteerHoursSummary,
)

router = APIRouter(prefix="/documents", tags=["documents"])

STAFF_ROLES = (
    Role.ADMIN,
    Role.RESPONSABIL_VOLUNTARI,
    Role.COORDONATOR_FILIALA,
)
AdminUser = Annotated[sqlite3.Row, Depends(require_role(Role.ADMIN))]
StaffUser = Annotated[sqlite3.Row, Depends(require_any_role(*STAFF_ROLES))]

MAX_TEMPLATE_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


def _is_staff(db: sqlite3.Connection, user_id: int) -> bool:
    return any(user_has_role(db, user_id, role) for role in STAFF_ROLES)


def _staff_allowed_branches(db: sqlite3.Connection, user_id: int) -> set[str] | None:
    """Return ``None`` if the staff user has all-branches access, or the set of allowed branches.

    Returns an empty set if the user holds no staff roles.
    """
    roles = list_user_roles(db, user_id)
    staff_entries = [r for r in roles if r["role"] in {sr.value for sr in STAFF_ROLES}]
    if not staff_entries:
        return set()
    if any(r["branch"] is None for r in staff_entries):
        return None
    return {str(r["branch"]) for r in staff_entries if r["branch"]}


def _can_staff_access_branch(
    db: sqlite3.Connection,
    staff_user_id: int,
    target_branch: str | None,
) -> bool:
    allowed = _staff_allowed_branches(db, staff_user_id)
    if allowed is None:
        return True
    if not allowed:
        return False
    return bool(target_branch and target_branch in allowed)


def _require_staff_branch_access(
    db: sqlite3.Connection,
    staff_user_id: int,
    target_branch: str | None,
) -> None:
    if not _can_staff_access_branch(db, staff_user_id, target_branch):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nu aveți permisiuni pentru voluntarii din această filială.",
        )


def _policy_int(db: sqlite3.Connection, key: str, default: int) -> int:
    row = db.execute(
        'SELECT value FROM "PolicySetting" WHERE key = ?',
        (key,),
    ).fetchone()
    if row is None:
        return default
    try:
        return int(row["value"])
    except ValueError:
        return default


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


def _doc_from_row(row: sqlite3.Row) -> GeneratedDocumentPublic:
    return GeneratedDocumentPublic(
        id=int(row["id"]),
        userId=int(row["userId"]),
        userName=row["userName"],
        templateId=int(row["templateId"]),
        templateVersion=int(row["templateVersion"]),
        docType=DocumentType(row["docType"]),
        registryYear=int(row["registryYear"]),
        registrySequence=int(row["registrySequence"]),
        registryNumber=row["registryNumber"],
        contractDocumentId=row["contractDocumentId"],
        sha256Hash=row["sha256Hash"],
        status=ContractStatus(row["status"]),
        createdBy=row["createdBy"],
        createdAt=datetime.fromisoformat(row["createdAt"]),
        downloadUrl=f"/documents/{row['id']}/download",
    )


def _allocate_registry_number(db: sqlite3.Connection, year: int) -> tuple[int, str]:
    """Atomically increment RegistryCounter inside the active transaction."""
    row = db.execute(
        """
        INSERT INTO "RegistryCounter" (year, lastNumber)
        VALUES (?, 1)
        ON CONFLICT(year) DO UPDATE SET lastNumber = lastNumber + 1
        RETURNING lastNumber
        """,
        (year,),
    ).fetchone()
    seq = int(row["lastNumber"])
    return seq, f"{year}/{seq:03d}"


def _enforce_minor_policy(db: sqlite3.Connection, target_user: sqlite3.Row) -> dict[str, Any] | None:
    """Enforce DB-driven min age and parental consent rules; return consent row if any."""
    consent_row = db.execute(
        'SELECT * FROM "ParentalConsent" WHERE userId = ?',
        (target_user["id"],),
    ).fetchone()
    consent_dict = dict(consent_row) if consent_row is not None else None

    raw_birth = target_user["birthDate"]
    if not raw_birth:
        return consent_dict

    birth_date = date.fromisoformat(raw_birth)
    age = validation.age_on(birth_date)
    min_age = _policy_int(db, "min_volunteer_age", 14)
    consent_under = _policy_int(db, "parental_consent_under_age", 18)

    if age < min_age:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Voluntarul trebuie să aibă cel puțin {min_age} ani.",
        )

    if age < consent_under and (
        consent_dict is None or not bool(consent_dict["consentGiven"])
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Voluntarul are {age} ani (sub pragul de {consent_under} ani). "
                "Generarea documentului este blocată până la înregistrarea acordului părintelui."
            ),
        )
    return consent_dict


def _build_fill_context(
    db: sqlite3.Connection,
    target_user: sqlite3.Row,
    *,
    doc_type: DocumentType,
    registry_number: str,
    issue_date: str,
    template_version: int,
    parent: dict[str, Any] | None,
    contract_row: sqlite3.Row | None,
    payload: GenerateDocumentRequest,
) -> dict[str, Any]:
    hours_rows = db.execute(
        'SELECT * FROM "VolunteerHours" WHERE userId = ? ORDER BY activityDate, id',
        (target_user["id"],),
    ).fetchall()
    hours_entries = [dict(r) for r in hours_rows]
    total_hours = round(sum(float(r["hours"]) for r in hours_entries), 2)

    if contract_row is not None:
        contract_number = contract_row["registryNumber"]
        contract_date = contract_row["createdAt"][:10]
    elif doc_type in {DocumentType.CERTIFICAT, DocumentType.RAPORT_ACTIVITATE}:
        contract_number = "—"
        contract_date = "—"
    else:
        contract_number = registry_number
        contract_date = issue_date

    period_start = (
        hours_entries[0]["activityDate"]
        if hours_entries
        else contract_date
    )
    period_end = (
        hours_entries[-1]["activityDate"]
        if hours_entries
        else issue_date
    )

    return {
        "registry_number": registry_number,
        "issue_date": issue_date,
        "template_version": template_version,
        "contract_number": contract_number,
        "contract_date": contract_date,
        "period_start": period_start,
        "period_end": period_end,
        "coordinator_name": payload.coordinatorName or "Coordonator Voluntari ROSPIN",
        "termination_notice_days": _policy_int(db, "termination_notice_days", 15),
        "volunteer": {
            "name": target_user["name"],
            "cnp": target_user["cnp"],
            "id_document": f"{target_user['id_document_series']} {target_user['id_document_number']}",
            "address": target_user["address"],
            "birthDate": target_user["birthDate"],
            "email": target_user["email"],
            "phone": target_user["phone"],
            "branch": target_user["branch"],
            "is_minor": bool(target_user["is_minor"]),
        },
        "parent": parent if (parent and parent.get("consentGiven")) else None,
        "activities_summary": payload.activitiesSummary,
        "competencies": payload.competencies,
        "health_requirements": "Apt din punct de vedere medical pentru activități educaționale și organizatorice.",
        "total_hours": int(total_hours) if total_hours.is_integer() else total_hours,
        "hours_entries": hours_entries,
    }


def _unique_username_for_volunteer(db: sqlite3.Connection, email: str, full_name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "", email.split("@")[0].lower())
    if len(base) < 3:
        base = re.sub(r"[^A-Za-z0-9]", "", full_name.lower())[:20] or "voluntar"
    base = base[:24]
    candidate = base
    suffix = 1
    while db.execute('SELECT 1 FROM "User" WHERE username = ?', (candidate,)).fetchone():
        candidate = f"{base}{suffix}"
        suffix += 1
    return candidate


def _insert_volunteer_record(
    db: sqlite3.Connection,
    payload: StaffCreateVolunteerRequest,
    *,
    actor_id: int | None,
    branch_override: str | None = None,
    audit_action: str = "volunteer.created",
) -> UserPublic:
    unique_checks = (
        ("email", 'SELECT 1 FROM "User" WHERE email = ?', payload.email),
        ("phone", 'SELECT 1 FROM "User" WHERE phone = ?', payload.phone),
        ("cnp", 'SELECT 1 FROM "User" WHERE cnp = ?', payload.cnp),
    )
    for field, query, value in unique_checks:
        if db.execute(query, (value,)).fetchone():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"field": field, "message": f"'{field}' is already registered."},
            )
    doc_exists = db.execute(
        'SELECT 1 FROM "User" WHERE id_document_series = ? AND id_document_number = ?',
        (payload.id_document_series, payload.id_document_number),
    ).fetchone()
    if doc_exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"field": "id_document", "message": "Identity document already registered."},
        )

    username = _unique_username_for_volunteer(db, payload.email, payload.full_name)
    branch_val = branch_override or (payload.branch.value if payload.branch else None)
    now = utcnow().isoformat()

    cursor = db.execute(
        """
        INSERT INTO "User" (
            email, name, birthDate, branch, createdAt,
            username, phone, password_hash, cnp,
            id_document_series, id_document_number, address, is_minor
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload.email,
            payload.full_name,
            payload.date_of_birth.isoformat(),
            branch_val,
            now,
            username,
            payload.phone,
            security.hash_password(secrets.token_urlsafe(16)),
            payload.cnp,
            payload.id_document_series,
            payload.id_document_number,
            payload.address,
            int(validation.is_minor(payload.date_of_birth)),
        ),
    )
    user_id = int(cursor.lastrowid or 0)
    db.execute(
        'INSERT OR IGNORE INTO "UserRole" (userId, role, branch) VALUES (?, ?, ?)',
        (user_id, Role.VOLUNTAR.value, branch_val or ""),
    )
    if (payload.parent_name or "").strip():
        db.execute(
            """
            INSERT INTO "ParentalConsent" (
                userId, parentName, parentCnp, parentContact,
                consentGiven, consentAt, recordedBy
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                (payload.parent_name or "").strip(),
                (payload.parent_cnp or "").strip(),
                (payload.parent_contact or "").strip(),
                int(payload.parent_consent_given),
                now if payload.parent_consent_given else None,
                actor_id,
            ),
        )
    log_audit(
        db,
        actor_id=actor_id,
        action=audit_action,
        entity="User",
        entity_id=user_id,
        details={"email": payload.email, "branch": branch_val},
    )
    db.commit()
    row = db.execute('SELECT * FROM "User" WHERE id = ?', (user_id,)).fetchone()
    return user_from_row(db, row)


@router.get(
    "/volunteers",
    response_model=list[DemoUserPublic],
    summary="List/search volunteers with pagination (branch-scoped for coordinators)",
)
def list_volunteers_for_staff(
    staff: StaffUser,
    db: DbConnection,
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DemoUserPublic]:
    allowed_branches = _staff_allowed_branches(db, int(staff["id"]))
    clauses: list[str] = []
    params: list[Any] = []

    if allowed_branches is not None:
        placeholders = ", ".join("?" for _ in allowed_branches)
        clauses.append(f"branch IN ({placeholders})")
        params.extend(sorted(allowed_branches))

    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(name) LIKE ? OR LOWER(email) LIKE ? OR LOWER(username) LIKE ? OR LOWER(COALESCE(branch, '')) LIKE ?)"
        )
        params.extend([like, like, like, like])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.extend([limit, offset])
    rows = db.execute(
        f'SELECT * FROM "User" {where} ORDER BY name, id LIMIT ? OFFSET ?',
        params,
    ).fetchall()
    return [
        DemoUserPublic(
            id=int(row["id"]),
            email=row["email"],
            name=row["name"],
            username=row["username"],
            branch=row["branch"] or None,
            roles=[
                UserRolePublic(**role)
                for role in list_user_roles(db, int(row["id"]))
            ],
            is_minor=bool(row["is_minor"]),
        )
        for row in rows
    ]


@router.get(
    "/coordinators",
    response_model=list[DemoUserPublic],
    summary="List/search coordinators (COORDONATOR_FILIALA, RESPONSABIL_VOLUNTARI, ADMIN) with pagination",
)
def list_coordinators_for_staff(
    _staff: StaffUser,
    db: DbConnection,
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DemoUserPublic]:
    role_values = [r.value for r in STAFF_ROLES]
    role_placeholders = ", ".join("?" for _ in role_values)
    clauses: list[str] = [f'ur.role IN ({role_placeholders})']
    params: list[Any] = list(role_values)

    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(u.name) LIKE ? OR LOWER(u.email) LIKE ? OR LOWER(u.username) LIKE ? OR LOWER(COALESCE(u.branch, '')) LIKE ?)"
        )
        params.extend([like, like, like, like])

    where = " AND ".join(clauses)
    params.extend([limit, offset])
    rows = db.execute(
        f"""
        SELECT DISTINCT u.*
        FROM "User" u
        JOIN "UserRole" ur ON ur.userId = u.id
        WHERE {where}
        ORDER BY u.name, u.id
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()
    return [
        DemoUserPublic(
            id=int(row["id"]),
            email=row["email"],
            name=row["name"],
            username=row["username"],
            branch=row["branch"] or None,
            roles=[
                UserRolePublic(**role)
                for role in list_user_roles(db, int(row["id"]))
            ],
            is_minor=bool(row["is_minor"]),
        )
        for row in rows
    ]


@router.get(
    "/volunteers/{user_id}",
    response_model=UserPublic,
    summary="Get volunteer profile (PII masked unless viewer is owner or authorized staff)",
)
def get_volunteer_profile(
    user_id: int,
    user: CurrentUser,
    db: DbConnection,
) -> UserPublic:
    row = db.execute('SELECT * FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Volunteer not found.")
    is_owner = int(user["id"]) == user_id
    can_see_pii = is_owner or _can_staff_access_branch(db, int(user["id"]), row["branch"])
    return user_from_row(db, row, mask_pii=not can_see_pii)


@router.post(
    "/volunteers",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Add a new volunteer ('Fișa voluntarului') by staff",
)
def create_volunteer_by_staff(
    payload: StaffCreateVolunteerRequest,
    staff: StaffUser,
    db: DbConnection,
) -> UserPublic:
    allowed = _staff_allowed_branches(db, int(staff["id"]))
    target_branch = payload.branch.value if payload.branch else None
    if allowed is not None:
        if target_branch is None and len(allowed) == 1:
            target_branch = next(iter(allowed))
        _require_staff_branch_access(db, int(staff["id"]), target_branch)

    return _insert_volunteer_record(
        db,
        payload,
        actor_id=int(staff["id"]),
        branch_override=target_branch,
        audit_action="volunteer.created",
    )


@router.post(
    "/onboarding-links",
    response_model=OnboardingLinkPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a unique self-onboarding link for 'Fișa voluntarului' (staff only)",
)
def create_onboarding_link(
    payload: OnboardingLinkRequest,
    staff: StaffUser,
    db: DbConnection,
) -> OnboardingLinkPublic:
    allowed = _staff_allowed_branches(db, int(staff["id"]))
    branch_val = payload.branch.value if payload.branch else None
    if allowed is not None:
        if branch_val is None and len(allowed) == 1:
            branch_val = next(iter(allowed))
        _require_staff_branch_access(db, int(staff["id"]), branch_val)

    token = secrets.token_urlsafe(18)
    now = utcnow()
    db.execute(
        """
        INSERT INTO "VolunteerOnboardingToken" (token, branch, createdBy, createdAt)
        VALUES (?, ?, ?, ?)
        """,
        (token, branch_val, staff["id"], now.isoformat()),
    )
    log_audit(
        db,
        actor_id=int(staff["id"]),
        action="volunteer.onboarding_link_created",
        entity="VolunteerOnboardingToken",
        entity_id=token[:12],
        details={"branch": branch_val},
    )
    db.commit()
    return OnboardingLinkPublic(
        token=token,
        branch=payload.branch if payload.branch else (branch_val or None),  # type: ignore[arg-type]
        createdAt=now,
        used=False,
    )


@router.post(
    "/onboarding/{token}",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Submit 'Fișa voluntarului' via a unique onboarding link",
)
def submit_onboarding_form(
    token: str,
    payload: StaffCreateVolunteerRequest,
    db: DbConnection,
) -> UserPublic:
    row = db.execute(
        'SELECT * FROM "VolunteerOnboardingToken" WHERE token = ?',
        (token,),
    ).fetchone()
    if row is None or row["usedAt"] is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Link-ul de înscriere este invalid sau a fost deja folosit.",
        )

    created = _insert_volunteer_record(
        db,
        payload,
        actor_id=None,
        branch_override=row["branch"] or (payload.branch.value if payload.branch else None),
        audit_action="volunteer.onboarded_via_link",
    )
    db.execute(
        'UPDATE "VolunteerOnboardingToken" SET usedBy = ?, usedAt = ? WHERE id = ?',
        (created.id, utcnow().isoformat(), row["id"]),
    )
    db.commit()
    return created


# ---------------------------------------------------------------------------
# Template management (Admin can upload a replacement PDF layout)
# ---------------------------------------------------------------------------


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
    ensure_default_templates(db)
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
    summary="Upload a new PDF layout to substitute the active template (ADMIN only)",
)
def upload_template_pdf(
    doc_type: DocumentType,
    admin: AdminUser,
    db: DbConnection,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
) -> DocumentTemplatePublic:
    ensure_default_templates(db)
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
    digest = sha256_bytes(pdf_bytes)

    row_max = db.execute(
        'SELECT COALESCE(MAX(version), 0) AS max_ver FROM "DocumentTemplate" WHERE docType = ?',
        (doc_type.value,),
    ).fetchone()
    next_version = int(row_max["max_ver"]) + 1

    target_path = templates_dir() / f"{doc_type.value.lower()}_v{next_version}.pdf"
    target_path.write_bytes(pdf_bytes)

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
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        target_path.unlink(missing_ok=True)
        raise

    created = db.execute(
        'SELECT * FROM "DocumentTemplate" WHERE id = ?',
        (template_id,),
    ).fetchone()
    return _template_from_row(created)


# ---------------------------------------------------------------------------
# Document generation (fills active template with user data) & download
# ---------------------------------------------------------------------------


@router.post(
    "/generate",
    response_model=list[GeneratedDocumentPublic],
    status_code=status.HTTP_201_CREATED,
    summary="Generate filled PDF document(s) with user data and registry number (staff only)",
)
def generate_documents(
    payload: GenerateDocumentRequest,
    staff: StaffUser,
    db: DbConnection,
) -> list[GeneratedDocumentPublic]:
    ensure_default_templates(db)

    target_user_id = payload.userId if payload.userId is not None else int(staff["id"])
    target_user = db.execute(
        'SELECT * FROM "User" WHERE id = ?',
        (target_user_id,),
    ).fetchone()
    if target_user is None:
        raise HTTPException(status_code=404, detail="Target user not found.")

    if target_user_id != int(staff["id"]):
        _require_staff_branch_access(db, int(staff["id"]), target_user["branch"])

    parent_consent = _enforce_minor_policy(db, target_user)

    latest_contract = db.execute(
        """
        SELECT * FROM "GeneratedDocument"
        WHERE userId = ? AND docType = 'CONTRACT'
        ORDER BY id DESC LIMIT 1
        """,
        (target_user_id,),
    ).fetchone()

    # Guard against accidental duplicate active contracts
    if (
        payload.docType == DocumentType.CONTRACT
        and not payload.allowDuplicate
        and latest_contract is not None
        and latest_contract["status"] != ContractStatus.ENDED.value
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Voluntarul are deja un contract activ ({latest_contract['registryNumber']}, "
                f"status {latest_contract['status']}). Marchează-l ca ENDED sau bifează "
                "'Permite duplicat' pentru a genera un contract nou."
            ),
        )

    # Guard certificates: require an existing contract and logged hours (> 0)
    if payload.docType == DocumentType.CERTIFICAT:
        if latest_contract is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Voluntarul nu are încă un contract de voluntariat generat. Generează contractul înainte de certificat.",
            )
        hrs_row = db.execute(
            'SELECT COALESCE(SUM(hours), 0) AS total FROM "VolunteerHours" WHERE userId = ?',
            (target_user_id,),
        ).fetchone()
        if float(hrs_row["total"]) <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Voluntarul are 0 ore înregistrate. Adaugă cel puțin o activitate înainte de generarea certificatului.",
            )

    bundle_types: list[DocumentType] = [payload.docType]
    if payload.includeAnnexes:
        if payload.docType == DocumentType.CONTRACT:
            bundle_types.extend(
                [DocumentType.FISA_VOLUNTARIAT, DocumentType.FISA_PROTECTIE]
            )
        elif payload.docType == DocumentType.CERTIFICAT:
            bundle_types.append(DocumentType.RAPORT_ACTIVITATE)

    now = utcnow()
    issue_date = now.date().isoformat()
    year = now.year
    written_files: list[Path] = []

    try:
        db.execute("BEGIN IMMEDIATE")
        primary_type = payload.docType
        tpl = db.execute(
            'SELECT * FROM "DocumentTemplate" WHERE docType = ? AND isActive = 1 LIMIT 1',
            (primary_type.value,),
        ).fetchone()
        if tpl is None:
            raise HTTPException(
                status_code=500,
                detail=f"No active template found for {primary_type.value}.",
            )

        seq, reg_no = _allocate_registry_number(db, year)
        ctx = _build_fill_context(
            db,
            target_user,
            doc_type=primary_type,
            registry_number=reg_no,
            issue_date=issue_date,
            template_version=int(tpl["version"]),
            parent=parent_consent,
            contract_row=latest_contract,
            payload=payload,
        )

        extra_index_text = ""
        if bool(tpl["isCustomUpload"]):
            custom_path = Path(tpl["filePath"])
            extra_index_text = extract_pdf_text(custom_path)
            pdf_bytes = render_custom_template_pdf(custom_path, primary_type, ctx)
        else:
            pdf_bytes = render_bundled_standard_pdf(bundle_types, ctx)

        digest = sha256_bytes(pdf_bytes)
        safe_reg = reg_no.replace("/", "_")
        out_path = documents_dir() / f"{safe_reg}_{primary_type.value.lower()}_u{target_user_id}.pdf"
        out_path.write_bytes(pdf_bytes)
        written_files.append(out_path)

        contract_doc_id = (
            int(latest_contract["id"])
            if (latest_contract is not None and primary_type != DocumentType.CONTRACT)
            else None
        )

        cursor = db.execute(
            """
            INSERT INTO "GeneratedDocument" (
                userId, templateId, templateVersion, docType,
                registryYear, registrySequence, registryNumber,
                contractDocumentId, filePath, sha256Hash,
                status, createdBy, createdAt
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'GENERATED', ?, ?)
            """,
            (
                target_user_id,
                tpl["id"],
                tpl["version"],
                primary_type.value,
                year,
                seq,
                reg_no,
                contract_doc_id,
                str(out_path),
                digest,
                staff["id"],
                now.isoformat(),
            ),
        )
        doc_id = int(cursor.lastrowid or 0)

        index_generated_document(
            db,
            document_id=doc_id,
            registry_number=reg_no,
            doc_type=primary_type.value,
            volunteer_name=target_user["name"],
            branch=target_user["branch"],
            pdf_source=pdf_bytes,
            extra_text=extra_index_text,
        )

        log_audit(
            db,
            actor_id=staff["id"],
            action="document.generated",
            entity="GeneratedDocument",
            entity_id=doc_id,
            details={
                "userId": target_user_id,
                "docType": primary_type.value,
                "includedSections": [dt.value for dt in bundle_types],
                "registryNumber": reg_no,
                "templateId": int(tpl["id"]),
                "templateVersion": int(tpl["version"]),
                "isCustomTemplate": bool(tpl["isCustomUpload"]),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        for path in written_files:
            path.unlink(missing_ok=True)
        raise

    row = db.execute(
        """
        SELECT d.*, u.name AS userName
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id = ?
        """,
        (doc_id,),
    ).fetchone()
    return [_doc_from_row(row)]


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
            clauses.append(
                f"(u.branch IN ({placeholders}) OR d.userId = ? OR d.createdBy = ?)"
            )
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


# ---------------------------------------------------------------------------
# Volunteer hours, parental consent, and configurable policy settings
# ---------------------------------------------------------------------------


@router.post(
    "/users/{user_id}/hours",
    response_model=VolunteerHoursPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Log volunteer hours and activities (staff only)",
)
def log_volunteer_hours(
    user_id: int,
    payload: VolunteerHoursRequest,
    staff: StaffUser,
    db: DbConnection,
) -> VolunteerHoursPublic:
    target = db.execute('SELECT id, branch FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    _require_staff_branch_access(db, int(staff["id"]), target["branch"])

    now = utcnow().isoformat()
    cursor = db.execute(
        """
        INSERT INTO "VolunteerHours" (
            userId, activityDate, hours, activityDescription,
            responsibilities, competenciesAcquired, evaluation,
            loggedBy, createdAt
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            payload.activityDate.isoformat(),
            payload.hours,
            payload.activityDescription,
            payload.responsibilities,
            payload.competenciesAcquired,
            payload.evaluation,
            staff["id"],
            now,
        ),
    )
    entry_id = int(cursor.lastrowid or 0)
    log_audit(
        db,
        actor_id=staff["id"],
        action="volunteer.hours_logged",
        entity="VolunteerHours",
        entity_id=entry_id,
        details={"userId": user_id, "hours": payload.hours},
    )
    db.commit()

    row = db.execute('SELECT * FROM "VolunteerHours" WHERE id = ?', (entry_id,)).fetchone()
    return VolunteerHoursPublic(
        id=int(row["id"]),
        userId=int(row["userId"]),
        activityDate=date.fromisoformat(row["activityDate"]),
        hours=float(row["hours"]),
        activityDescription=row["activityDescription"],
        responsibilities=row["responsibilities"],
        competenciesAcquired=row["competenciesAcquired"],
        evaluation=row["evaluation"],
        loggedBy=row["loggedBy"],
        createdAt=datetime.fromisoformat(row["createdAt"]),
    )


@router.get(
    "/users/{user_id}/hours",
    response_model=VolunteerHoursSummary,
    summary="List a volunteer's logged hours (owner or staff)",
)
def get_volunteer_hours(
    user_id: int,
    user: CurrentUser,
    db: DbConnection,
) -> VolunteerHoursSummary:
    target = db.execute('SELECT id, branch FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user_id != int(user["id"]) and not _can_staff_access_branch(
        db, int(user["id"]), target["branch"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only view your own volunteer hours.",
        )

    rows = db.execute(
        'SELECT * FROM "VolunteerHours" WHERE userId = ? ORDER BY activityDate DESC, id DESC',
        (user_id,),
    ).fetchall()
    entries = [
        VolunteerHoursPublic(
            id=int(r["id"]),
            userId=int(r["userId"]),
            activityDate=date.fromisoformat(r["activityDate"]),
            hours=float(r["hours"]),
            activityDescription=r["activityDescription"],
            responsibilities=r["responsibilities"],
            competenciesAcquired=r["competenciesAcquired"],
            evaluation=r["evaluation"],
            loggedBy=r["loggedBy"],
            createdAt=datetime.fromisoformat(r["createdAt"]),
        )
        for r in rows
    ]
    total = round(sum(e.hours for e in entries), 2)
    return VolunteerHoursSummary(userId=user_id, totalHours=total, entries=entries)


@router.put(
    "/users/{user_id}/parental-consent",
    response_model=ParentalConsentPublic,
    summary="Record or update parental consent for a minor volunteer (staff only)",
)
def upsert_parental_consent(
    user_id: int,
    payload: ParentalConsentRequest,
    staff: StaffUser,
    db: DbConnection,
) -> ParentalConsentPublic:
    target = db.execute('SELECT id, branch FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    _require_staff_branch_access(db, int(staff["id"]), target["branch"])

    now = utcnow().isoformat()
    consent_at = now if payload.consentGiven else None
    db.execute(
        """
        INSERT INTO "ParentalConsent" (
            userId, parentName, parentCnp, parentContact,
            consentGiven, consentAt, recordedBy
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(userId) DO UPDATE SET
            parentName = excluded.parentName,
            parentCnp = excluded.parentCnp,
            parentContact = excluded.parentContact,
            consentGiven = excluded.consentGiven,
            consentAt = excluded.consentAt,
            recordedBy = excluded.recordedBy
        """,
        (
            user_id,
            payload.parentName,
            payload.parentCnp,
            payload.parentContact,
            int(payload.consentGiven),
            consent_at,
            staff["id"],
        ),
    )
    log_audit(
        db,
        actor_id=staff["id"],
        action="volunteer.parental_consent_updated",
        entity="ParentalConsent",
        entity_id=user_id,
        details={"userId": user_id, "consentGiven": payload.consentGiven},
    )
    db.commit()

    row = db.execute(
        'SELECT * FROM "ParentalConsent" WHERE userId = ?',
        (user_id,),
    ).fetchone()
    return ParentalConsentPublic(
        userId=int(row["userId"]),
        parentName=row["parentName"],
        parentCnp=row["parentCnp"],
        parentContact=row["parentContact"],
        consentGiven=bool(row["consentGiven"]),
        consentAt=datetime.fromisoformat(row["consentAt"]) if row["consentAt"] else None,
        recordedBy=row["recordedBy"],
    )


@router.get(
    "/users/{user_id}/parental-consent",
    response_model=ParentalConsentPublic | None,
    summary="Get parental consent status for a volunteer (owner or staff)",
)
def get_parental_consent(
    user_id: int,
    user: CurrentUser,
    db: DbConnection,
) -> ParentalConsentPublic | None:
    target = db.execute('SELECT id, branch FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user_id != int(user["id"]) and not _can_staff_access_branch(
        db, int(user["id"]), target["branch"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only view your own parental consent record.",
        )

    row = db.execute(
        'SELECT * FROM "ParentalConsent" WHERE userId = ?',
        (user_id,),
    ).fetchone()
    if row is None:
        return None
    return ParentalConsentPublic(
        userId=int(row["userId"]),
        parentName=row["parentName"],
        parentCnp=row["parentCnp"],
        parentContact=row["parentContact"],
        consentGiven=bool(row["consentGiven"]),
        consentAt=datetime.fromisoformat(row["consentAt"]) if row["consentAt"] else None,
        recordedBy=row["recordedBy"],
    )


@router.get(
    "/settings",
    response_model=list[PolicySettingPublic],
    summary="List configurable minor/contract policy settings",
)
def list_policy_settings(
    _user: CurrentUser,
    db: DbConnection,
) -> list[PolicySettingPublic]:
    rows = db.execute('SELECT * FROM "PolicySetting" ORDER BY key').fetchall()
    return [
        PolicySettingPublic(
            key=r["key"],
            value=r["value"],
            updatedBy=r["updatedBy"],
            updatedAt=datetime.fromisoformat(r["updatedAt"]),
        )
        for r in rows
    ]


@router.patch(
    "/settings/{key}",
    response_model=PolicySettingPublic,
    summary="Update a configurable policy setting (ADMIN only)",
)
def update_policy_setting(
    key: str,
    payload: PolicySettingUpdate,
    admin: AdminUser,
    db: DbConnection,
) -> PolicySettingPublic:
    existing = db.execute('SELECT 1 FROM "PolicySetting" WHERE key = ?', (key,)).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Policy setting not found.")

    now = utcnow().isoformat()
    db.execute(
        'UPDATE "PolicySetting" SET value = ?, updatedBy = ?, updatedAt = ? WHERE key = ?',
        (payload.value, admin["id"], now, key),
    )
    log_audit(
        db,
        actor_id=admin["id"],
        action="policy.updated",
        entity="PolicySetting",
        entity_id=key,
        details={"key": key, "value": payload.value},
    )
    db.commit()

    row = db.execute('SELECT * FROM "PolicySetting" WHERE key = ?', (key,)).fetchone()
    return PolicySettingPublic(
        key=row["key"],
        value=row["value"],
        updatedBy=row["updatedBy"],
        updatedAt=datetime.fromisoformat(row["updatedAt"]),
    )
