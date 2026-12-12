"""Render a multi-page PDF from a combined layout.json and fields.json.

Example::

    uv run python scripts/render_user_pdf.py \\
      --document-dir data/layout_output/<document>

Loads ``layout.json`` and ``fields.json`` from ``--document-dir`` (legacy
``page_001``, ``page_002``, ... folders are also supported), renders each page,
fills the matched fields from the user resolved by the token, and merges
everything into one ``formular_<username>.pdf``.

Paste a token and press Enter. Press Enter with no token to quit.
"""

from __future__ import annotations

import argparse
import getpass
import importlib.util
import json
import sys
import unicodedata
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter

from hackathon.find_user import find_user_by_token

BASE_DIR = Path(__file__).resolve().parent
RENDERER_PATH = BASE_DIR / "render_pdf.py"


def _load_renderer() -> Callable[..., bytes]:
    spec = importlib.util.spec_from_file_location("render_pdf", RENDERER_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load renderer: {RENDERER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.render_pdf_from_layout


def _slugify(value: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", value)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in normalized)
    return "_".join(part for part in cleaned.split("_") if part)


def _split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    if len(parts) < 2:
        return full_name, ""
    return parts[-1], " ".join(parts[:-1])


def _sex_from_cnp(cnp: str) -> str:
    first = cnp[:1]
    if first in "13579":
        return "Masculin"
    if first in "2468":
        return "Feminin"
    return ""


def _user_values(user: dict[str, Any]) -> dict[str, str]:
    full_name = str(user.get("name") or "")
    nume, prenume = _split_name(full_name)
    sex = _sex_from_cnp(str(user.get("cnp") or ""))
    phone = str(user.get("phone") or "")
    email = str(user.get("email") or "")
    cnp = str(user.get("cnp") or "")
    birth_date = str(user.get("birthDate") or "")
    return {
        "nume": nume,
        "prenume": prenume,
        "sex": sex,
        "cnp": cnp,
        "telefon": phone,
        "email": email,
        "name": full_name,
        "full_name": full_name,
        "nume_si_prenume": full_name,
        "nume_prenume": full_name,
        "last_name": nume,
        "first_name": prenume,
        "gender": sex,
        "phone": phone,
        "data_nasterii": birth_date,
        "date_of_birth": birth_date,
        "birth_date": birth_date,
        "birthDate": birth_date,
    }


def _field_lookup_keys(field_key: str, prop: Any) -> list[str]:
    keys = [field_key, _slugify(field_key)]
    if isinstance(prop, dict):
        for label_key in ("title", "description", "raw_text"):
            label = prop.get(label_key)
            if label:
                keys.append(_slugify(str(label)))
    return list(dict.fromkeys(keys))


def _fit_to_schema(
    fields_schema: dict[str, Any] | None,
    candidates: dict[str, str],
) -> dict[str, str]:
    if not isinstance(fields_schema, dict):
        return candidates

    properties = fields_schema.get("properties")
    if not isinstance(properties, dict):
        return candidates

    values: dict[str, str] = {}
    for field_key, prop in properties.items():
        value = ""
        for lookup_key in _field_lookup_keys(str(field_key), prop):
            candidate = str(candidates.get(lookup_key, "") or "").strip()
            if candidate:
                value = candidate
                break

        if isinstance(prop, dict) and isinstance(prop.get("enum"), list):
            allowed = [str(option) for option in prop["enum"]]
            if value and value not in allowed:
                print(
                    f"warning: {field_key}={value!r} is not one of {allowed}; "
                    "leaving it blank.",
                    file=sys.stderr,
                )
                value = ""
        values[field_key] = value

    missing = [
        key
        for key in fields_schema.get("required", [])
        if not values.get(str(key))
    ]
    if missing:
        print(f"warning: no value for: {', '.join(missing)}", file=sys.stderr)
    return values


def _page_sort_key(path: Path) -> tuple[int, str]:
    suffix = path.name.rsplit("_", 1)[-1]
    try:
        return int(suffix), path.name
    except ValueError:
        return 10**9, path.name


def _discover_pages(document_dir: Path) -> list[Path]:
    """Legacy layout: page_*/ folders each holding layout.json + fields.json."""
    pages = [
        path
        for path in document_dir.glob("page_*")
        if (path / "layout.json").is_file() and (path / "fields.json").is_file()
    ]
    return sorted(pages, key=_page_sort_key)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _document_pages(document: Any) -> list[dict[str, Any]]:
    """Return page dicts from a combined document or a single page."""
    if isinstance(document, dict) and isinstance(document.get("pages"), list):
        return [page for page in document["pages"] if isinstance(page, dict)]
    if isinstance(document, list):
        return [page for page in document if isinstance(page, dict)]
    if isinstance(document, dict):
        return [document]
    return []


def _schemas_by_page(document: Any) -> tuple[dict[int, dict[str, Any]], dict[str, Any] | None]:
    """Map page numbers to schemas, plus a single-document fallback schema."""
    if not isinstance(document, dict):
        return {}, None
    if isinstance(document.get("properties"), dict):
        return {}, document

    schemas: dict[int, dict[str, Any]] = {}
    for index, raw_entry in enumerate(document.get("pages") or []):
        if not isinstance(raw_entry, dict):
            continue
        schema = raw_entry.get("fields")
        if not isinstance(schema, dict):
            continue
        page_number = raw_entry.get("page")
        key = page_number if isinstance(page_number, int) else index + 1
        schemas[key] = schema
    return schemas, None


def _build_jobs(
    layout_path: Path, fields_path: Path
) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """Pair each page layout with its Pydantic schema."""
    pages = _document_pages(_load_json(layout_path))
    schemas, fallback = _schemas_by_page(_load_json(fields_path))

    jobs: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for index, page in enumerate(pages):
        page_number = page.get("page")
        if not isinstance(page_number, int):
            page_number = index + 1
        jobs.append((page, schemas.get(page_number, fallback)))
    return jobs


def _legacy_jobs(document_dir: Path) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    jobs: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for page_dir in _discover_pages(document_dir):
        layout = _load_json(page_dir / "layout.json")
        fields_schema = _load_json(page_dir / "fields.json")
        if isinstance(layout, dict):
            jobs.append(
                (layout, fields_schema if isinstance(fields_schema, dict) else None)
            )
    return jobs


def _merge_pdfs(parts: list[bytes]) -> bytes:
    writer = PdfWriter()
    for part in parts:
        for page in PdfReader(BytesIO(part)).pages:
            writer.add_page(page)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _render_page(
    page: dict[str, Any],
    fields_schema: dict[str, Any] | None,
    candidates: dict[str, str],
    render_pdf: Callable[..., bytes],
    *,
    fill: bool = True,
    blank: bool = False,
) -> bytes:
    values = _fit_to_schema(fields_schema, candidates) if fill else {}
    return render_pdf(
        doc_json=page,
        field_values=values,
        fields_schema=fields_schema,
        blank=blank,
    )


def _read_token(interactive: bool) -> str | None:
    try:
        if interactive:
            return getpass.getpass("Token (empty to quit): ").strip() or None
        return sys.stdin.readline().strip() or None
    except (EOFError, KeyboardInterrupt):
        return None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Render one merged PDF from page_* layout folders, filled from "
            "the user resolved by a session token."
        ),
    )
    parser.add_argument(
        "--document-dir",
        type=Path,
        default=None,
        help=(
            "Folder containing combined layout.json + fields.json, or legacy "
            "page_001/ folders (e.g. data/layout_output/<document>)."
        ),
    )
    parser.add_argument(
        "--layout",
        type=Path,
        default=None,
        help=(
            "Single or combined layout.json when --document-dir is not used "
            "(required in that case)."
        ),
    )
    parser.add_argument(
        "--fields",
        type=Path,
        default=None,
        help=(
            "Single or combined fields.json when --document-dir is not used "
            "(required in that case)."
        ),
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=None,
        help="SQLite database path (default: DATABASE_PATH).",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="Optional JSON file with extra/override form field values.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            "Output PDF path (default: formular_<username>.pdf, or "
            "formular_blank.pdf with --blank)."
        ),
    )
    parser.add_argument(
        "--blank",
        action="store_true",
        help=(
            "Render the form without filling any values; no token is read. "
            "Defaults to formular_blank.pdf."
        ),
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()

    if args.document_dir is not None:
        if not args.document_dir.is_dir():
            print(f"error: document dir not found: {args.document_dir}", file=sys.stderr)
            return 1
        combined_layout = args.document_dir / "layout.json"
        combined_fields = args.document_dir / "fields.json"
        if combined_layout.is_file() and combined_fields.is_file():
            jobs = _build_jobs(combined_layout, combined_fields)
        else:
            jobs = _legacy_jobs(args.document_dir)
        if not jobs:
            print(
                "error: no combined layout.json/fields.json or legacy "
                f"page_* folders in {args.document_dir}",
                file=sys.stderr,
            )
            return 1
        output_dir = args.document_dir
    else:
        if args.layout is None or args.fields is None:
            print(
                "error: pass --document-dir, or both --layout and --fields.",
                file=sys.stderr,
            )
            return 1
        if not args.layout.is_file():
            print(f"error: layout not found: {args.layout}", file=sys.stderr)
            return 1
        if not args.fields.is_file():
            print(f"error: fields schema not found: {args.fields}", file=sys.stderr)
            return 1
        jobs = _build_jobs(args.layout, args.fields)
        if not jobs:
            print(f"error: no pages found in {args.layout}", file=sys.stderr)
            return 1
        output_dir = args.layout.parent

    if not RENDERER_PATH.is_file():
        print(f"error: renderer not found: {RENDERER_PATH}", file=sys.stderr)
        return 1

    overrides: dict[str, str] = {}
    if args.data is not None:
        if not args.data.is_file():
            print(f"error: data file not found: {args.data}", file=sys.stderr)
            return 1
        loaded = json.loads(args.data.read_text(encoding="utf-8"))
        overrides = {
            _slugify(str(key)): str(value) for key, value in loaded.items()
        }

    render_pdf = _load_renderer()

    if args.blank:
        parts = [
            _render_page(page, fields_schema, {}, render_pdf, fill=False, blank=True)
            for page, fields_schema in jobs
        ]
        pdf_bytes = parts[0] if len(parts) == 1 else _merge_pdfs(parts)
        output = args.output or (output_dir / "formular_blank.pdf")
        if output.exists() and output.is_dir():
            output = output / "formular_blank.pdf"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf_bytes)
        print(f"Rendered blank {output} ({len(parts)} page(s))")
        return 0

    interactive = sys.stdin.isatty()
    if interactive:
        print(
            f"Ready to render {len(jobs)} page(s). Paste a session token. "
            "Press Enter with no token to quit."
        )

    while True:
        token = _read_token(interactive)
        if token is None:
            break

        try:
            user = find_user_by_token(token, database_path=args.database)
        except (FileNotFoundError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            continue

        if user is None:
            print(
                "No user found for that token (unknown or expired session).",
                file=sys.stderr,
            )
            continue

        candidates = _user_values(user)
        candidates.update(overrides)

        parts = [
            _render_page(page, fields_schema, candidates, render_pdf)
            for page, fields_schema in jobs
        ]
        pdf_bytes = parts[0] if len(parts) == 1 else _merge_pdfs(parts)

        output = args.output or (
            output_dir / f"formular_{user['username']}.pdf"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf_bytes)
        print(
            f"Rendered {output} for {user['name']} <{user['email']}> "
            f"({len(parts)} page(s))",
            file=sys.stderr if interactive else sys.stdout,
        )

        if not interactive:
            break

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
