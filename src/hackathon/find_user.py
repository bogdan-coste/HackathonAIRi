"""Look up a user by session token.

This module is independent of the HTTP endpoints: it reads the SQLite
database directly. Import :func:`find_user_by_token` wherever a raw session
token needs to be resolved to an account, or run it from the console::

    uv run python -m hackathon.find_user <token>
    uv run python src/hackathon/find_user.py <token>
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from hackathon.api.core import config
from hackathon.api.core.database import utcnow
from hackathon.api.core.security import hash_token


def find_user_by_token(
    token: str,
    *,
    database_path: str | Path | None = None,
    include_expired: bool = False,
) -> dict[str, Any] | None:
    """Return the account bound to ``token``, or ``None`` if there is no match.

    Args:
        token: Raw session token, as returned by ``/auth/login``.
        database_path: SQLite file to query; defaults to ``DATABASE_PATH``.
        include_expired: Match expired sessions as well, for debugging.

    Raises:
        ValueError: if the token is empty.
        FileNotFoundError: if the SQLite database does not exist.

    Returns:
        A dict with the user's profile fields (never the password hash) and
        ``session_expires_at``, or ``None``.
    """
    token = token.strip()
    if not token:
        raise ValueError("Token must not be empty.")

    db_path = Path(database_path) if database_path is not None else config.settings.database_path
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    query = """
        SELECT
            "User".id,
            "User".username,
            "User".email,
            "User".phone,
            "User".name,
            "User".cnp,
            "User".id_document_series,
            "User".id_document_number,
            "User".address,
            "User".birthDate,
            "User".branch,
            "User".is_minor,
            "User".createdAt AS account_created_at,
            sessions.expires_at AS session_expires_at
        FROM sessions
        JOIN "User" ON "User".id = sessions.user_id
        WHERE sessions.token_hash = ?
    """
    parameters: list[str] = [hash_token(token)]
    if not include_expired:
        query += " AND sessions.expires_at > ?"
        parameters.append(utcnow().isoformat())
    query += " LIMIT 1"

    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(query, parameters).fetchone()
        roles = []
        if row is not None:
            roles = [
                dict(role_row)
                for role_row in connection.execute(
                    """
                    SELECT id, role, branch FROM "UserRole"
                    WHERE userId = ? ORDER BY id
                    """,
                    (row["id"],),
                ).fetchall()
            ]
    finally:
        connection.close()

    if row is None:
        return None

    user = dict(row)
    user["is_minor"] = bool(user["is_minor"])
    user["branch"] = user["branch"] or None
    user["roles"] = roles
    return user


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Find the user bound to a session token.",
    )
    parser.add_argument("token", help="Raw session token from /auth/login.")
    args = parser.parse_args()

    try:
        user = find_user_by_token(args.token)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if user is None:
        print("No user found for that token.", file=sys.stderr)
        return 1

    print(json.dumps(user, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
