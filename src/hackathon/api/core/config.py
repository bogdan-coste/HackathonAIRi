"""Runtime configuration, loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env before reading any setting so the API honours local overrides the
# same way the Streamlit client already does.
load_dotenv()

DEFAULT_DATABASE_PATH = Path("data") / "hackathon.db"

# Browser origins of the React/Vite workspace (``frontend/``) plus the legacy
# Streamlit client. These are the defaults so the new UI works out of the box
# without having to set ALLOWED_ORIGINS for local development.
DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8501",
    "http://127.0.0.1:8501",
)


def _int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}, got {value}")
    return value


def _origins_env(name: str, default: str) -> tuple[str, ...]:
    raw = os.getenv(name, default)
    origins = tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    return origins or ("*",)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    database_path: Path
    session_ttl_days: int
    minimum_signup_age: int
    allowed_origins: tuple[str, ...]
    demo_mode: bool


def load_settings() -> Settings:
    return Settings(
        database_path=Path(os.getenv("DATABASE_PATH", str(DEFAULT_DATABASE_PATH))),
        session_ttl_days=_int_env("SESSION_TTL_DAYS", 7, minimum=1),
        minimum_signup_age=_int_env("MINIMUM_SIGNUP_AGE", 18, minimum=0),
        allowed_origins=_origins_env(
            "ALLOWED_ORIGINS", ",".join(DEFAULT_ALLOWED_ORIGINS)
        ),
        demo_mode=_bool_env("DEMO_MODE", True),
    )


settings = load_settings()
