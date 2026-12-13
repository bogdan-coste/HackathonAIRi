"""Document generation: registry numbering, policy checks, and fill context."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    status,
)

from ...core import validation
from ...core.database import utcnow
from ...core.deps import (
    CurrentUser,
    DbConnection,
)
from ...models.domain import (
    ContractStatus,
    DocumentType,
    log_audit,
)
from ...models.schemas import (
    GeneratedDocumentPublic,
    GenerateDocumentRequest,
)
from ...services.pdf_templates import (
    document_slug,
    documents_dir,
    ensure_default_templates,
    extract_pdf_text,
    index_generated_document,
    render_bundled_standard_pdf,
    render_custom_template_pdf,
    sha256_bytes,
)
from .common import (
    StaffUser,
    _doc_from_row,
    _require_staff_branch_access,
)

router = APIRouter()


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


def _enforce_minor_policy(
    db: sqlite3.Connection, target_user: sqlite3.Row
) -> dict[str, Any] | None:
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

    if age < consent_under and (consent_dict is None or not bool(consent_dict["consentGiven"])):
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

    period_start = hours_entries[0]["activityDate"] if hours_entries else contract_date
    period_end = hours_entries[-1]["activityDate"] if hours_entries else issue_date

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


def _generate_for_actor(
    payload: GenerateDocumentRequest,
    *,
    actor_id: int,
    target_user: sqlite3.Row,
    db: sqlite3.Connection,
) -> list[GeneratedDocumentPublic]:
    """Render, register, and persist filled PDF(s) for ``target_user``.

    Shared by the staff endpoint (which resolves an arbitrary target after a
    branch-permission check) and the self-service endpoint (which always pins
    the target to the caller).
    """
    target_user_id = int(target_user["id"])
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
            bundle_types.extend([DocumentType.FISA_VOLUNTARIAT, DocumentType.FISA_PROTECTIE])
        elif payload.docType == DocumentType.CERTIFICAT:
            bundle_types.append(DocumentType.RAPORT_ACTIVITATE)

    # Create the built-in layout only for the type being generated, and only
    # when no version exists yet.
    ensure_default_templates(db, [payload.docType])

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
        out_path = (
            documents_dir()
            / f"{safe_reg}_{document_slug(primary_type)}_u{target_user_id}.pdf"
        )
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
                actor_id,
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
            actor_id=actor_id,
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
    target_user_id = payload.userId if payload.userId is not None else int(staff["id"])
    target_user = db.execute(
        'SELECT * FROM "User" WHERE id = ?',
        (target_user_id,),
    ).fetchone()
    if target_user is None:
        raise HTTPException(status_code=404, detail="Target user not found.")

    if target_user_id != int(staff["id"]):
        _require_staff_branch_access(db, int(staff["id"]), target_user["branch"])

    return _generate_for_actor(
        payload,
        actor_id=int(staff["id"]),
        target_user=target_user,
        db=db,
    )


@router.post(
    "/self-generate",
    response_model=list[GeneratedDocumentPublic],
    status_code=status.HTTP_201_CREATED,
    summary="Generate one of your own annexes or certificates (any authenticated user)",
)
def self_generate_documents(
    payload: GenerateDocumentRequest,
    user: CurrentUser,
    db: DbConnection,
) -> list[GeneratedDocumentPublic]:
    """Self-service generation for the "My documents" workspace.

    Volunteers may issue their own annexes, certificates, and activity reports.
    The volunteering *contract* stays staff-only because it needs a designated
    ROSPIN signatory, so it is rejected here.
    """
    if payload.docType == DocumentType.CONTRACT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Contractul de voluntariat este generat de responsabilul de "
                "voluntari, care desemnează și semnatarul ROSPIN."
            ),
        )

    target_user = db.execute(
        'SELECT * FROM "User" WHERE id = ?',
        (int(user["id"]),),
    ).fetchone()
    if target_user is None:  # pragma: no cover - the session user must exist
        raise HTTPException(status_code=404, detail="Target user not found.")

    pinned = payload.model_copy(update={"userId": int(user["id"])})
    return _generate_for_actor(
        pinned,
        actor_id=int(user["id"]),
        target_user=target_user,
        db=db,
    )

