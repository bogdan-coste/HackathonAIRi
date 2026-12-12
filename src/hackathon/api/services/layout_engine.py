"""Layout analysis engine backed by cached PP-StructureV3 models.

Runs layout detection, OCR, and reading-order reconstruction, then writes both
per-page and combined artifacts:

- ``layout.json``: normalized blocks, OCR lines, regions, plus the raw model
  results needed by ``scripts/render_pdf.py``.
- ``fields.json``: Pydantic JSON Schema generated dynamically from detected
  form labels.
- ``document.md``: Markdown reconstruction of the page.
- ``layout_order.png`` / ``layout_boxes.png`` / ``ocr_boxes.png``: annotations.

The combined ``layout.json``/``fields.json`` written by :func:`save_document`
are the format consumed by ``scripts/render_user_pdf.py``.

Usage::

    uv run python -m hackathon.api.services.layout_engine path/to/document.pdf
    uv run python -m hackathon.api.services.layout_engine scan.jpg -o out/scan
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
from collections.abc import Mapping, Sequence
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


# --------------------------------------------------------------------------- #
# Conversion helpers
# --------------------------------------------------------------------------- #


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


# --------------------------------------------------------------------------- #
# Pipeline
# --------------------------------------------------------------------------- #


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


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    number = _safe_float(value)
    return int(number) if number is not None else default


def _round2(value: Any) -> float:
    number = _safe_float(value)
    return round(number, 2) if number is not None else 0.0


def _dimension(value: Any) -> int | float | None:
    """Keep integral dimensions as ints; round fractional points to 2 decimals."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    number = _safe_float(value)
    if number is None:
        return None
    return int(number) if number.is_integer() else round(number, 2)


def _bbox(value: Any) -> list[float] | None:
    """Normalize an ``[x0, y0, x1, y1]`` sequence."""
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or len(value) < 4:
        return None
    coordinates = [_safe_float(part) for part in value[:4]]
    if any(coordinate is None for coordinate in coordinates):
        return None
    return [round(float(coordinate), 2) for coordinate in coordinates]  # type: ignore[arg-type]


def _polygon_bbox(polygon: Any) -> list[float] | None:
    """Compute the bounding box of an OCR polygon (list of points)."""
    if not isinstance(polygon, Sequence) or isinstance(polygon, (str, bytes)):
        return None
    xs: list[float] = []
    ys: list[float] = []
    for point in polygon:
        if not isinstance(point, Sequence) or isinstance(point, (str, bytes)) or len(point) < 2:
            continue
        x = _safe_float(point[0])
        y = _safe_float(point[1])
        if x is None or y is None:
            continue
        xs.append(x)
        ys.append(y)
    if not xs or not ys:
        return None
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]


def build_page_layout(page: Mapping[str, Any], page_number: int) -> dict[str, Any]:
    """Normalize a PP-StructureV3 page result into stable layout JSON.

    ``blocks`` are sorted by ``block_order``; ``ocrLines`` and ``regions`` are
    flattened from ``overall_ocr_res`` and ``layout_det_res``. The raw model
    results are preserved so ``scripts/render_pdf.py`` can still fill forms.
    """
    prepared: list[tuple[int, int, dict[str, Any]]] = []
    raw_blocks = page.get("parsing_res_list")
    for index, raw_block in enumerate(raw_blocks if isinstance(raw_blocks, Sequence) else []):
        if not isinstance(raw_block, Mapping):
            continue
        order = _as_int(raw_block.get("block_order"), index)
        content = raw_block.get("block_content")
        prepared.append(
            (
                order,
                index,
                {
                    "id": raw_block.get("block_id", index),
                    "label": raw_block.get("block_label"),
                    "content": " ".join(str(content or "").split()),
                    "bbox": _bbox(raw_block.get("block_bbox")) or [0.0, 0.0, 0.0, 0.0],
                    "order": order,
                },
            )
        )
    prepared.sort(key=lambda entry: (entry[0], entry[1]))
    blocks = [block for _, _, block in prepared]

    ocr_raw = page.get("overall_ocr_res")
    ocr: Mapping[str, Any] = ocr_raw if isinstance(ocr_raw, Mapping) else {}
    texts = list(ocr.get("rec_texts") or [])
    scores = list(ocr.get("rec_scores") or [])
    boxes = list(ocr.get("rec_boxes") or [])
    polygons = list(ocr.get("rec_polys") or [])

    ocr_lines: list[dict[str, Any]] = []
    for index, text in enumerate(texts):
        clean_text = " ".join(str(text or "").split())
        if not clean_text:
            continue
        bbox: list[float] | None = None
        if index < len(boxes):
            bbox = _bbox(boxes[index])
        if bbox is None and index < len(polygons):
            bbox = _polygon_bbox(polygons[index])
        score = _safe_float(scores[index]) if index < len(scores) else None
        ocr_lines.append(
            {
                "text": clean_text,
                "score": round(score, 4) if score is not None else None,
                "bbox": bbox or [0.0, 0.0, 0.0, 0.0],
            }
        )

    det_raw = page.get("layout_det_res")
    det: Mapping[str, Any] = det_raw if isinstance(det_raw, Mapping) else {}
    regions: list[dict[str, Any]] = []
    for raw_region in det.get("boxes") or []:
        if not isinstance(raw_region, Mapping):
            continue
        bbox = _bbox(raw_region.get("coordinate"))
        if bbox is None:
            continue
        score = _safe_float(raw_region.get("score"))
        regions.append(
            {
                "type": raw_region.get("label"),
                "score": round(score, 4) if score is not None else None,
                "bbox": bbox,
            }
        )

    layout: dict[str, Any] = {
        "page": page_number,
        "width": _dimension(page.get("width")),
        "height": _dimension(page.get("height")),
        "blocks": blocks,
        "ocrLines": ocr_lines,
        "regions": regions,
    }
    if isinstance(page.get("model_settings"), Mapping):
        layout["modelSettings"] = dict(page["model_settings"])
    # Kept verbatim for the standalone renderer.
    layout["overall_ocr_res"] = dict(ocr)
    layout["layout_det_res"] = dict(det)
    return layout


# --------------------------------------------------------------------------- #
# Pydantic schema extraction
# --------------------------------------------------------------------------- #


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
    cleaned = "".join(part.capitalize() for part in parts if part) or "Document"
    if not cleaned[0].isalpha():
        cleaned = f"Form{cleaned}"
    return cleaned


def build_dynamic_pydantic_model(
    layout: Mapping[str, Any],
    model_name: str = "DocumentForm",
) -> type[BaseModel]:
    """Build a Pydantic BaseModel class in memory from detected OCR fields."""
    ocr_raw = layout.get("overall_ocr_res")
    ocr: Mapping[str, Any] = ocr_raw if isinstance(ocr_raw, Mapping) else {}
    texts = list(ocr.get("rec_texts") or [])
    if not texts:
        texts = [line.get("text") for line in layout.get("ocrLines") or []]

    radio_choices: list[str] = []
    raw_fields: list[tuple[int, str, str, str, int]] = []

    for index, text in enumerate(texts):
        clean_text = " ".join(str(text or "").split()).strip()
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
            raw_fields.append((index, field_key, raw_label, clean_text, extra_lines))

    field_definitions: dict[str, Any] = {}
    for index, field_key, raw_label, clean_text, extra_lines in raw_fields:
        key = field_key if field_key not in field_definitions else f"{field_key}_{index}"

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


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #


def _page_number(result: Any, fallback: int) -> int:
    index = result.get("page_index") if hasattr(result, "get") else None
    if isinstance(index, int):
        return index + 1
    if isinstance(index, (list, tuple)) and index and isinstance(index[0], int):
        return index[0] + 1
    return fallback


def _page_number_from_dir(page_dir: Path) -> int:
    match = re.fullmatch(r"page_(\d+)", page_dir.name)
    return int(match.group(1)) if match else 1


def _result_payload(result: Any) -> dict[str, Any]:
    payload = getattr(result, "json", None)
    if not isinstance(payload, Mapping):
        return {}
    if isinstance(payload.get("res"), Mapping):
        return dict(payload["res"])
    return dict(payload)


def _write_image(image: Any, path: Path) -> None:
    if isinstance(image, Image.Image):
        image.save(path)
    else:
        import cv2
        import numpy as np

        cv2.imwrite(str(path), np.asarray(image))


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def save_page(
    result: Any,
    page_dir: Path,
    *,
    model_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Write per-page artifacts; return ``(normalized_layout, pydantic_schema)``."""
    page_dir.mkdir(parents=True, exist_ok=True)

    page_number = _page_number(result, _page_number_from_dir(page_dir))
    layout = build_page_layout(_result_payload(result), page_number)
    _write_json(page_dir / "layout.json", layout)

    fields_schema: dict[str, Any] | None = None
    if layout["overall_ocr_res"]:
        dynamic_model = build_dynamic_pydantic_model(
            layout,
            model_name=model_name or f"{_to_pascal_case(page_dir.parent.name)}Form",
        )
        fields_schema = dynamic_model.model_json_schema()
        _write_json(page_dir / "fields.json", fields_schema)

    markdown = getattr(result, "markdown", None)
    if isinstance(markdown, Mapping):
        markdown_text = str(markdown.get("markdown_texts") or "")
    else:
        markdown_text = str(markdown or "")
    (page_dir / "document.md").write_text(markdown_text, encoding="utf-8")

    save_markdown = getattr(result, "save_to_markdown", None)
    if callable(save_markdown):
        try:
            save_markdown(str(page_dir))
        except Exception as exc:  # noqa: BLE001 - keep JSON/Markdown if rendering fails
            print(f"warning: could not save markdown: {exc}", file=sys.stderr)
    for extra_markdown in page_dir.glob("*.md"):
        if extra_markdown.name != "document.md":
            extra_markdown.unlink(missing_ok=True)

    try:
        images = getattr(result, "img", None)
    except Exception as exc:  # noqa: BLE001 - keep JSON/Markdown if rendering fails
        print(f"warning: could not render layout images: {exc}", file=sys.stderr)
    else:
        if isinstance(images, Mapping):
            for key, image in images.items():
                _write_image(image, page_dir / IMAGE_NAMES.get(str(key), f"{key}.png"))

    return layout, fields_schema


def save_document(
    output_dir: Path,
    *,
    source_name: str,
    pages: Sequence[Mapping[str, Any]],
    fields_pages: Sequence[Mapping[str, Any]],
) -> None:
    """Write the combined ``layout.json`` and ``fields.json`` for a document."""
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        output_dir / "layout.json",
        {
            "source": source_name,
            "mode": "ocr",
            "pagesCount": len(pages),
            "pages": list(pages),
        },
    )
    _write_json(
        output_dir / "fields.json",
        {
            "source": source_name,
            "pagesCount": len(fields_pages),
            "pages": list(fields_pages),
        },
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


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
        help="Directory for the results. Defaults to data/layout_output/<input-stem>.",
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

    layout_pages: list[dict[str, Any]] = []
    fields_pages: list[dict[str, Any]] = []
    model_name = f"{_to_pascal_case(output_dir.name)}Form"

    for fallback, result in enumerate(results, start=1):
        page_number = _page_number(result, fallback)
        page_dir = output_dir / f"page_{page_number:03d}"
        layout, fields_schema = save_page(result, page_dir, model_name=model_name)
        layout_pages.append({**layout, "page": page_number})
        if fields_schema is not None:
            fields_pages.append(
                {"page": page_number, "modelName": model_name, "fields": fields_schema}
            )

        print(f"\nPage {page_number}: {len(layout['blocks'])} layout blocks")
        print(f"Output: {page_dir}")
        for path in sorted(page_dir.iterdir()):
            suffix = "/" if path.is_dir() else ""
            print(f"  - {path.name}{suffix}")

    save_document(
        output_dir,
        source_name=source_path.name,
        pages=layout_pages,
        fields_pages=fields_pages,
    )
    print(f"\nCombined layout: {output_dir / 'layout.json'}")
    print(f"Combined fields: {output_dir / 'fields.json'}")
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
