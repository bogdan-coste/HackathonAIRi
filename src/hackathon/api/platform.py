"""Platform role endpoints: expenses (FINANCIAR/VOLUNTAR/COORDONATOR), courses (EDITOR_CURS), news (EDITOR_STIRI), events & QR check-in (STAFF_EVENIMENT), and games (PARTICIPANT)."""

from __future__ import annotations

import secrets
import sqlite3
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from . import validation
from .auth import CurrentUser, DbConnection, require_any_role
from .database import utcnow
from .domain import (
    Branch,
    Role,
    award_points,
    list_user_roles,
    log_audit,
    user_has_role,
)

router = APIRouter(prefix="/platform", tags=["platform"])

ExpenseSubmitter = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.VOLUNTAR, Role.ADMIN))
]
ExpenseApprover = Annotated[
    sqlite3.Row,
    Depends(require_any_role(Role.COORDONATOR_FILIALA, Role.FINANCIAR, Role.ADMIN)),
]
ExpensePayer = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.FINANCIAR, Role.ADMIN))
]
CourseEditor = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.EDITOR_CURS, Role.ADMIN))
]
NewsEditor = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.EDITOR_STIRI, Role.ADMIN))
]
EventManager = Annotated[
    sqlite3.Row, Depends(require_any_role(Role.COORDONATOR_FILIALA, Role.ADMIN))
]
EventScanner = Annotated[
    sqlite3.Row,
    Depends(
        require_any_role(Role.STAFF_EVENIMENT, Role.COORDONATOR_FILIALA, Role.ADMIN)
    ),
]


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class ExpenseCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    amount: float = Field(gt=0, le=50000)
    description: str = Field(min_length=3, max_length=300)
    iban: str = Field(min_length=12, max_length=34, examples=["RO49AAAA1B31007593840000"])
    branch: Branch | None = None


class ExpensePublic(BaseModel):
    id: int
    userId: int
    userName: str
    branch: Branch | None
    amount: float
    description: str
    iban: str
    status: Literal["SUBMITTED", "APPROVED", "PAID", "REJECTED"]
    approvedBy: int | None
    paidBy: int | None
    createdAt: datetime


class CourseCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=3, max_length=150)
    description: str = Field(default="", max_length=1000)
    branch: Branch | None = None


class CourseRoleAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    userId: int
    courseRole: Literal["INSTRUCTOR", "STUDENT"]


class CoursePublic(BaseModel):
    id: int
    title: str
    description: str
    branch: Branch | None
    createdBy: int | None
    createdAt: datetime
    roles: list[dict[str, Any]] = Field(default_factory=list)


class NewsCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=5, max_length=5000)


class NewsStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["DRAFT", "REVIEW", "PUBLISHED"]


class NewsPublic(BaseModel):
    id: int
    title: str
    body: str
    status: Literal["DRAFT", "REVIEW", "PUBLISHED"]
    authorId: int | None
    authorName: str | None
    reviewedBy: int | None
    publishedAt: datetime | None
    createdAt: datetime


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


class SpaceQuizRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    quizId: Literal["rospin-sat-1", "orbita-leo", "legea-78"]
    answer: str = Field(min_length=1, max_length=120)


SPACE_QUIZ_ANSWERS: dict[str, dict[str, Any]] = {
    "rospin-sat-1": {
        "question": "Care este numele primului nanosatelit educațional dezvoltat de ROSPIN?",
        "expected": "rospin-sat-1",
        "points": 10,
    },
    "orbita-leo": {
        "question": "Ce înseamnă acronimul LEO în domeniul spațial?",
        "expected": "low earth orbit",
        "points": 10,
    },
    "legea-78": {
        "question": "Ce lege reglementează activitatea de voluntariat în România? (număr/an)",
        "expected": "78/2014",
        "points": 10,
    },
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _branch_scope(db: sqlite3.Connection, user_id: int, role: Role) -> set[str] | None:
    """Return None for all branches (or ADMIN), or the set of branches for a scoped role."""
    if user_has_role(db, user_id, Role.ADMIN):
        return None
    entries = [r for r in list_user_roles(db, user_id) if r["role"] == role.value]
    if not entries:
        return set()
    if any(r["branch"] is None for r in entries):
        return None
    return {str(r["branch"]) for r in entries if r["branch"]}


def _can_see_iban(db: sqlite3.Connection, viewer_id: int, owner_id: int) -> bool:
    return (
        viewer_id == owner_id
        or user_has_role(db, viewer_id, Role.FINANCIAR)
        or user_has_role(db, viewer_id, Role.ADMIN)
    )


def _expense_from_row(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    viewer_id: int,
) -> ExpensePublic:
    iban = (
        row["iban"]
        if _can_see_iban(db, viewer_id, int(row["userId"]))
        else validation.mask_iban(row["iban"])
    )
    return ExpensePublic(
        id=int(row["id"]),
        userId=int(row["userId"]),
        userName=row["userName"],
        branch=row["branch"] or None,
        amount=float(row["amount"]),
        description=row["description"],
        iban=iban,
        status=row["status"],
        approvedBy=row["approvedBy"],
        paidBy=row["paidBy"],
        createdAt=datetime.fromisoformat(row["createdAt"]),
    )


# ---------------------------------------------------------------------------
# Deconturi (VOLUNTAR submits; COORDONATOR_FILIALA approves; FINANCIAR verifies IBAN & pays)
# ---------------------------------------------------------------------------


@router.post(
    "/expenses",
    response_model=ExpensePublic,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an expense reimbursement claim (VOLUNTAR / ADMIN)",
)
def create_expense(
    payload: ExpenseCreateRequest,
    user: ExpenseSubmitter,
    db: DbConnection,
) -> ExpensePublic:
    now = utcnow().isoformat()
    branch_val = payload.branch.value if payload.branch else user["branch"]
    cursor = db.execute(
        """
        INSERT INTO "ExpenseClaim" (
            userId, branch, amount, description, iban, status, createdAt, updatedAt
        )
        VALUES (?, ?, ?, ?, ?, 'SUBMITTED', ?, ?)
        """,
        (
            user["id"],
            branch_val,
            payload.amount,
            payload.description,
            payload.iban.replace(" ", "").upper(),
            now,
            now,
        ),
    )
    claim_id = int(cursor.lastrowid or 0)
    log_audit(
        db,
        actor_id=int(user["id"]),
        action="decont.submitted",
        entity="ExpenseClaim",
        entity_id=claim_id,
        details={"amount": payload.amount, "branch": branch_val},
    )
    db.commit()
    row = db.execute(
        'SELECT e.*, u.name AS userName FROM "ExpenseClaim" e JOIN "User" u ON u.id = e.userId WHERE e.id = ?',
        (claim_id,),
    ).fetchone()
    return _expense_from_row(db, row, int(user["id"]))


@router.get(
    "/expenses",
    response_model=list[ExpensePublic],
    summary="List expense claims (IBAN visible only to FINANCIAR, ADMIN, and owner)",
)
def list_expenses(user: CurrentUser, db: DbConnection) -> list[ExpensePublic]:
    uid = int(user["id"])
    if user_has_role(db, uid, Role.ADMIN) or user_has_role(db, uid, Role.FINANCIAR):
        rows = db.execute(
            'SELECT e.*, u.name AS userName FROM "ExpenseClaim" e JOIN "User" u ON u.id = e.userId ORDER BY e.id DESC'
        ).fetchall()
    elif user_has_role(db, uid, Role.COORDONATOR_FILIALA):
        branches = _branch_scope(db, uid, Role.COORDONATOR_FILIALA)
        if branches is None:
            rows = db.execute(
                'SELECT e.*, u.name AS userName FROM "ExpenseClaim" e JOIN "User" u ON u.id = e.userId ORDER BY e.id DESC'
            ).fetchall()
        else:
            placeholders = ", ".join("?" for _ in branches)
            rows = db.execute(
                f"""
                SELECT e.*, u.name AS userName
                FROM "ExpenseClaim" e
                JOIN "User" u ON u.id = e.userId
                WHERE e.branch IN ({placeholders}) OR e.userId = ?
                ORDER BY e.id DESC
                """,
                [*sorted(branches), uid],
            ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT e.*, u.name AS userName
            FROM "ExpenseClaim" e
            JOIN "User" u ON u.id = e.userId
            WHERE e.userId = ?
            ORDER BY e.id DESC
            """,
            (uid,),
        ).fetchall()
    return [_expense_from_row(db, r, uid) for r in rows]


@router.patch(
    "/expenses/{claim_id}/{action}",
    response_model=ExpensePublic,
    summary="Approve, pay, or reject an expense claim (no self-approval allowed)",
)
def transition_expense(
    claim_id: int,
    action: Literal["approve", "pay", "reject"],
    user: CurrentUser,
    db: DbConnection,
) -> ExpensePublic:
    uid = int(user["id"])
    row = db.execute(
        'SELECT e.*, u.name AS userName FROM "ExpenseClaim" e JOIN "User" u ON u.id = e.userId WHERE e.id = ?',
        (claim_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Decontul nu a fost găsit.")

    if action == "pay":
        if not (user_has_role(db, uid, Role.FINANCIAR) or user_has_role(db, uid, Role.ADMIN)):
            raise HTTPException(status_code=403, detail="Doar rolul FINANCIAR sau ADMIN poate plăti deconturi.")
    elif not (
        user_has_role(db, uid, Role.COORDONATOR_FILIALA)
        or user_has_role(db, uid, Role.FINANCIAR)
        or user_has_role(db, uid, Role.ADMIN)
    ):
        raise HTTPException(status_code=403, detail="Nu aveți permisiuni pentru aprobarea deconturilor.")

    # Enforce branch scope for branch-only coordinators
    if (
        user_has_role(db, uid, Role.COORDONATOR_FILIALA)
        and not user_has_role(db, uid, Role.ADMIN)
        and not user_has_role(db, uid, Role.FINANCIAR)
    ):
        allowed = _branch_scope(db, uid, Role.COORDONATOR_FILIALA)
        if allowed is not None and row["branch"] not in allowed:
            raise HTTPException(status_code=403, detail="Nu puteți gestiona deconturi din altă filială.")

    # Business rule from ROSPIN PDF: nobody approves or pays their own expense!
    if int(row["userId"]) == uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nimeni nu își poate aproba sau plăti singur propriul decont.",
        )

    now = utcnow().isoformat()
    if action == "approve":
        new_status = "APPROVED"
        db.execute(
            'UPDATE "ExpenseClaim" SET status = ?, approvedBy = ?, updatedAt = ? WHERE id = ?',
            (new_status, uid, now, claim_id),
        )
    elif action == "pay":
        if row["status"] != "APPROVED":
            raise HTTPException(
                status_code=400,
                detail="Decontul trebuie aprobat înainte de plată.",
            )
        new_status = "PAID"
        db.execute(
            'UPDATE "ExpenseClaim" SET status = ?, paidBy = ?, updatedAt = ? WHERE id = ?',
            (new_status, uid, now, claim_id),
        )
    else:
        new_status = "REJECTED"
        db.execute(
            'UPDATE "ExpenseClaim" SET status = ?, updatedAt = ? WHERE id = ?',
            (new_status, now, claim_id),
        )

    log_audit(
        db,
        actor_id=uid,
        action=f"decont.{new_status.lower()}",
        entity="ExpenseClaim",
        entity_id=claim_id,
        details={"amount": float(row["amount"]), "status": new_status},
    )
    db.commit()
    updated = db.execute(
        'SELECT e.*, u.name AS userName FROM "ExpenseClaim" e JOIN "User" u ON u.id = e.userId WHERE e.id = ?',
        (claim_id,),
    ).fetchone()
    return _expense_from_row(db, updated, uid)


# ---------------------------------------------------------------------------
# Cursuri (EDITOR_CURS creates & assigns course roles; PARTICIPANT/VOLUNTAR completes for points)
# ---------------------------------------------------------------------------


@router.post(
    "/courses",
    response_model=CoursePublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create a course (EDITOR_CURS / ADMIN)",
)
def create_course(
    payload: CourseCreateRequest,
    editor: CourseEditor,
    db: DbConnection,
) -> CoursePublic:
    now = utcnow().isoformat()
    branch_val = payload.branch.value if payload.branch else None
    cursor = db.execute(
        'INSERT INTO "Course" (title, description, branch, createdBy, createdAt) VALUES (?, ?, ?, ?, ?)',
        (payload.title, payload.description, branch_val, editor["id"], now),
    )
    course_id = int(cursor.lastrowid or 0)
    log_audit(
        db,
        actor_id=int(editor["id"]),
        action="course.created",
        entity="Course",
        entity_id=course_id,
        details={"title": payload.title},
    )
    db.commit()
    return CoursePublic(
        id=course_id,
        title=payload.title,
        description=payload.description,
        branch=payload.branch,
        createdBy=int(editor["id"]),
        createdAt=datetime.fromisoformat(now),
        roles=[],
    )


@router.get("/courses", response_model=list[CoursePublic], summary="List courses")
def list_courses(_user: CurrentUser, db: DbConnection) -> list[CoursePublic]:
    rows = db.execute('SELECT * FROM "Course" ORDER BY id DESC').fetchall()
    result: list[CoursePublic] = []
    for r in rows:
        role_rows = db.execute(
            """
            SELECT cr.userId, u.name AS userName, cr.courseRole
            FROM "CourseRole" cr
            JOIN "User" u ON u.id = cr.userId
            WHERE cr.courseId = ?
            """,
            (r["id"],),
        ).fetchall()
        result.append(
            CoursePublic(
                id=int(r["id"]),
                title=r["title"],
                description=r["description"],
                branch=r["branch"] or None,
                createdBy=r["createdBy"],
                createdAt=datetime.fromisoformat(r["createdAt"]),
                roles=[dict(rr) for rr in role_rows],
            )
        )
    return result


@router.post(
    "/courses/{course_id}/roles",
    status_code=status.HTTP_201_CREATED,
    summary="Assign a user role on a course (EDITOR_CURS / ADMIN)",
)
def assign_course_role(
    course_id: int,
    payload: CourseRoleAssignRequest,
    editor: CourseEditor,
    db: DbConnection,
) -> dict[str, Any]:
    if not db.execute('SELECT 1 FROM "Course" WHERE id = ?', (course_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Cursul nu există.")
    if not db.execute('SELECT 1 FROM "User" WHERE id = ?', (payload.userId,)).fetchone():
        raise HTTPException(status_code=404, detail="Utilizatorul nu există.")

    now = utcnow().isoformat()
    db.execute(
        """
        INSERT INTO "CourseRole" (courseId, userId, courseRole, assignedBy, createdAt)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(courseId, userId) DO UPDATE SET
            courseRole = excluded.courseRole,
            assignedBy = excluded.assignedBy
        """,
        (course_id, payload.userId, payload.courseRole, editor["id"], now),
    )
    log_audit(
        db,
        actor_id=int(editor["id"]),
        action="course.role_assigned",
        entity="Course",
        entity_id=course_id,
        details={"userId": payload.userId, "courseRole": payload.courseRole},
    )
    db.commit()
    return {"courseId": course_id, "userId": payload.userId, "courseRole": payload.courseRole}


@router.post(
    "/courses/{course_id}/complete",
    summary="Complete a course lesson and earn 20 points idempotently",
)
def complete_course(
    course_id: int,
    user: CurrentUser,
    db: DbConnection,
) -> dict[str, Any]:
    if not db.execute('SELECT 1 FROM "Course" WHERE id = ?', (course_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Cursul nu există.")
    tx, created = award_points(
        db,
        user_id=int(user["id"]),
        points=20,
        reason="course.lesson_completed",
        source="courses",
        source_id=course_id,
        actor_id=int(user["id"]),
    )
    return {"transaction": tx, "created": created}


# ---------------------------------------------------------------------------
# Știri (EDITOR_STIRI writes, reviews, publishes; all authenticated users read published)
# ---------------------------------------------------------------------------


@router.post(
    "/news",
    response_model=NewsPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create a news article draft (EDITOR_STIRI / ADMIN)",
)
def create_news(
    payload: NewsCreateRequest,
    editor: NewsEditor,
    db: DbConnection,
) -> NewsPublic:
    now = utcnow().isoformat()
    cursor = db.execute(
        'INSERT INTO "NewsArticle" (title, body, status, authorId, createdAt) VALUES (?, ?, \'DRAFT\', ?, ?)',
        (payload.title, payload.body, editor["id"], now),
    )
    article_id = int(cursor.lastrowid or 0)
    log_audit(
        db,
        actor_id=int(editor["id"]),
        action="news.created",
        entity="NewsArticle",
        entity_id=article_id,
        details={"title": payload.title},
    )
    db.commit()
    return NewsPublic(
        id=article_id,
        title=payload.title,
        body=payload.body,
        status="DRAFT",
        authorId=int(editor["id"]),
        authorName=editor["name"],
        reviewedBy=None,
        publishedAt=None,
        createdAt=datetime.fromisoformat(now),
    )


@router.get("/news", response_model=list[NewsPublic], summary="List news articles")
def list_news(user: CurrentUser, db: DbConnection) -> list[NewsPublic]:
    uid = int(user["id"])
    can_edit = user_has_role(db, uid, Role.EDITOR_STIRI) or user_has_role(db, uid, Role.ADMIN)
    where = "" if can_edit else "WHERE n.status = 'PUBLISHED'"
    rows = db.execute(
        f"""
        SELECT n.*, u.name AS authorName
        FROM "NewsArticle" n
        LEFT JOIN "User" u ON u.id = n.authorId
        {where}
        ORDER BY n.id DESC
        """
    ).fetchall()
    return [
        NewsPublic(
            id=int(r["id"]),
            title=r["title"],
            body=r["body"],
            status=r["status"],
            authorId=r["authorId"],
            authorName=r["authorName"],
            reviewedBy=r["reviewedBy"],
            publishedAt=datetime.fromisoformat(r["publishedAt"]) if r["publishedAt"] else None,
            createdAt=datetime.fromisoformat(r["createdAt"]),
        )
        for r in rows
    ]


@router.patch(
    "/news/{article_id}/status",
    response_model=NewsPublic,
    summary="Review or publish a news article (EDITOR_STIRI / ADMIN)",
)
def update_news_status(
    article_id: int,
    payload: NewsStatusRequest,
    editor: NewsEditor,
    db: DbConnection,
) -> NewsPublic:
    row = db.execute('SELECT * FROM "NewsArticle" WHERE id = ?', (article_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Articolul nu a fost găsit.")

    now = utcnow().isoformat()
    pub_at = now if payload.status == "PUBLISHED" else row["publishedAt"]
    db.execute(
        'UPDATE "NewsArticle" SET status = ?, reviewedBy = ?, publishedAt = ? WHERE id = ?',
        (payload.status, editor["id"], pub_at, article_id),
    )
    log_audit(
        db,
        actor_id=int(editor["id"]),
        action="news.status_updated",
        entity="NewsArticle",
        entity_id=article_id,
        details={"status": payload.status},
    )
    db.commit()
    updated = db.execute(
        'SELECT n.*, u.name AS authorName FROM "NewsArticle" n LEFT JOIN "User" u ON u.id = n.authorId WHERE n.id = ?',
        (article_id,),
    ).fetchone()
    return NewsPublic(
        id=int(updated["id"]),
        title=updated["title"],
        body=updated["body"],
        status=updated["status"],
        authorId=updated["authorId"],
        authorName=updated["authorName"],
        reviewedBy=updated["reviewedBy"],
        publishedAt=datetime.fromisoformat(updated["publishedAt"]) if updated["publishedAt"] else None,
        createdAt=datetime.fromisoformat(updated["createdAt"]),
    )


# ---------------------------------------------------------------------------
# Evenimente & QR Check-in (COORDONATOR_FILIALA creates; STAFF_EVENIMENT scans QR -> points)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Jocuri educaționale (PARTICIPANT / VOLUNTAR -> verified score awards points)
# ---------------------------------------------------------------------------


@router.get("/games/space-quiz", summary="List available space educational quizzes")
def list_space_quizzes(_user: CurrentUser) -> list[dict[str, Any]]:
    return [
        {"quizId": qid, "question": q["question"], "points": q["points"]}
        for qid, q in SPACE_QUIZ_ANSWERS.items()
    ]


@router.post("/games/space-quiz", summary="Submit space quiz answer for verified points")
def submit_space_quiz(
    payload: SpaceQuizRequest,
    user: CurrentUser,
    db: DbConnection,
) -> dict[str, Any]:
    quiz = SPACE_QUIZ_ANSWERS[payload.quizId]
    is_correct = payload.answer.strip().lower() == quiz["expected"]
    if not is_correct:
        return {"correct": False, "pointsAwarded": False, "message": "Răspuns incorect. Mai încearcă!"}

    tx, created = award_points(
        db,
        user_id=int(user["id"]),
        points=int(quiz["points"]),
        reason="game.quiz_solved",
        source="games",
        source_id=payload.quizId,
        actor_id=int(user["id"]),
    )
    return {
        "correct": True,
        "pointsAwarded": created,
        "transaction": tx,
    }
