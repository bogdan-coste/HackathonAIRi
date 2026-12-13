"""Status-only account tools for the signed-in user.

Tools never return records, identifiers, or the user id. They only report a
coarse status (``authenticated``, ``found``, ``empty``, ...). The user id lives
in a per-request ``principal`` mapping captured by the tool closures, so it is
never part of the graph state, tool arguments, tool output, or model prompt.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from typing import Any

from langchain_core.tools import BaseTool, tool

from ..api.core.database import connect


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


def _user_id(principal: MutableMapping[str, int | None]) -> int | None:
    return principal.get("user_id")


def build_account_tools(principal: MutableMapping[str, int | None]) -> list[BaseTool]:
    """Build the status-only tools for one request.

    ``principal`` is populated by the graph's ``identify`` node. The tools read
    it directly; it is never placed in the graph state or returned to the model.
    """

    @tool
    def check_account() -> str:
        """Report whether the session is authenticated. Returns a status only, no data."""
        return _json(
            {"status": "authenticated" if _user_id(principal) is not None else "anonymous"}
        )

    @tool
    def check_profile() -> str:
        """Check whether the signed-in user has a profile record. Returns a status only."""
        user_id = _user_id(principal)
        if user_id is None:
            return _json({"status": "unauthenticated"})
        try:
            with _db() as db:
                row = db.execute('SELECT 1 FROM "User" WHERE id = ?', (user_id,)).fetchone()
        except sqlite3.Error:
            return _json({"status": "error"})
        return _json({"status": "found" if row is not None else "not_found"})

    @tool
    def check_points() -> str:
        """Check whether the signed-in user has point transactions. Returns a status only."""
        user_id = _user_id(principal)
        if user_id is None:
            return _json({"status": "unauthenticated"})
        try:
            with _db() as db:
                row = db.execute(
                    'SELECT 1 FROM "PointTransaction" WHERE userId = ? LIMIT 1',
                    (user_id,),
                ).fetchone()
        except sqlite3.Error:
            return _json({"status": "error"})
        return _json({"status": "found" if row is not None else "empty"})

    @tool
    def check_documents() -> str:
        """Check whether the signed-in user has generated documents. Returns a status only."""
        user_id = _user_id(principal)
        if user_id is None:
            return _json({"status": "unauthenticated"})
        try:
            with _db() as db:
                row = db.execute(
                    'SELECT 1 FROM "GeneratedDocument" WHERE userId = ? LIMIT 1',
                    (user_id,),
                ).fetchone()
        except sqlite3.Error:
            return _json({"status": "error"})
        return _json({"status": "found" if row is not None else "empty"})

    @tool
    def check_volunteer_hours() -> str:
        """Check whether the signed-in user has logged volunteer hours. Returns a status only."""
        user_id = _user_id(principal)
        if user_id is None:
            return _json({"status": "unauthenticated"})
        try:
            with _db() as db:
                row = db.execute(
                    'SELECT 1 FROM "VolunteerHours" WHERE userId = ? LIMIT 1',
                    (user_id,),
                ).fetchone()
        except sqlite3.Error:
            return _json({"status": "error"})
        return _json({"status": "found" if row is not None else "empty"})

    return [
        check_account,
        check_profile,
        check_points,
        check_documents,
        check_volunteer_hours,
    ]
