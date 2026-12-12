"""Reproduce a document's layout with the cached PP-StructureV3 models.

The script runs layout detection, OCR, and structure reconstruction, then
writes per-page output:

- ``layout.json``: detected blocks with labels, bounding boxes, reading order,
  and extracted content.
- ``fields.json``: Pydantic JSON Schema generated dynamically from the form fields.
- ``document.md``: Markdown reconstruction of the page.
- ``layout_order.png``: annotated page with block colors and reading order.
- ``layout_boxes.png`` / ``ocr_boxes.png``: detection visualizations.

Usage::

    uv run python data/models/reproduce_layout.py path/to/document.png
    uv run python data/models/reproduce_layout.py path/to/document.pdf
    uv run python data/models/reproduce_layout.py scan.jpg -o data/layout_output/scan
"""

from __future__ import annotations

import argparse
import functools
import json
import keyword
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any, Literal

# Paddle 3.3 can crash in its oneDNN (MKLDNN) CPU path on Windows with
# "ConvertPirAttribute2RuntimeAttribute not support". Disabling the default
# MKLDNN run mode avoids that path. Must be set before paddleocr is imported.
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "0")

# PaddleX tries to load its bundled PingFang font for annotated images, which
# can fail on Windows. Use an installed font instead. Must also be set before
# paddleocr is imported.
if "PADDLE_PDX_LOCAL_FONT_FILE_PATH" not in os.environ:
    for font_path in (
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    ):
        if font_path.is_file():
            os.environ["PADDLE_PDX_LOCAL_FONT_FILE_PATH"] = str(font_path)
            break

from PIL import Image
from pydantic import BaseModel, Field, create_model

PIPELINE_LOCK = threading.Lock()

LAYOUT_MODEL = "PP-DocLayout-M"
TEXT_DETECTION_MODEL = "PP-OCRv5_mobile_det"
TEXT_RECOGNITION_MODEL = "latin_PP-OCRv5_mobile_rec"

IMAGE_NAMES = {
    "layout_order_res": "layout_order.png",
    "layout_det_res": "layout_boxes.png",
    "overall_ocr_res": "ocr_boxes.png",
}

RADIO_TOKENS = {"masculin", "feminin", "da", "nu"}

DOCUMENT_SUFFIXES = {".docx", ".doc", ".odt", ".rtf"}


def _find_soffice() -> str | None:
    override = os.getenv("SOFFICE_PATH")
    if override and Path(override).is_file():
        return override

    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found

    candidates = [
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
        Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
        Path("/usr/bin/soffice"),
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _convert_with_soffice(source: Path, output_dir: Path) -> Path:
    soffice = _find_soffice()
    if soffice is None:
        raise RuntimeError(
            "LibreOffice (soffice) was not found. Install it or set SOFFICE_PATH."
        )

    target = output_dir / f"{source.stem}.pdf"
    target.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="lo-profile-") as profile:
        profile_uri = Path(profile).resolve().as_uri()
        command = [
            soffice,
            f"-env:UserInstallation={profile_uri}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(output_dir),
            str(source.resolve()),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )

    if result.returncode != 0 or not target.is_file():
        details = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(
            f"LibreOffice could not convert {source.name} to PDF"
            + (f": {details}" if details else ".")
        )
    return target


def _convert_with_word(source: Path, output_dir: Path) -> Path:
    try:
        import win32com.client  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Word conversion is unavailable (pywin32 is not installed)."
        ) from exc

    target = output_dir / f"{source.stem}.pdf"
    target.unlink(missing_ok=True)
    word = None
    document = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        document = word.Documents.Open(str(source.resolve()))
        document.SaveAs(str(target.resolve()), FileFormat=17)  # wdFormatPDF
    finally:
        if document is not None:
            document.Close(False)
        if word is not None:
            word.Quit()

    if not target.is_file():
        raise RuntimeError(f"Word could not convert {source.name} to PDF.")
    return target


def convert_to_pdf(source: Path, output_dir: Path) -> Path:
    """Convert a Word/ODT/RTF document to PDF, returning the PDF path."""
    if source.suffix.lower() not in DOCUMENT_SUFFIXES:
        return source

    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        pdf_path = _convert_with_soffice(source, output_dir)
        print(f"Converted with LibreOffice: {pdf_path}")
        return pdf_path
    except RuntimeError as soffice_error:
        print(f"LibreOffice conversion failed: {soffice_error}", file=sys.stderr)
        try:
            pdf_path = _convert_with_word(source, output_dir)
            print(f"Converted with Microsoft Word: {pdf_path}")
            return pdf_path
        except Exception as word_error:  # report both failures
            raise RuntimeError(
                "Could not convert the document to PDF. "
                f"LibreOffice: {soffice_error} Word: {word_error}"
            ) from word_error


def build_pipeline() -> Any:
    """Load the same models cached by ``download_models.py``."""
    from paddleocr import PPStructureV3

    return PPStructureV3(
        layout_detection_model_name=LAYOUT_MODEL,
        text_detection_model_name=TEXT_DETECTION_MODEL,
        text_recognition_model_name=TEXT_RECOGNITION_MODEL,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_table_recognition=True,
        use_formula_recognition=False,
        use_chart_recognition=False,
        use_seal_recognition=False,
        use_region_detection=False,
    )


@functools.lru_cache(maxsize=1)
def get_pipeline() -> Any:
    """Return a cached singleton PP-StructureV3 pipeline for API requests."""
    return build_pipeline()


def _slugify_label(label: str) -> str:
    """Convert a label like 'Data nașterii:' -> 'data_nasterii'."""
    normalized = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in normalized)
    slug = "_".join(part for part in cleaned.split("_") if part) or "field"
    if slug[0].isdigit():
        slug = f"field_{slug}"
    if keyword.iskeyword(slug):
        slug = f"{slug}_field"
    return slug


def _to_pascal_case(name: str) -> str:
    """Convert a stem like 'capture_form' -> 'CaptureForm'."""
    parts = re.split(r"[^a-zA-Z0-9]+", name)
    cleaned = "".join(p.capitalize() for p in parts if p) or "Document"
    if not cleaned[0].isalpha():
        cleaned = f"Form{cleaned}"
    return cleaned


def build_dynamic_pydantic_model(
    layout: dict[str, Any],
    model_name: str = "DocumentForm",
) -> type[BaseModel]:
    """Build a Pydantic BaseModel class in memory from detected OCR fields."""
    ocr_raw = layout.get("overall_ocr_res")
    ocr: dict[str, Any] = ocr_raw if isinstance(ocr_raw, dict) else {}
    texts = ocr.get("rec_texts") or []

    radio_choices: list[str] = []
    raw_fields: list[tuple[int, str, str, str, int]] = []

    for idx, text in enumerate(texts):
        clean_text = " ".join(str(text).split()).strip()
        if not clean_text or len(clean_text) <= 1:
            continue

        if clean_text.lower() in RADIO_TOKENS:
            if clean_text not in radio_choices:
                radio_choices.append(clean_text)
            continue

        if clean_text.endswith(":") and len(clean_text) > 2:
            raw_label = clean_text[:-1].strip()
            field_key = _slugify_label(raw_label)
            extra_lines = 2 if len(raw_label) > 35 else 0
            raw_fields.append((idx, field_key, raw_label, clean_text, extra_lines))

    field_definitions: dict[str, Any] = {}
    for idx, field_key, raw_label, clean_text, extra_lines in raw_fields:
        key = field_key if field_key not in field_definitions else f"{field_key}_{idx}"

        if field_key == "sex" and radio_choices:
            py_type: Any = Literal[tuple(radio_choices)]
        else:
            py_type = str

        field_definitions[key] = (
            py_type,
            Field(
                ...,
                description=raw_label,
                json_schema_extra={
                    "raw_text": clean_text,
                    "extra_lines": extra_lines,
                },
            ),
        )

    return create_model(model_name, **field_definitions)


def _page_number(result: Any, fallback: int) -> int:
    index = result.get("page_index") if hasattr(result, "get") else None
    if isinstance(index, int):
        return index + 1
    if isinstance(index, (list, tuple)) and index and isinstance(index[0], int):
        return index[0] + 1
    return fallback


def _write_image(image: Any, path: Path) -> None:
    if isinstance(image, Image.Image):
        image.save(path)
    else:
        import cv2
        import numpy as np

        cv2.imwrite(str(path), np.asarray(image))


def save_page(result: Any, page_dir: Path) -> None:
    """Write layout.json, Pydantic JSON Schema (fields.json), Markdown, and images."""
    page_dir.mkdir(parents=True, exist_ok=True)

    layout = result.json
    if isinstance(layout, dict) and "res" in layout:
        layout = layout["res"]
    (page_dir / "layout.json").write_text(
        json.dumps(layout, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if isinstance(layout, dict):
        model_name = f"{_to_pascal_case(page_dir.parent.name)}Form"
        dynamic_model = build_dynamic_pydantic_model(layout, model_name=model_name)
        pydantic_schema = dynamic_model.model_json_schema()
        (page_dir / "fields.json").write_text(
            json.dumps(pydantic_schema, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    markdown = result.markdown
    markdown_text = (
        markdown.get("markdown_texts", "")
        if isinstance(markdown, dict)
        else str(markdown)
    )
    (page_dir / "document.md").write_text(markdown_text, encoding="utf-8")

    result.save_to_markdown(str(page_dir))
    for extra_markdown in page_dir.glob("*.md"):
        if extra_markdown.name != "document.md":
            extra_markdown.unlink()

    try:
        images = result.img
    except Exception as exc:  # noqa: BLE001 - keep JSON/Markdown if rendering fails
        print(f"warning: could not render layout images: {exc}", file=sys.stderr)
    else:
        for key, image in images.items():
            _write_image(image, page_dir / IMAGE_NAMES.get(key, f"{key}.png"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproduce a document's layout using PP-StructureV3.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Image, PDF, or Word/ODT/RTF document to process.",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Directory for the results. Defaults to "
            "data/layout_output/<input-stem>."
        ),
    )
    args = parser.parse_args()

    if not args.input.is_file():
        parser.error(f"input file not found: {args.input}")

    output_dir = args.output_dir or Path("data") / "layout_output" / args.input.stem
    output_dir.mkdir(parents=True, exist_ok=True)

    source_path = args.input
    if source_path.suffix.lower() in DOCUMENT_SUFFIXES:
        print(f"Converting {source_path.name} to PDF...")
        try:
            source_path = convert_to_pdf(source_path, output_dir)
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    print("Loading layout models from the local cache...")
    pipeline = build_pipeline()

    print(f"Processing {source_path}...")
    results = pipeline.predict(str(source_path))
    if not results:
        print("No pages were detected in the input document.", file=sys.stderr)
        return 1

    for fallback, result in enumerate(results, start=1):
        page_number = _page_number(result, fallback)
        page_dir = output_dir / f"page_{page_number:03d}"
        save_page(result, page_dir)

        blocks = result.get("parsing_res_list", [])
        print(f"\nPage {page_number}: {len(blocks)} layout blocks")
        print(f"Output: {page_dir}")
        for path in sorted(page_dir.iterdir()):
            if path.is_file():
                print(f"  - {path.name}")
            elif path.is_dir():
                print(f"  - {path.name}/")

    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
