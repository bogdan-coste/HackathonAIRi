"""Platform role endpoints grouped by feature."""

from __future__ import annotations

from fastapi import APIRouter

from . import courses, events, expenses, games, news

router = APIRouter()
router.include_router(expenses.router, prefix="/platform", tags=["platform"])
router.include_router(courses.router, prefix="/platform", tags=["platform"])
router.include_router(news.router, prefix="/platform", tags=["platform"])
router.include_router(events.router, prefix="/platform", tags=["platform"])
router.include_router(games.router, prefix="/platform", tags=["platform"])
