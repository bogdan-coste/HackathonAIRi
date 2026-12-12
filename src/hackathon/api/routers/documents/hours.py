"""Volunteer hour logging and summaries."""

from __future__ import annotations

from datetime import date, datetime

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
    VolunteerHoursPublic,
    VolunteerHoursRequest,
    VolunteerHoursSummary,
)
from .common import (
    StaffUser,
    _can_staff_access_branch,
    _require_staff_branch_access,
)

router = APIRouter()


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
