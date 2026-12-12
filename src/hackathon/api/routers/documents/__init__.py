"""Document endpoints grouped by workflow."""

from __future__ import annotations

from fastapi import APIRouter

from . import consent, generation, hours, library, policies, templates, volunteers

router = APIRouter()
router.include_router(volunteers.router, prefix="/documents", tags=["documents"])
router.include_router(templates.router, prefix="/documents", tags=["documents"])
router.include_router(generation.router, prefix="/documents", tags=["documents"])
router.include_router(library.router, prefix="/documents", tags=["documents"])
router.include_router(hours.router, prefix="/documents", tags=["documents"])
router.include_router(consent.router, prefix="/documents", tags=["documents"])
router.include_router(policies.router, prefix="/documents", tags=["documents"])
