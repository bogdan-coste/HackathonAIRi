"""Shared helpers for platform role endpoints."""

from __future__ import annotations

import sqlite3

from ...models.domain import (
    Role,
    list_user_roles,
    user_has_role,
)


def _branch_scope(db: sqlite3.Connection, user_id: int, role: Role) -> set[str] | None:
    """Return None for all branches (or ADMIN), or the set of branches for a scoped role."""
    if user_has_role(db, user_id, Role.ADMIN):
        return None
    entries = [r for r in list_user_roles(db, user_id) if r["role"] == role.value]
    if not entries:
        return set()
    if any(r["branch"] is None for r in entries):
        return None
    return {str(r["branch"]) for r in entries if r["branch"]}
