"""Platform role endpoints grouped by feature."""

from __future__ import annotations

from fastapi import APIRouter

from . import events

router = APIRouter()
router.include_router(events.router, prefix="/platform", tags=["platform"])
