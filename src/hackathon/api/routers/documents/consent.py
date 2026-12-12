"""Parental consent records for minors."""

from __future__ import annotations

from datetime import datetime

from fastapi import (
    APIRouter,
    HTTPException,
    status,
)

from ...core.database import utcnow
from ...core.deps import (
    CurrentUser,
    DbConnection,
)
from ...models.domain import (
    log_audit,
)
from ...models.schemas import (
    ParentalConsentPublic,
    ParentalConsentRequest,
)
from .common import (
    StaffUser,
    _can_staff_access_branch,
    _require_staff_branch_access,
)

router = APIRouter()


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
