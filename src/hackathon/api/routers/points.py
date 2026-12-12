"""Point transaction endpoints for the authenticated user."""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..core.deps import CurrentUser, DbConnection
from ..models.domain import points_balance
from ..models.schemas import PointTransactionPublic

router = APIRouter(prefix="/points", tags=["points"])


@router.get(
    "/me",
    response_model=list[PointTransactionPublic],
    summary="List the current user's point transactions",
)
def list_my_points(
    user: CurrentUser,
    db: DbConnection,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[PointTransactionPublic]:
    rows = db.execute(
        """
        SELECT * FROM "PointTransaction"
        WHERE userId = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user["id"], limit),
    ).fetchall()
    return [PointTransactionPublic(**dict(row)) for row in rows]


@router.get("/me/balance", summary="Get the current user's point balance")
def my_balance(user: CurrentUser, db: DbConnection) -> dict[str, int]:
    return {
        "userId": int(user["id"]),
        "balance": points_balance(db, user["id"]),
    }
