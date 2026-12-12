"""Normalization and validation helpers for Romanian identity data."""

from __future__ import annotations

import re
from datetime import date

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_CNP_RE = re.compile(r"^\d{13}$")
_DOCUMENT_SERIES_RE = re.compile(r"^[A-Z0-9]{2}$")
_DOCUMENT_NUMBER_RE = re.compile(r"^[A-Z0-9]{6,9}$")



def normalize_full_name(value: str) -> str:
    return " ".join(value.split())


def normalize_cnp(value: str) -> str:
    return re.sub(r"[\s-]", "", value)


def normalize_document_series(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value).upper()


def normalize_document_number(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value).upper()


def normalize_phone(value: str) -> str:
    """Best-effort normalization to E.164, assuming Romanian numbers by default."""
    digits = re.sub(r"\D", "", value)
    if not digits:
        return ""
    if value.strip().startswith("+"):
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    if digits.startswith("0"):
        return "+40" + digits[1:]
    if digits.startswith("40") and len(digits) == 11:
        return "+" + digits
    return digits


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(value))


def is_valid_phone(value: str) -> bool:
    return bool(_PHONE_RE.fullmatch(value))


def is_valid_document_series(value: str) -> bool:
    return bool(_DOCUMENT_SERIES_RE.fullmatch(value))


def is_valid_document_number(value: str) -> bool:
    return bool(_DOCUMENT_NUMBER_RE.fullmatch(value))


def is_valid_cnp(value: str) -> bool:
    """Return whether ``value`` is 13 digits, without checksum validation."""
    return bool(_CNP_RE.fullmatch(value))


def age_on(birth_date: date, today: date | None = None) -> int:
    reference = today or date.today()
    had_birthday = (reference.month, reference.day) >= (birth_date.month, birth_date.day)
    return reference.year - birth_date.year - (0 if had_birthday else 1)


def is_minor(birth_date: date, today: date | None = None) -> bool:
    return age_on(birth_date, today) < 18


def mask_cnp(value: str) -> str:
    if len(value) < 7:
        return "****"
    return f"{value[:3]}******{value[-4:]}"


def mask_id_document(series: str, number: str) -> tuple[str, str]:
    masked_num = f"****{number[-2:]}" if len(number) >= 2 else "****"
    return "**", masked_num


def mask_address(value: str) -> str:
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if len(parts) >= 2:
        return f"***, {parts[-1]}"
    return "***"


def mask_iban(value: str) -> str:
    compact = re.sub(r"\s+", "", value).upper()
    if len(compact) < 8:
        return "****"
    return f"{compact[:4]} **** {compact[-4:]}"
