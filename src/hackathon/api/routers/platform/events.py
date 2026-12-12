"""Events and QR check-in."""

from __future__ import annotations

import secrets
import sqlite3
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from ...core.database import utcnow
from ...core.deps import CurrentUser, DbConnection, require_any_role
from ...models.domain import (
    Branch,
    Role,
    award_points,
    log_audit,
)
from .common import _branch_scope

router = APIRouter()

EventManager = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.COORDONATOR_FILIALA, Role.ADMIN))
]

EventScanner = Annotated[
    sqlite3.Row,
    Depends(require_any_role(Role.STAFF_EVENIMENT, Role.COORDONATOR_FILIALA, Role.ADMIN)),
]


class EventCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    eventDate: date
    branch: Branch | None = None


class EventPublic(BaseModel):
    id: int
    title: str
    eventDate: date
    branch: Branch | None
    qrCode: str
    checkinsCount: int
    createdAt: datetime


class EventCheckinRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    qrCode: str = Field(min_length=4, max_length=64)
    userId: int


@router.post(
    "/events",
    response_model=EventPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create an event with QR check-in code (COORDONATOR_FILIALA / ADMIN)",
)
def create_event(
    payload: EventCreateRequest,
    manager: EventManager,
    db: DbConnection,
) -> EventPublic:
    uid = int(manager["id"])
    allowed = _branch_scope(db, uid, Role.COORDONATOR_FILIALA)
    branch_val = payload.branch.value if payload.branch else manager["branch"]
    if allowed is not None and branch_val not in allowed:
        raise HTTPException(status_code=403, detail="Nu puteți crea evenimente în altă filială.")

    qr_code = f"ROSPIN-EVT-{secrets.token_hex(4).upper()}"
    now = utcnow().isoformat()
    cursor = db.execute(
        'INSERT INTO "Event" (title, eventDate, branch, qrCode, createdBy, createdAt) VALUES (?, ?, ?, ?, ?, ?)',
        (payload.title, payload.eventDate.isoformat(), branch_val, qr_code, uid, now),
    )
    event_id = int(cursor.lastrowid or 0)
    log_audit(
        db,
        actor_id=uid,
        action="event.created",
        entity="Event",
        entity_id=event_id,
        details={"title": payload.title, "branch": branch_val, "qrCode": qr_code},
    )
    db.commit()
    return EventPublic(
        id=event_id,
        title=payload.title,
        eventDate=payload.eventDate,
        branch=branch_val or None,  # type: ignore[arg-type]
        qrCode=qr_code,
        checkinsCount=0,
        createdAt=datetime.fromisoformat(now),
    )


@router.get("/events", response_model=list[EventPublic], summary="List events")
def list_events(_user: CurrentUser, db: DbConnection) -> list[EventPublic]:
    rows = db.execute(
        """
        SELECT e.*, (SELECT COUNT(*) FROM "EventCheckin" c WHERE c.eventId = e.id) AS checkinsCount
        FROM "Event" e
        ORDER BY e.eventDate DESC, e.id DESC
        """
    ).fetchall()
    return [
        EventPublic(
            id=int(r["id"]),
            title=r["title"],
            eventDate=date.fromisoformat(r["eventDate"]),
            branch=r["branch"] or None,
            qrCode=r["qrCode"],
            checkinsCount=int(r["checkinsCount"]),
            createdAt=datetime.fromisoformat(r["createdAt"]),
        )
        for r in rows
    ]


@router.post(
    "/events/checkin",
    summary="Scan QR code for event check-in and award 15 points idempotently (STAFF_EVENIMENT)",
)
def scan_event_qr(
    payload: EventCheckinRequest,
    scanner: EventScanner,
    db: DbConnection,
) -> dict[str, Any]:
    event = db.execute(
        'SELECT * FROM "Event" WHERE qrCode = ?',
        (payload.qrCode.upper(),),
    ).fetchone()
    if event is None:
        raise HTTPException(status_code=404, detail="Cod QR de eveniment invalid.")
    if not db.execute('SELECT 1 FROM "User" WHERE id = ?', (payload.userId,)).fetchone():
        raise HTTPException(status_code=404, detail="Participantul nu a fost găsit.")

    now = utcnow().isoformat()
    db.execute(
        'INSERT OR IGNORE INTO "EventCheckin" (eventId, userId, scannedBy, createdAt) VALUES (?, ?, ?, ?)',
        (event["id"], payload.userId, scanner["id"], now),
    )
    tx, created = award_points(
        db,
        user_id=payload.userId,
        points=15,
        reason="event.checkin",
        source="events",
        source_id=int(event["id"]),
        actor_id=int(scanner["id"]),
    )
    return {
        "eventId": int(event["id"]),
        "eventTitle": event["title"],
        "userId": payload.userId,
        "pointsAwarded": created,
        "transaction": tx,
    }
