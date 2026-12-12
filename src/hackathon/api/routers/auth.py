from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Response, status

from ..core import config, security, validation
from ..core.database import utcnow
from ..core.deps import (
    BearerCredentials,
    CurrentUser,
    DbConnection,
    unauthorized,
    user_from_row,
)
from ..models.domain import Role, list_user_roles, log_audit
from ..models.schemas import (
    DemoLoginRequest,
    DemoUserPublic,
    LoginRequest,
    SignupRequest,
    TokenResponse,
    UserPublic,
    UserRolePublic,
)
from ..services import seed

router = APIRouter(prefix="/auth", tags=["auth"])


def _create_session(db: sqlite3.Connection, user_id: int) -> tuple[str, datetime]:
    token, token_hash = security.new_session_token()
    created_at = utcnow()
    expires_at = created_at + timedelta(days=config.settings.session_ttl_days)
    db.execute(
        """
        INSERT INTO sessions (user_id, token_hash, created_at, expires_at)
        VALUES (?, ?, ?, ?)
        """,
        (user_id, token_hash, created_at.isoformat(), expires_at.isoformat()),
    )
    db.commit()
    return token, expires_at


def _policy_int_auth(db: sqlite3.Connection, key: str, default: int) -> int:
    row = db.execute('SELECT value FROM "PolicySetting" WHERE key = ?', (key,)).fetchone()
    if row is None:
        return default
    try:
        return int(row["value"])
    except ValueError:
        return default


@router.post(
    "/signup",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
)
def signup(
    payload: SignupRequest,
    db: DbConnection,
) -> UserPublic:
    age = validation.age_on(payload.date_of_birth)
    min_age = _policy_int_auth(db, "min_volunteer_age", 14)
    gdpr_under = _policy_int_auth(db, "gdpr_account_consent_under_age", 16)
    if age < min_age:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Vârsta minimă pentru înscriere este de {min_age} ani.",
        )
    if age < gdpr_under and (
        not payload.parent_consent_given or not (payload.parent_name or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Conform GDPR art. 8, utilizatorii sub {gdpr_under} ani au nevoie "
                "de numele și acordul unui părinte pentru crearea contului."
            ),
        )

    unique_checks = (
        ("username", 'SELECT 1 FROM "User" WHERE username = ?', payload.username),
        ("email", 'SELECT 1 FROM "User" WHERE email = ?', payload.email),
        ("phone", 'SELECT 1 FROM "User" WHERE phone = ?', payload.phone),
        ("cnp", 'SELECT 1 FROM "User" WHERE cnp = ?', payload.cnp),
    )
    for field, query, value in unique_checks:
        if db.execute(query, (value,)).fetchone():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"field": field, "message": f"'{field}' is already registered."},
            )

    document_exists = db.execute(
        """
        SELECT 1 FROM "User"
        WHERE id_document_series = ? AND id_document_number = ?
        """,
        (payload.id_document_series, payload.id_document_number),
    ).fetchone()
    if document_exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "field": "id_document",
                "message": "This identity document is already registered.",
            },
        )

    created_at = utcnow()
    try:
        cursor = db.execute(
            """
            INSERT INTO "User" (
                email, name, birthDate, branch, createdAt,
                username, phone, password_hash, cnp,
                id_document_series, id_document_number, address, is_minor
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.email,
                payload.full_name,
                payload.date_of_birth.isoformat(),
                payload.branch.value if payload.branch else None,
                created_at.isoformat(),
                payload.username,
                payload.phone,
                security.hash_password(payload.password),
                payload.cnp,
                payload.id_document_series,
                payload.id_document_number,
                payload.address,
                int(validation.is_minor(payload.date_of_birth)),
            ),
        )
        user_id = int(cursor.lastrowid or 0)
        db.execute(
            'INSERT OR IGNORE INTO "UserRole" (userId, role, branch) VALUES (?, ?, ?)',
            (user_id, Role.VOLUNTAR.value, ""),
        )
        if (payload.parent_name or "").strip():
            db.execute(
                """
                INSERT INTO "ParentalConsent" (
                    userId, parentName, parentCnp, parentContact,
                    consentGiven, consentAt, recordedBy
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    (payload.parent_name or "").strip(),
                    (payload.parent_cnp or "").strip(),
                    (payload.parent_contact or "").strip(),
                    int(payload.parent_consent_given),
                    created_at.isoformat() if payload.parent_consent_given else None,
                    user_id,
                ),
            )
        log_audit(
            db,
            actor_id=user_id,
            action="user.signed_up",
            entity="User",
            entity_id=user_id,
            details={"branch": payload.branch.value if payload.branch else None},
        )
        db.commit()
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "A user with these identity details already exists."},
        ) from exc

    row = db.execute('SELECT * FROM "User" WHERE id = ?', (user_id,)).fetchone()
    if row is None:  # pragma: no cover - defensive; the row was just inserted
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="User could not be loaded after signup.",
        )
    return user_from_row(db, row)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in with username (or email) and password",
)
def login(
    payload: LoginRequest,
    db: DbConnection,
) -> TokenResponse:
    row = db.execute(
        'SELECT * FROM "User" WHERE username = ? OR email = ? LIMIT 1',
        (payload.username, payload.username),
    ).fetchone()

    stored_hash = row["password_hash"] if row is not None else security.DUMMY_PASSWORD_HASH
    password_matches = security.verify_password(payload.password, stored_hash)
    if row is None or not password_matches:
        raise unauthorized("Invalid username or password.")

    token, expires_at = _create_session(db, row["id"])
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=user_from_row(db, row),
    )


@router.get("/me", response_model=UserPublic, summary="Get the current user")
def read_me(user: CurrentUser, db: DbConnection) -> UserPublic:
    return user_from_row(db, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Log out")
def logout(
    credentials: BearerCredentials,
    db: DbConnection,
) -> Response:
    if credentials is not None and credentials.scheme.lower() == "bearer":
        db.execute(
            "DELETE FROM sessions WHERE token_hash = ?",
            (security.hash_token(credentials.credentials),),
        )
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _require_demo_mode() -> None:
    if not config.settings.demo_mode:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo login is disabled.",
        )


def _demo_emails() -> set[str]:
    return {account.email.lower() for account in seed._accounts()}


@router.get(
    "/demo-users",
    response_model=list[DemoUserPublic],
    summary="List seeded demo accounts for quick login",
)
def list_demo_users(db: DbConnection) -> list[DemoUserPublic]:
    _require_demo_mode()
    emails = sorted(_demo_emails())
    placeholders = ", ".join("?" for _ in emails)
    rows = db.execute(
        f'SELECT * FROM "User" WHERE LOWER(email) IN ({placeholders}) ORDER BY id',
        emails,
    ).fetchall()
    return [
        DemoUserPublic(
            id=row["id"],
            email=row["email"],
            name=row["name"],
            username=row["username"],
            branch=row["branch"] or None,
            roles=[UserRolePublic(**role) for role in list_user_roles(db, row["id"])],
            is_minor=bool(row["is_minor"]),
        )
        for row in rows
    ]


@router.post(
    "/demo-login",
    response_model=TokenResponse,
    summary="Log in as a seeded demo user without a password (demo mode only)",
)
def demo_login(
    payload: DemoLoginRequest,
    db: DbConnection,
) -> TokenResponse:
    _require_demo_mode()
    row = db.execute(
        'SELECT * FROM "User" WHERE username = ? OR email = ? LIMIT 1',
        (payload.username, payload.username),
    ).fetchone()
    if row is None or row["email"].lower() not in _demo_emails():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo account not found. Run `uv run python -m hackathon.api.services.seed` first.",
        )

    token, expires_at = _create_session(db, row["id"])
    log_audit(
        db,
        actor_id=row["id"],
        action="user.demo_logged_in",
        entity="User",
        entity_id=row["id"],
        details={"username": row["username"]},
        commit=True,
    )
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=user_from_row(db, row),
    )
