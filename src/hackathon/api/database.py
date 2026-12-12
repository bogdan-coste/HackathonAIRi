"""SQLite persistence for the shared model and bearer-token sessions."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS "User" (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    email               TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name                TEXT NOT NULL,
    birthDate           TEXT,
    branch              TEXT CHECK (
                            branch IS NULL OR branch IN (
                                'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                                'PITESTI', 'BUZAU'
                            )
                        ),
    createdAt           TEXT NOT NULL,
    username            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone               TEXT NOT NULL UNIQUE,
    password_hash       TEXT NOT NULL,
    cnp                 TEXT NOT NULL UNIQUE,
    id_document_series  TEXT NOT NULL,
    id_document_number  TEXT NOT NULL,
    address             TEXT NOT NULL,
    is_minor            INTEGER NOT NULL DEFAULT 0,
    UNIQUE (id_document_series, id_document_number)
);

CREATE TABLE IF NOT EXISTS "UserRole" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    userId      INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (
                    role IN (
                        'ADMIN', 'COORDONATOR_FILIALA', 'RESPONSABIL_VOLUNTARI',
                        'FINANCIAR', 'EDITOR_CURS', 'EDITOR_STIRI',
                        'STAFF_EVENIMENT', 'VOLUNTAR', 'PARTICIPANT'
                    )
                ),
    branch      TEXT NOT NULL DEFAULT '' CHECK (
                    branch IN (
                        '', 'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                        'PITESTI', 'BUZAU'
                    )
                ),
    UNIQUE (userId, role, branch)
);

CREATE TABLE IF NOT EXISTS "AuditLog" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    actorId     INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,
    entity      TEXT NOT NULL,
    entityId    TEXT NOT NULL,
    details     TEXT NOT NULL DEFAULT '{}',
    createdAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "PointTransaction" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    userId          INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    points          INTEGER NOT NULL,
    reason          TEXT NOT NULL,
    source          TEXT NOT NULL,
    sourceId        TEXT NOT NULL,
    idempotencyKey  TEXT NOT NULL UNIQUE,
    createdAt       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    token_hash  TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_user_roles_user_id ON "UserRole"(userId);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON "AuditLog"(createdAt);
CREATE INDEX IF NOT EXISTS idx_point_transactions_user_id
    ON "PointTransaction"(userId);
"""


def utcnow() -> datetime:
    return datetime.now(UTC)


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.database_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def _migrate_legacy_schema(conn: sqlite3.Connection) -> None:
    """Bring the previous auth schema in line with the shared model."""
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }

    if "users" in tables and "User" not in tables:
        conn.execute('ALTER TABLE users RENAME TO "User"')
        tables.remove("users")
        tables.add("User")

    if "User" not in tables:
        return

    columns = _column_names(conn, "User")
    renames = (
        ("full_name", "name"),
        ("date_of_birth", "birthDate"),
        ("created_at", "createdAt"),
    )
    for old, new in renames:
        if old in columns and new not in columns:
            conn.execute(f'ALTER TABLE "User" RENAME COLUMN "{old}" TO "{new}"')
            columns.remove(old)
            columns.add(new)

    if "branch" not in columns:
        conn.execute('ALTER TABLE "User" ADD COLUMN branch TEXT')


def init_db() -> None:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        _migrate_legacy_schema(conn)
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def get_db() -> Iterator[sqlite3.Connection]:
    """FastAPI dependency that yields a per-request SQLite connection."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
