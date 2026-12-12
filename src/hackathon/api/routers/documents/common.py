"""Shared helpers and dependencies for document endpoints."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    status,
)

from ...core.deps import (
    require_any_role,
    require_role,
)
from ...models.domain import (
    ContractStatus,
    DocumentType,
    Role,
    list_user_roles,
)
from ...models.schemas import (
    GeneratedDocumentPublic,
)

STAFF_ROLES = (
    Role.ADMIN,
    Role.RESPONSABIL_VOLUNTARI,
    Role.COORDONATOR_FILIALA,
)

AdminUser = Annotated[sqlite3.Row, Depends(require_role(Role.ADMIN))]

StaffUser = Annotated[sqlite3.Row, Depends(require_any_role(*STAFF_ROLES))]


def _staff_allowed_branches(db: sqlite3.Connection, user_id: int) -> set[str] | None:
    """Return ``None`` if the staff user has all-branches access, or the set of allowed branches.

    Returns an empty set if the user holds no staff roles.
    """
    roles = list_user_roles(db, user_id)
    staff_entries = [r for r in roles if r["role"] in {sr.value for sr in STAFF_ROLES}]
    if not staff_entries:
        return set()
    if any(r["branch"] is None for r in staff_entries):
        return None
    return {str(r["branch"]) for r in staff_entries if r["branch"]}


def _can_staff_access_branch(
    db: sqlite3.Connection,
    staff_user_id: int,
    target_branch: str | None,
) -> bool:
    allowed = _staff_allowed_branches(db, staff_user_id)
    if allowed is None:
        return True
    if not allowed:
        return False
    return bool(target_branch and target_branch in allowed)


def _require_staff_branch_access(
    db: sqlite3.Connection,
    staff_user_id: int,
    target_branch: str | None,
) -> None:
    if not _can_staff_access_branch(db, staff_user_id, target_branch):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nu aveți permisiuni pentru voluntarii din această filială.",
        )


def _doc_from_row(row: sqlite3.Row) -> GeneratedDocumentPublic:
    return GeneratedDocumentPublic(
        id=int(row["id"]),
        userId=int(row["userId"]),
        userName=row["userName"],
        templateId=int(row["templateId"]),
        templateVersion=int(row["templateVersion"]),
        docType=DocumentType(row["docType"]),
        registryYear=int(row["registryYear"]),
        registrySequence=int(row["registrySequence"]),
        registryNumber=row["registryNumber"],
        contractDocumentId=row["contractDocumentId"],
        sha256Hash=row["sha256Hash"],
        status=ContractStatus(row["status"]),
        createdBy=row["createdBy"],
        createdAt=datetime.fromisoformat(row["createdAt"]),
        downloadUrl=f"/documents/{row['id']}/download",
    )
