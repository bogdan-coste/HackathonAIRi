"""Configurable policy settings for the volunteer module."""

from __future__ import annotations

from datetime import datetime

from fastapi import (
    APIRouter,
    HTTPException,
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
    PolicySettingPublic,
    PolicySettingUpdate,
)
from .common import (
    AdminUser,
)

router = APIRouter()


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
