"""Admin endpoints for roles, audit logs, and point transactions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..core.deps import DbConnection, require_role, user_from_row
from ..models.domain import (
    Role,
    award_points,
    branch_value,
    log_audit,
    points_balance,
)
from ..models.schemas import (
    AuditLogPublic,
    AwardPointsRequest,
    AwardPointsResponse,
    PointTransactionPublic,
    RoleAssignment,
    UserPointsResponse,
    UserPublic,
    UserRolePublic,
)

router = APIRouter(prefix="/admin", tags=["admin"])

AdminUser = Annotated[sqlite3.Row, Depends(require_role(Role.ADMIN))]


def _audit_from_row(row: sqlite3.Row) -> AuditLogPublic:
    try:
        details = json.loads(row["details"])
    except (TypeError, ValueError):
        details = {}
    return AuditLogPublic(
        id=row["id"],
        actorId=row["actorId"],
        action=row["action"],
        entity=row["entity"],
        entityId=row["entityId"],
        details=details,
        createdAt=datetime.fromisoformat(row["createdAt"]),
    )


@router.get("/users", response_model=list[UserPublic], summary="List all users")
def list_users(admin: AdminUser, db: DbConnection) -> list[UserPublic]:
    rows = db.execute('SELECT * FROM "User" ORDER BY id').fetchall()
    return [user_from_row(db, row) for row in rows]


@router.get(
    "/users/{user_id}",
    response_model=UserPublic,
    summary="Get a single user by ID",
)
def get_user(
    user_id: int,
    admin: AdminUser,
    db: DbConnection,
) -> UserPublic:
    row = db.execute('SELECT * FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return user_from_row(db, row)


@router.get(
    "/users/{user_id}/points",
    response_model=UserPointsResponse,
    summary="Get a user's point balance and transactions",
)
def get_user_points(
    user_id: int,
    admin: AdminUser,
    db: DbConnection,
    limit: int = Query(default=100, ge=1, le=500),
) -> UserPointsResponse:
    target = db.execute('SELECT 1 FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    rows = db.execute(
        """
        SELECT * FROM "PointTransaction"
        WHERE userId = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return UserPointsResponse(
        userId=user_id,
        balance=points_balance(db, user_id),
        transactions=[PointTransactionPublic(**dict(row)) for row in rows],
    )


@router.post(
    "/users/{user_id}/roles",
    response_model=UserRolePublic,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a role to a user",
)
def assign_role(
    user_id: int,
    payload: RoleAssignment,
    admin: AdminUser,
    db: DbConnection,
) -> UserRolePublic:
    target = db.execute('SELECT 1 FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    branch = branch_value(payload.branch)
    try:
        cursor = db.execute(
            'INSERT INTO "UserRole" (userId, role, branch) VALUES (?, ?, ?)',
            (user_id, payload.role.value, branch),
        )
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This role is already assigned for that branch.",
        ) from exc

    log_audit(
        db,
        actor_id=admin["id"],
        action="user.role_assigned",
        entity="UserRole",
        entity_id=cursor.lastrowid or 0,
        details={
            "userId": user_id,
            "role": payload.role.value,
            "branch": branch or None,
        },
    )
    db.commit()
    return UserRolePublic(
        id=int(cursor.lastrowid or 0),
        role=payload.role,
        branch=payload.branch,
    )


@router.delete(
    "/users/{user_id}/roles/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a role from a user",
)
def remove_role(
    user_id: int,
    role_id: int,
    admin: AdminUser,
    db: DbConnection,
) -> Response:
    row = db.execute(
        'SELECT * FROM "UserRole" WHERE id = ? AND userId = ?',
        (role_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User role not found.")

    db.execute('DELETE FROM "UserRole" WHERE id = ?', (role_id,))
    log_audit(
        db,
        actor_id=admin["id"],
        action="user.role_removed",
        entity="UserRole",
        entity_id=role_id,
        details={
            "userId": user_id,
            "role": row["role"],
            "branch": row["branch"] or None,
        },
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/audit-logs",
    response_model=list[AuditLogPublic],
    summary="Read the audit trail",
)
def list_audit_logs(
    admin: AdminUser,
    db: DbConnection,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditLogPublic]:
    rows = db.execute(
        'SELECT * FROM "AuditLog" ORDER BY id DESC LIMIT ?',
        (limit,),
    ).fetchall()
    return [_audit_from_row(row) for row in rows]


@router.post(
    "/points",
    response_model=AwardPointsResponse,
    summary="Award (or cancel) points idempotently",
)
def award_user_points(
    payload: AwardPointsRequest,
    admin: AdminUser,
    db: DbConnection,
) -> AwardPointsResponse:
    target = db.execute(
        'SELECT 1 FROM "User" WHERE id = ?', (payload.userId,)
    ).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    try:
        transaction, created = award_points(
            db,
            user_id=payload.userId,
            points=payload.points,
            reason=payload.reason,
            source=payload.source,
            source_id=payload.sourceId,
            idempotency_key=payload.idempotencyKey,
            actor_id=admin["id"],
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return AwardPointsResponse(
        transaction=PointTransactionPublic(**transaction),
        created=created,
    )
