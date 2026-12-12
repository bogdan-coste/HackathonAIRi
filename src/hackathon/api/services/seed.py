"""Seed demo users for every shared role, plus two minors.

Run from the repository root::

    uv run python -m hackathon.api.services.seed

The seed is idempotent: existing @example.com accounts are reused and missing
roles are added. All demo accounts use the password ``Parola12345``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from ..core import validation
from ..core.database import connect, init_db, utcnow
from ..core.security import hash_password
from ..models.domain import Branch, Role

SEED_PASSWORD = "Parola12345"


@dataclass(frozen=True)
class SeedAccount:
    email: str
    name: str
    username: str
    phone: str
    cnp: str
    id_document_number: str
    birth_date: date
    branch: str | None
    role: str
    role_branch: str


def _years_ago(years: int) -> date:
    today = date.today()
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 February -> use 28 February
        return today.replace(year=today.year - years, day=28)


def _accounts() -> list[SeedAccount]:
    entries = [
        (
            "admin@example.com",
            "Admin Example",
            "admin",
            Role.ADMIN,
            date(1985, 5, 20),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "coordonator.cluj@example.com",
            "Coordonator Cluj",
            "coordonator.cluj",
            Role.COORDONATOR_FILIALA,
            date(1988, 3, 14),
            Branch.CLUJ_NAPOCA,
            Branch.CLUJ_NAPOCA.value,
        ),
        (
            "responsabil.voluntari@example.com",
            "Responsabil Voluntari",
            "responsabil.voluntari",
            Role.RESPONSABIL_VOLUNTARI,
            date(1987, 7, 9),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "financiar@example.com",
            "Financiar Example",
            "financiar",
            Role.FINANCIAR,
            date(1986, 11, 2),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "editor.curs@example.com",
            "Editor Curs",
            "editor.curs",
            Role.EDITOR_CURS,
            date(1991, 2, 18),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "editor.stiri@example.com",
            "Editor Stiri",
            "editor.stiri",
            Role.EDITOR_STIRI,
            date(1992, 6, 30),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "staff.eveniment@example.com",
            "Staff Eveniment",
            "staff.eveniment",
            Role.STAFF_EVENIMENT,
            date(1994, 9, 12),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "voluntar@example.com",
            "Voluntar Example",
            "voluntar",
            Role.VOLUNTAR,
            date(2000, 4, 25),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "participant@example.com",
            "Participant Example",
            "participant",
            Role.PARTICIPANT,
            date(2001, 8, 8),
            Branch.CLUJ_NAPOCA,
            "",
        ),
        (
            "minor15@example.com",
            "Minor Fifteen",
            "minor15",
            Role.PARTICIPANT,
            _years_ago(15),
            Branch.CLUJ_NAPOCA,
            Branch.CLUJ_NAPOCA.value,
        ),
        (
            "minor17@example.com",
            "Minor Seventeen",
            "minor17",
            Role.VOLUNTAR,
            _years_ago(17),
            Branch.CLUJ_NAPOCA,
            Branch.CLUJ_NAPOCA.value,
        ),
    ]

    accounts: list[SeedAccount] = []
    for index, (
        email,
        name,
        username,
        role,
        birth_date,
        branch,
        role_branch,
    ) in enumerate(entries, start=1):
        accounts.append(
            SeedAccount(
                email=email,
                name=name,
                username=username,
                phone=f"+4072000{index:04d}",
                cnp=f"1900101{index:06d}",
                id_document_number=f"{200000 + index:06d}",
                birth_date=birth_date,
                branch=branch.value if branch else None,
                role=role.value,
                role_branch=role_branch,
            )
        )
    return accounts


def seed_demo_data(db: sqlite3.Connection) -> list[str]:
    """Insert the demo accounts and roles. Returns newly created emails."""
    created: list[str] = []
    for account in _accounts():
        row = db.execute(
            'SELECT id FROM "User" WHERE email = ?',
            (account.email,),
        ).fetchone()

        if row is None:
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
                    account.email,
                    account.name,
                    account.birth_date.isoformat(),
                    account.branch,
                    utcnow().isoformat(),
                    account.username,
                    account.phone,
                    hash_password(SEED_PASSWORD),
                    account.cnp,
                    "RR",
                    account.id_document_number,
                    "Str. Exemplu 1, Cluj-Napoca, Cluj",
                    int(validation.is_minor(account.birth_date)),
                ),
            )
            user_id = int(cursor.lastrowid or 0)
            created.append(account.email)
        else:
            user_id = int(row["id"])

        db.execute(
            'INSERT OR IGNORE INTO "UserRole" (userId, role, branch) VALUES (?, ?, ?)',
            (user_id, account.role, account.role_branch),
        )

    db.commit()
    return created


def main() -> int:
    init_db()
    db = connect()
    try:
        created = seed_demo_data(db)
    finally:
        db.close()

    print(f"Seed complete: {len(created)} new user(s), {len(_accounts())} total.")
    for account in _accounts():
        print(f"  {account.email:38} {account.role:24} branch={account.branch or '-'}")
    print(f"\nDemo password for every account: {SEED_PASSWORD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
