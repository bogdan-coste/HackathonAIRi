"""SQLite persistence for the shared model and bearer-token sessions."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

from . import config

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

CREATE TABLE IF NOT EXISTS "DocumentTemplate" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    docType         TEXT NOT NULL CHECK (
                        docType IN (
                            'CONTRACT', 'FISA_VOLUNTARIAT', 'FISA_PROTECTIE',
                            'CERTIFICAT', 'RAPORT_ACTIVITATE'
                        )
                    ),
    version         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    filePath        TEXT NOT NULL,
    sha256Hash      TEXT NOT NULL,
    isCustomUpload  INTEGER NOT NULL DEFAULT 0,
    isActive        INTEGER NOT NULL DEFAULT 1,
    uploadedBy      INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt       TEXT NOT NULL,
    UNIQUE (docType, version)
);

CREATE TABLE IF NOT EXISTS "RegistryCounter" (
    year        INTEGER PRIMARY KEY,
    lastNumber  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS "GeneratedDocument" (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    userId              INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    templateId          INTEGER NOT NULL REFERENCES "DocumentTemplate"(id),
    templateVersion     INTEGER NOT NULL,
    docType             TEXT NOT NULL,
    registryYear        INTEGER NOT NULL,
    registrySequence    INTEGER NOT NULL,
    registryNumber      TEXT NOT NULL UNIQUE,
    contractDocumentId  INTEGER REFERENCES "GeneratedDocument"(id) ON DELETE SET NULL,
    filePath            TEXT NOT NULL,
    sha256Hash          TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'GENERATED' CHECK (
                            status IN ('DRAFT', 'GENERATED', 'SIGNED', 'ACTIVE', 'ENDED')
                        ),
    createdBy           INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "VolunteerHours" (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    userId                  INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    activityDate            TEXT NOT NULL,
    hours                   REAL NOT NULL CHECK (hours > 0),
    activityDescription     TEXT NOT NULL,
    responsibilities        TEXT NOT NULL DEFAULT '',
    competenciesAcquired    TEXT NOT NULL DEFAULT '',
    evaluation              TEXT NOT NULL DEFAULT '',
    loggedBy                INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt               TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "ParentalConsent" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    userId          INTEGER NOT NULL UNIQUE REFERENCES "User"(id) ON DELETE CASCADE,
    parentName      TEXT NOT NULL,
    parentCnp       TEXT NOT NULL DEFAULT '',
    parentContact   TEXT NOT NULL DEFAULT '',
    consentGiven    INTEGER NOT NULL DEFAULT 0,
    consentAt       TEXT,
    recordedBy      INTEGER REFERENCES "User"(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS "PolicySetting" (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updatedBy   INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    updatedAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "VolunteerOnboardingToken" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    token       TEXT NOT NULL UNIQUE,
    branch      TEXT CHECK (
                    branch IS NULL OR branch IN (
                        'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                        'PITESTI', 'BUZAU'
                    )
                ),
    createdBy   INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    usedBy      INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    usedAt      TEXT,
    createdAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "ExpenseClaim" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    userId      INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    branch      TEXT CHECK (
                    branch IS NULL OR branch IN (
                        'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                        'PITESTI', 'BUZAU'
                    )
                ),
    amount      REAL NOT NULL CHECK (amount > 0),
    description TEXT NOT NULL,
    iban        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'SUBMITTED' CHECK (
                    status IN ('SUBMITTED', 'APPROVED', 'PAID', 'REJECTED')
                ),
    approvedBy  INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    paidBy      INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt   TEXT NOT NULL,
    updatedAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "Course" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    branch      TEXT CHECK (
                    branch IS NULL OR branch IN (
                        'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                        'PITESTI', 'BUZAU'
                    )
                ),
    createdBy   INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "CourseRole" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    courseId    INTEGER NOT NULL REFERENCES "Course"(id) ON DELETE CASCADE,
    userId      INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    courseRole  TEXT NOT NULL CHECK (courseRole IN ('INSTRUCTOR', 'STUDENT')),
    assignedBy  INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt   TEXT NOT NULL,
    UNIQUE (courseId, userId)
);

CREATE TABLE IF NOT EXISTS "NewsArticle" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'DRAFT' CHECK (
                    status IN ('DRAFT', 'REVIEW', 'PUBLISHED')
                ),
    authorId    INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    reviewedBy  INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    publishedAt TEXT,
    createdAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "Event" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    eventDate   TEXT NOT NULL,
    branch      TEXT CHECK (
                    branch IS NULL OR branch IN (
                        'BUCURESTI', 'CLUJ_NAPOCA', 'TIMISOARA',
                        'PITESTI', 'BUZAU'
                    )
                ),
    qrCode      TEXT NOT NULL UNIQUE,
    createdBy   INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "EventCheckin" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    eventId     INTEGER NOT NULL REFERENCES "Event"(id) ON DELETE CASCADE,
    userId      INTEGER NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    scannedBy   INTEGER REFERENCES "User"(id) ON DELETE SET NULL,
    createdAt   TEXT NOT NULL,
    UNIQUE (eventId, userId)
);

CREATE VIRTUAL TABLE IF NOT EXISTS "DocumentSearchIndex" USING fts5(
    documentId UNINDEXED,
    registryNumber,
    docType,
    volunteerName,
    branch,
    content,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_user_roles_user_id ON "UserRole"(userId);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON "AuditLog"(createdAt);
CREATE INDEX IF NOT EXISTS idx_point_transactions_user_id
    ON "PointTransaction"(userId);
CREATE INDEX IF NOT EXISTS idx_document_template_active
    ON "DocumentTemplate"(docType, isActive);
CREATE INDEX IF NOT EXISTS idx_generated_document_user_id
    ON "GeneratedDocument"(userId);
CREATE INDEX IF NOT EXISTS idx_volunteer_hours_user_id
    ON "VolunteerHours"(userId);
"""

DEFAULT_POLICY_SETTINGS: tuple[tuple[str, str], ...] = (
    ("min_volunteer_age", "14"),
    ("parental_consent_under_age", "18"),
    ("gdpr_account_consent_under_age", "16"),
    ("termination_notice_days", "15"),
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def connect() -> sqlite3.Connection:
    # FastAPI runs sync dependencies and sync endpoints on a threadpool and may
    # hand each stage a different worker thread, so a connection created by
    # ``get_db`` can be used by another thread. Each connection still belongs to
    # exactly one request, so relaxing SQLite's thread affinity is safe here —
    # without it, concurrent requests intermittently fail with
    # "SQLite objects created in a thread can only be used in that same thread".
    conn = sqlite3.connect(
        config.settings.database_path,
        timeout=15,
        check_same_thread=False,
    )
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


def _seed_default_policies(conn: sqlite3.Connection) -> None:
    now = utcnow().isoformat()
    for key, value in DEFAULT_POLICY_SETTINGS:
        conn.execute(
            """
            INSERT OR IGNORE INTO "PolicySetting" (key, value, updatedAt)
            VALUES (?, ?, ?)
            """,
            (key, value, now),
        )


def init_db() -> None:
    config.settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        _migrate_legacy_schema(conn)
        conn.executescript(SCHEMA)
        _seed_default_policies(conn)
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
