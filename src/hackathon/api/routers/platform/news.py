"""News article authoring and publishing workflow."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from ...core.database import utcnow
from ...core.deps import CurrentUser, DbConnection, require_any_role
from ...models.domain import (
    Role,
    log_audit,
    user_has_role,
)

router = APIRouter()

NewsEditor = Annotated[sqlite3.Row, Depends(require_any_role(Role.EDITOR_STIRI, Role.ADMIN))]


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
        "INSERT INTO \"NewsArticle\" (title, body, status, authorId, createdAt) VALUES (?, ?, 'DRAFT', ?, ?)",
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
        publishedAt=datetime.fromisoformat(updated["publishedAt"])
        if updated["publishedAt"]
        else None,
        createdAt=datetime.fromisoformat(updated["createdAt"]),
    )
