"""Shared domain model: branches, roles, points, and audit logging."""

from __future__ import annotations

import json
import sqlite3
from enum import StrEnum
from typing import Any

from ..core.database import utcnow


class Branch(StrEnum):
    BUCURESTI = "BUCURESTI"
    CLUJ_NAPOCA = "CLUJ_NAPOCA"
    TIMISOARA = "TIMISOARA"
    PITESTI = "PITESTI"
    BUZAU = "BUZAU"


class Role(StrEnum):
    ADMIN = "ADMIN"
    COORDONATOR_FILIALA = "COORDONATOR_FILIALA"
    RESPONSABIL_VOLUNTARI = "RESPONSABIL_VOLUNTARI"
    FINANCIAR = "FINANCIAR"
    EDITOR_CURS = "EDITOR_CURS"
    EDITOR_STIRI = "EDITOR_STIRI"
    STAFF_EVENIMENT = "STAFF_EVENIMENT"
    VOLUNTAR = "VOLUNTAR"
    PARTICIPANT = "PARTICIPANT"


class DocumentType(StrEnum):
    CONTRACT = "CONTRACT"
    FISA_VOLUNTARIAT = "FISA_VOLUNTARIAT"
    FISA_PROTECTIE = "FISA_PROTECTIE"
    CERTIFICAT = "CERTIFICAT"
    RAPORT_ACTIVITATE = "RAPORT_ACTIVITATE"


class ContractStatus(StrEnum):
    DRAFT = "DRAFT"
    GENERATED = "GENERATED"
    SIGNED = "SIGNED"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"


def branch_value(branch: Branch | str | None) -> str:
    """Store ``None`` as an empty branch, meaning "all branches"."""
    if branch is None or branch == "":
        return ""
    return Branch(branch).value


def list_user_roles(
    db: sqlite3.Connection,
    user_id: int,
) -> list[dict[str, Any]]:
    rows = db.execute(
        """
        SELECT id, role, branch
        FROM "UserRole"
        WHERE userId = ?
        ORDER BY id
        """,
        (user_id,),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "role": row["role"],
            "branch": row["branch"] or None,
        }
        for row in rows
    ]


def user_has_role(
    db: sqlite3.Connection,
    user_id: int,
    role: Role | str,
    branch: Branch | str | None = None,
) -> bool:
    role_value = Role(role).value
    if branch is None:
        row = db.execute(
            'SELECT 1 FROM "UserRole" WHERE userId = ? AND role = ? LIMIT 1',
            (user_id, role_value),
        ).fetchone()
    else:
        row = db.execute(
            """
            SELECT 1 FROM "UserRole"
            WHERE userId = ? AND role = ? AND (branch = ? OR branch = '')
            LIMIT 1
            """,
            (user_id, role_value, branch_value(branch)),
        ).fetchone()
    return row is not None


def log_audit(
    db: sqlite3.Connection,
    *,
    actor_id: int | None,
    action: str,
    entity: str,
    entity_id: int | str,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> int:
    """Append an audit entry. Nothing in the audit trail is ever deleted."""
    cursor = db.execute(
        """
        INSERT INTO "AuditLog" (actorId, action, entity, entityId, details, createdAt)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            actor_id,
            action,
            entity,
            str(entity_id),
            json.dumps(details or {}, ensure_ascii=False),
            utcnow().isoformat(),
        ),
    )
    if commit:
        db.commit()
    return int(cursor.lastrowid or 0)


def build_idempotency_key(source: str, source_id: int | str, user_id: int) -> str:
    """Build the canonical ``<source>:<id>:<user>`` key."""
    return f"{source}:{source_id}:user_{user_id}"


def award_points(
    db: sqlite3.Connection,
    *,
    user_id: int,
    points: int,
    reason: str,
    source: str,
    source_id: int | str,
    idempotency_key: str | None = None,
    actor_id: int | None = None,
    commit: bool = True,
) -> tuple[dict[str, Any], bool]:
    """Insert a point transaction exactly once per idempotency key.

    Points can be negative to cancel an earlier award; transactions are never
    deleted. Returns ``(transaction, created)``.
    """
    if not isinstance(points, int) or points == 0:
        raise ValueError("points must be a non-zero integer.")

    key = idempotency_key or build_idempotency_key(source, source_id, user_id)
    key = key.strip()
    if not key:
        raise ValueError("idempotencyKey must not be empty.")
    if not reason.strip() or not source.strip():
        raise ValueError("reason and source must not be empty.")

    created_at = utcnow().isoformat()
    cursor = db.execute(
        """
        INSERT INTO "PointTransaction"
            (userId, points, reason, source, sourceId, idempotencyKey, createdAt)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(idempotencyKey) DO NOTHING
        """,
        (
            user_id,
            points,
            reason.strip(),
            source.strip(),
            str(source_id),
            key,
            created_at,
        ),
    )
    created = cursor.rowcount > 0

    row = db.execute(
        'SELECT * FROM "PointTransaction" WHERE idempotencyKey = ?',
        (key,),
    ).fetchone()
    if row is None:  # pragma: no cover - defensive; the row was just inserted
        raise RuntimeError("Point transaction could not be loaded.")

    if created:
        log_audit(
            db,
            actor_id=actor_id,
            action="points.awarded",
            entity="PointTransaction",
            entity_id=row["id"],
            details={
                "userId": user_id,
                "points": points,
                "reason": row["reason"],
                "source": row["source"],
                "sourceId": row["sourceId"],
                "idempotencyKey": key,
            },
        )
    if commit:
        db.commit()
    return dict(row), created


def points_balance(db: sqlite3.Connection, user_id: int) -> int:
    row = db.execute(
        'SELECT COALESCE(SUM(points), 0) AS balance FROM "PointTransaction" WHERE userId = ?',
        (user_id,),
    ).fetchone()
    return int(row["balance"])


def awardPoints(
    db: sqlite3.Connection,
    userId: int,
    points: int,
    reason: str,
    source: str,
    sourceId: int | str,
    idempotencyKey: str,
) -> tuple[dict[str, Any], bool]:
    """CamelCase alias matching the shared ``awardPoints`` contract."""
    return award_points(
        db,
        user_id=userId,
        points=points,
        reason=reason,
        source=source,
        source_id=sourceId,
        idempotency_key=idempotencyKey,
    )
