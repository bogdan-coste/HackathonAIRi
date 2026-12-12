"""Courses and course-role assignments."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Annotated, Any, Literal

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

router = APIRouter()

CourseEditor = Annotated[sqlite3.Row, Depends(require_any_role(Role.EDITOR_CURS, Role.ADMIN))]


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
