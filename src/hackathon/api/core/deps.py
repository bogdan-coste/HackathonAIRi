"""Shared FastAPI dependencies: DB sessions, bearer auth, and role checks."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..models.domain import Role, list_user_roles, user_has_role
from ..models.schemas import UserPublic, UserRolePublic
from . import security, validation
from .database import get_db, utcnow

bearer_scheme = HTTPBearer(auto_error=False)

DbConnection = Annotated[sqlite3.Connection, Depends(get_db)]
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def unauthorized(message: str = "Not authenticated.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def user_from_row(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    mask_pii: bool = False,
) -> UserPublic:
    cnp = validation.mask_cnp(row["cnp"]) if mask_pii else row["cnp"]
    if mask_pii:
        id_series, id_number = validation.mask_id_document(
            row["id_document_series"], row["id_document_number"]
        )
        address = validation.mask_address(row["address"])
    else:
        id_series = row["id_document_series"]
        id_number = row["id_document_number"]
        address = row["address"]

    return UserPublic(
        id=row["id"],
        email=row["email"],
        name=row["name"],
        birthDate=(date.fromisoformat(row["birthDate"]) if row["birthDate"] else None),
        branch=row["branch"] or None,
        roles=[UserRolePublic(**role) for role in list_user_roles(db, row["id"])],
        createdAt=datetime.fromisoformat(row["createdAt"]),
        username=row["username"],
        phone=row["phone"],
        cnp=cnp,
        id_document_series=id_series,
        id_document_number=id_number,
        address=address,
        is_minor=bool(row["is_minor"]),
    )


def get_current_user(
    credentials: BearerCredentials,
    db: DbConnection,
) -> sqlite3.Row:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()

    row = db.execute(
        """
        SELECT "User".*
        FROM sessions
        JOIN "User" ON "User".id = sessions.user_id
        WHERE sessions.token_hash = ? AND sessions.expires_at > ?
        """,
        (security.hash_token(credentials.credentials), utcnow().isoformat()),
    ).fetchone()
    if row is None:
        raise unauthorized("Session is invalid or has expired.")
    return row


CurrentUser = Annotated[sqlite3.Row, Depends(get_current_user)]


def require_role(role: Role):
    """Dependency factory that requires one of the shared roles."""

    def dependency(user: CurrentUser, db: DbConnection) -> sqlite3.Row:
        if not user_has_role(db, user["id"], role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role {role.value}.",
            )
        return user

    return dependency


def require_any_role(*roles: Role):
    """Dependency factory that requires at least one of the specified roles."""

    def dependency(user: CurrentUser, db: DbConnection) -> sqlite3.Row:
        if not any(user_has_role(db, user["id"], role) for role in roles):
            allowed = ", ".join(role.value for role in roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {allowed}.",
            )
        return user

    return dependency


def get_current_user_id(
    credentials: BearerCredentials,
    db: DbConnection,
) -> int:
    """Validate a session token without loading any profile fields.

    Returns only the user id so token-protected endpoints can authorize a
    request without touching identity data.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()

    row = db.execute(
        """
        SELECT user_id FROM sessions
        WHERE token_hash = ? AND expires_at > ?
        """,
        (security.hash_token(credentials.credentials), utcnow().isoformat()),
    ).fetchone()
    if row is None:
        raise unauthorized("Session is invalid or has expired.")
    return int(row["user_id"])


CurrentUserId = Annotated[int, Depends(get_current_user_id)]
