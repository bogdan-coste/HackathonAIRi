"""Volunteer registry, staff-created profiles, and onboarding links."""

from __future__ import annotations

import re
import secrets
import sqlite3
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    status,
)

from ...core import security, validation
from ...core.database import utcnow
from ...core.deps import (
    CurrentUser,
    DbConnection,
    user_from_row,
)
from ...models.domain import (
    Role,
    list_user_roles,
    log_audit,
)
from ...models.schemas import (
    DemoUserPublic,
    OnboardingLinkPublic,
    OnboardingLinkRequest,
    StaffCreateVolunteerRequest,
    UserPublic,
    UserRolePublic,
)
from .common import (
    STAFF_ROLES,
    StaffUser,
    _can_staff_access_branch,
    _require_staff_branch_access,
    _staff_allowed_branches,
)

router = APIRouter()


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
            roles=[UserRolePublic(**role) for role in list_user_roles(db, int(row["id"]))],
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
    clauses: list[str] = [f"ur.role IN ({role_placeholders})"]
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
            roles=[UserRolePublic(**role) for role in list_user_roles(db, int(row["id"]))],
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
