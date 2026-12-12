"""FastAPI application entry point."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from .admin import router as admin_router
from .auth import DbConnection
from .auth import router as auth_router
from .chat import router as chat_router
from .config import settings
from .database import connect, init_db
from .documents import router as documents_router
from .domain import Branch, Role
from .layout import router as layout_router
from .pdf_engine import backfill_search_index, ensure_default_templates
from .platform import router as platform_router
from .points import router as points_router
from .schemas import HealthResponse, MetaConfigResponse


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    db = connect()
    try:
        ensure_default_templates(db)
        backfill_search_index(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Hackathon API",
    version="0.1.0",
    description=(
        "Signup and login backend. Users register with their full name, CNP, "
        "identity document, residential address, date of birth, email, phone, "
        "username and password. Data is stored in SQLite."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(admin_router)
app.include_router(points_router)
app.include_router(layout_router)
app.include_router(documents_router)
app.include_router(platform_router)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["meta"],
    summary="Health check",
)
def health(db: DbConnection) -> HealthResponse:
    try:
        db.execute("SELECT 1").fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable.",
        ) from exc
    return HealthResponse(status="ok", database="ok")


@app.get(
    "/meta/config",
    response_model=MetaConfigResponse,
    tags=["meta"],
    summary="Get shared enums and public configuration",
)
def meta_config() -> MetaConfigResponse:
    return MetaConfigResponse(
        branches=list(Branch),
        roles=list(Role),
        minimum_signup_age=settings.minimum_signup_age,
        demo_mode=settings.demo_mode,
    )
