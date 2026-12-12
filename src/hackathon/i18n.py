"""Lightweight JSON-based i18n helper (Romanian default, English supported)."""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
SUPPORTED_LANGS = ("ro", "en")
DEFAULT_LANG = "ro"


@functools.lru_cache(maxsize=4)
def _load_catalog(lang: str) -> dict[str, str]:
    code = lang if lang in SUPPORTED_LANGS else DEFAULT_LANG
    path = LOCALES_DIR / f"{code}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def t(key: str, lang: str = DEFAULT_LANG, **kwargs: Any) -> str:
    catalog = _load_catalog(lang)
    template = catalog.get(key) or _load_catalog(DEFAULT_LANG).get(key, key)
    return template.format(**kwargs) if kwargs else template
