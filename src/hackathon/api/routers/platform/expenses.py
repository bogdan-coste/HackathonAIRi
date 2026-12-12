"""Expense reimbursement claims and their approval workflow."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from ...core import validation
from ...core.database import utcnow
from ...core.deps import CurrentUser, DbConnection, require_any_role
from ...models.domain import (
    Branch,
    Role,
    log_audit,
    user_has_role,
)
from .common import _branch_scope

router = APIRouter()

ExpenseSubmitter = Annotated[sqlite3.Row, Depends(require_any_role(Role.VOLUNTAR, Role.ADMIN))]

ExpenseApprover = Annotated[
    sqlite3.Row,
    Depends(require_any_role(Role.COORDONATOR_FILIALA, Role.FINANCIAR, Role.ADMIN)),
]

ExpensePayer = Annotated[sqlite3.Row, Depends(require_any_role(Role.FINANCIAR, Role.ADMIN))]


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
            raise HTTPException(
                status_code=403, detail="Doar rolul FINANCIAR sau ADMIN poate plăti deconturi."
            )
    elif not (
        user_has_role(db, uid, Role.COORDONATOR_FILIALA)
        or user_has_role(db, uid, Role.FINANCIAR)
        or user_has_role(db, uid, Role.ADMIN)
    ):
        raise HTTPException(
            status_code=403, detail="Nu aveți permisiuni pentru aprobarea deconturilor."
        )

    # Enforce branch scope for branch-only coordinators
    if (
        user_has_role(db, uid, Role.COORDONATOR_FILIALA)
        and not user_has_role(db, uid, Role.ADMIN)
        and not user_has_role(db, uid, Role.FINANCIAR)
    ):
        allowed = _branch_scope(db, uid, Role.COORDONATOR_FILIALA)
        if allowed is not None and row["branch"] not in allowed:
            raise HTTPException(
                status_code=403, detail="Nu puteți gestiona deconturi din altă filială."
            )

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
