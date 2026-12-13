"""Decompose a digital PDF into exact layout data with PyMuPDF.

PyMuPDF exposes the actual text spans (font, size, color, bbox, origin) and
vector drawings (path commands, fills, strokes, opacities), so the output is
far more accurate than OCR-guessed geometry.

Only PDFs with a real text layer are handled. Scanned PDFs and images are
rejected with a clear error; run the OCR/PP-StructureV3 layout pipeline first
if you need to process page images.

Output JSON (digitals)::

    {
      "source": "contract.pdf",
      "mode": "vector",
      "pagesCount": 3,
      "pages": [
        {
          "page": 1,
          "width": 595.28,
          "height": 841.89,
          "rotation": 0,
          "text": [
            {
              "text": "CONTRACT DE VOLUNTARIAT",
              "bbox": [x0, y0, x1, y1],
              "origin": [x, y],
              "font": "Helvetica-Bold",
              "size": 15.0,
              "color": "#0b2545",
              "flags": 16
            }
          ],
          "drawings": [
            {
              "bbox": [x0, y0, x1, y1],
              "fill": "#0b2545",
              "stroke": null,
              "width": 0.0,
              "items": [["re", x, y, w, h]]
            }
          ],
          "images": [
            {"bbox": [x0, y0, x1, y1], "width": 800, "height": 600, "ext": "png", "data": "..."}
          ]
        }
      ]
    }

Coordinates are PDF points with a top-left origin (y grows downward).

Usage::

    uv run python -m hackathon.api.services.pdf_decompose document.pdf
    uv run python -m hackathon.api.services.pdf_decompose document.pdf -o out/layout.json
    uv run python -m hackathon.api.services.pdf_decompose document.pdf --no-images
    uv run python -m hackathon.api.services.pdf_decompose --render out/layout.json -o out/rebuilt.pdf

PyMuPDF is AGPL-3.0 or commercially licensed; review it before distributing.
"""

from __future__ import annotations

import argparse
import base64
import functools
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import pymupdf

Mode = Literal["auto", "vector"]

VECTOR_SUFFIXES = {".pdf"}


def _color_to_hex(value: Any) -> str | None:
    """Convert a PyMuPDF color (int or 0..1 RGB tuple) to ``#rrggbb``."""
    if value is None:
        return None
    if isinstance(value, int):
        return f"#{value & 0xFFFFFF:06x}"
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) and len(value) >= 3:
        try:
            rgb = [max(0, min(255, round(float(channel) * 255))) for channel in value[:3]]
        except (TypeError, ValueError):
            return None
        return "#{:02x}{:02x}{:02x}".format(*rgb)
    return None


def _point(value: Any) -> list[float] | None:
    if hasattr(value, "x") and hasattr(value, "y"):
        return [float(value.x), float(value.y)]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) and len(value) >= 2:
        try:
            return [float(value[0]), float(value[1])]
        except (TypeError, ValueError):
            return None
    return None


def _rect(value: Any) -> list[float] | None:
    if all(hasattr(value, attribute) for attribute in ("x0", "y0", "x1", "y1")):
        return [float(value.x0), float(value.y0), float(value.x1), float(value.y1)]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) and len(value) >= 4:
        try:
            return [float(part) for part in value[:4]]
        except (TypeError, ValueError):
            return None
    if hasattr(value, "rect"):
        nested = getattr(value, "rect", None)
        if nested is not None:
            return _rect(nested)
    return None


def _serialize_item(item: Sequence[Any]) -> list[Any]:
    kind = str(item[0])
    parts: list[Any] = [kind]
    if kind in {"l", "c"}:
        for value in item[1:]:
            point = _point(value)
            if point is not None:
                parts.append(point)
        return parts
    if kind in {"re", "qu"}:
        for value in item[1:]:
            rect = _rect(value)
            if rect is not None:
                parts.append(rect)
        return parts
    for value in item[1:]:
        if isinstance(value, (int, float)):
            parts.append(float(value))
    return parts


def _serialize_span(span: Mapping[str, Any]) -> dict[str, Any]:
    text = " ".join(str(span.get("text") or "").split())
    return {
        "text": text,
        "bbox": _rect(span.get("bbox")),
        "origin": _point(span.get("origin")),
        "font": span.get("font"),
        "size": round(float(span.get("size") or 0.0), 2),
        "flags": span.get("flags"),
        "color": _color_to_hex(span.get("color")),
        "alpha": span.get("alpha"),
        "ascender": span.get("ascender"),
        "descender": span.get("descender"),
    }


def _serialize_drawing(drawing: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "bbox": _rect(drawing.get("rect")),
        "fill": _color_to_hex(drawing.get("fill")),
        "stroke": _color_to_hex(drawing.get("color")),
        "width": round(float(drawing.get("width") or 0.0), 3),
        "fillOpacity": drawing.get("fill_opacity"),
        "strokeOpacity": drawing.get("stroke_opacity"),
        "evenOdd": bool(drawing.get("even_odd", False)),
        "closePath": bool(drawing.get("closePath", False)),
        "dashes": drawing.get("dashes"),
        "lineCap": drawing.get("lineCap"),
        "lineJoin": drawing.get("lineJoin"),
        "items": [
            _serialize_item(item)
            for item in drawing.get("items") or []
            if isinstance(item, Sequence) and item
        ],
    }


def _serialize_image(block: Mapping[str, Any], include_data: bool) -> dict[str, Any]:
    image = {
        "bbox": _rect(block.get("bbox")),
        "width": block.get("width"),
        "height": block.get("height"),
        "ext": block.get("ext"),
        "colorspace": block.get("colorspace"),
        "bpc": block.get("bpc"),
    }
    if include_data and isinstance(block.get("image"), (bytes, bytearray)):
        image["data"] = base64.b64encode(block["image"]).decode("ascii")
    return image


def _non_space_chars(text: str) -> int:
    return sum(1 for character in text if not character.isspace())


def _hex_to_rgb(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, str):
        return None
    text = value.lstrip("#")
    if len(text) != 6:
        return None
    try:
        red, green, blue = (int(text[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return None
    return (red / 255.0, green / 255.0, blue / 255.0)


_FONT_NAMES = {
    ("sans", "regular"): "HACKREG",
    ("sans", "bold"): "HACKBLD",
    ("sans", "italic"): "HACKITL",
    ("sans", "bolditalic"): "HACKBIT",
    ("serif", "regular"): "HACKSREG",
    ("serif", "bold"): "HACKSBLD",
    ("serif", "italic"): "HACKSITL",
    ("serif", "bolditalic"): "HACKSBIT",
}

_BASE14_FONTS = {
    ("sans", "regular"): "helv",
    ("sans", "bold"): "hebo",
    ("sans", "italic"): "heit",
    ("sans", "bolditalic"): "hebi",
    ("serif", "regular"): "tiro",
    ("serif", "bold"): "tibo",
    ("serif", "italic"): "tiit",
    ("serif", "bolditalic"): "tibi",
}

_SERIF_MARKERS = (
    "times",
    "serif",
    "georgia",
    "cambria",
    "constantia",
    "garamond",
    "palatino",
    "book antiqua",
    "bookman",
)


@functools.lru_cache(maxsize=1)
def _font_files() -> dict[tuple[str, str], str]:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates = {
        ("sans", "regular"): [
            windir / "Fonts" / "arial.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        ],
        ("sans", "bold"): [
            windir / "Fonts" / "arialbd.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ],
        ("sans", "italic"): [
            windir / "Fonts" / "ariali.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Italic.ttf"),
        ],
        ("sans", "bolditalic"): [
            windir / "Fonts" / "arialbi.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf"),
        ],
        ("serif", "regular"): [
            windir / "Fonts" / "times.ttf",
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
            Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
        ],
        ("serif", "bold"): [
            windir / "Fonts" / "timesbd.ttf",
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
        ],
        ("serif", "italic"): [
            windir / "Fonts" / "timesi.ttf",
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"),
        ],
        ("serif", "bolditalic"): [
            windir / "Fonts" / "timesbi.ttf",
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf"),
        ],
    }
    files: dict[tuple[str, str], str] = {}
    for key, paths in candidates.items():
        for path in paths:
            if path.is_file():
                files[key] = str(path)
                break
    return files


def _register_fonts(page: Any) -> dict[tuple[str, str], str]:
    """Register sans/serif variants per page; fall back to Base-14 fonts."""
    files = _font_files()
    names: dict[tuple[str, str], str] = {}
    for key, name in _FONT_NAMES.items():
        path = files.get(key)
        if path is not None:
            try:
                page.insert_font(fontname=name, fontfile=path)
            except Exception:  # noqa: BLE001 - fall back to Base-14
                names[key] = _BASE14_FONTS[key]
            else:
                names[key] = name
            continue
        names[key] = _BASE14_FONTS[key]
    return names


def _font_family(span: Mapping[str, Any]) -> str:
    font = str(span.get("font") or "").lower()
    if "sans" in font:
        return "sans"
    return "serif" if any(marker in font for marker in _SERIF_MARKERS) else "sans"


def _font_kind(span: Mapping[str, Any]) -> str:
    flags = int(span.get("flags") or 0)
    font = str(span.get("font") or "").lower()
    bold = bool(flags & 16) or "bold" in font
    italic = bool(flags & 2) or "italic" in font or "oblique" in font
    if bold and italic:
        return "bolditalic"
    if bold:
        return "bold"
    if italic:
        return "italic"
    return "regular"


def _draw_text(page: Any, span: Mapping[str, Any], fonts: Mapping[tuple[str, str], str]) -> None:
    text = str(span.get("text") or "")
    bbox = span.get("bbox")
    origin = span.get("origin")
    size = float(span.get("size") or 0.0)
    if not text or size <= 0:
        return

    if isinstance(origin, Sequence) and len(origin) >= 2:
        x, y = float(origin[0]), float(origin[1])
    elif isinstance(bbox, Sequence) and len(bbox) >= 4:
        x, y = float(bbox[0]), float(bbox[3])
    else:
        return

    color = _hex_to_rgb(span.get("color")) or (0.0, 0.0, 0.0)
    kind = _font_kind(span)
    family = _font_family(span)
    fontname = fonts.get((family, kind)) or fonts.get(("sans", kind)) or _BASE14_FONTS[("sans", kind)]
    try:
        page.insert_text((x, y), text, fontsize=size, fontname=fontname, color=color)
    except Exception:  # noqa: BLE001 - try a plain Base-14 font
        try:
            page.insert_text((x, y), text, fontsize=size, fontname="helv", color=color)
        except Exception:  # noqa: BLE001 - skip unrenderable glyphs
            return


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        value = value[0] if value else default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


_RADIO_TOKENS = {"masculin", "feminin", "da", "nu"}
_VALUE_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"^\d{4}-\d{2}-\d{2}$",
        r"^\d{4}/\d{3}$",
        r"^[\w.+-]+@[\w.-]+$",
        r"^\+?\d[\d\s().-]{6,}$",
        r"^\d{13}$",
    )
]

_EMBEDDED_VALUE_PATTERNS = [
    re.compile(r"\s*[·-]?\s*Nr\.?\s*\d{4}/\d{3}\s*/?\s*", re.IGNORECASE),
    re.compile(r"\b\d{4}/\d{3}\b"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b[\w.+-]+@[\w.-]+\b"),
    re.compile(r"\+?\d[\d\s().-]{7,}"),
]


def _clean_blank_text(text: str) -> str:
    for pattern in _EMBEDDED_VALUE_PATTERNS:
        text = pattern.sub("", text)
    return " ".join(text.split()).strip(" ·-/")


def _label_prefix(text: str) -> str | None:
    """Turn ``'Data: 2026-12-12'`` into ``'Data:'``; ignore pure values."""
    prefix, separator, rest = text.partition(":")
    if not separator or not rest.strip() or "//" in text:
        return None
    label = f"{prefix.strip()}:"
    if len(label) > 70 or not any(character.isalpha() for character in label):
        return None
    return label


def _span_text(span: Mapping[str, Any]) -> str:
    return str(span.get("text") or "")


def _span_bbox(span: Mapping[str, Any]) -> list[float]:
    bbox = span.get("bbox")
    if isinstance(bbox, Sequence) and not isinstance(bbox, (str, bytes)) and len(bbox) >= 4:
        try:
            return [float(part) for part in bbox[:4]]
        except (TypeError, ValueError):
            pass
    return [0.0, 0.0, 0.0, 0.0]


def _is_value_token(text: str) -> bool:
    return any(pattern.match(text.strip()) for pattern in _VALUE_PATTERNS)


def _is_label_like(span: Mapping[str, Any]) -> bool:
    text = _span_text(span)
    lower = text.lower()
    return text.endswith(":") or lower in _RADIO_TOKENS or _label_prefix(text) is not None


def _is_bold(span: Mapping[str, Any]) -> bool:
    font = str(span.get("font") or "").lower()
    return "bold" in font or bool(int(span.get("flags") or 0) & 16)


_PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]+\}\}|\[[^\[\]]*[A-Za-zĂÂÎȘȚăâîșț][^\[\]]*\]"
)
_REGISTRY_LABEL_RE = re.compile(r"nr\.?\s*registru|registru\s*nr", re.IGNORECASE)


def _has_placeholder(text: str) -> bool:
    return _PLACEHOLDER_RE.search(text) is not None


def _row_is_form(row: Sequence[Mapping[str, Any]]) -> bool:
    """Return True when a row reads as ``label | value``, not as prose.

    Prose lines can be split into several spans by font changes (bold entity
    names, placeholders, italics). Dropping every span after the first one
    therefore deletes entire sentences, so only rows with a clear label and a
    horizontal value column are treated as form rows.
    """
    if len(row) < 2:
        return False
    first = row[0]
    text = _span_text(first).strip()
    if not text:
        return False
    gap = _span_bbox(row[1])[0] - _span_bbox(first)[2]
    if gap < 4.0:
        return False
    if text.endswith(":") and len(text) <= 45:
        return True
    return _is_bold(first) and len(text) <= 60 and gap >= 18.0


def _blank_spans(spans: Sequence[Any]) -> list[dict[str, Any]]:
    """Drop values while keeping prose, labels, headings, and placeholders."""
    rows: list[list[dict[str, Any]]] = []
    prepared = [span for span in spans if isinstance(span, dict) and _span_text(span)]
    prepared.sort(key=lambda span: (_span_bbox(span)[1], _span_bbox(span)[0]))

    for span in prepared:
        top = _span_bbox(span)[1]
        height = max(2.0, _span_bbox(span)[3] - top)
        if rows:
            row_top = min(_span_bbox(item)[1] for item in rows[-1])
            row_bottom = max(_span_bbox(item)[3] for item in rows[-1])
            if top <= row_bottom and top + height >= row_top:
                rows[-1].append(span)
                continue
        rows.append([span])

    kept: list[dict[str, Any]] = []
    for row in rows:
        row.sort(key=lambda span: _span_bbox(span)[0])

        if _row_is_form(row):
            for index, span in enumerate(row):
                text = _span_text(span)
                if index == 0 or _is_label_like(span):
                    cleaned = _clean_blank_text(text)
                    if cleaned:
                        kept.append({**span, "text": cleaned})
                elif _has_placeholder(text):
                    kept.append(span)
                # Other non-label spans in a form row are sample values.
            continue

        for span in row:
            text = _span_text(span)
            if _is_value_token(text):
                continue
            prefix = _label_prefix(text)
            short_label = prefix is not None and len(prefix) <= 45
            if short_label or _REGISTRY_LABEL_RE.search(text):
                cleaned = _clean_blank_text(text)
                if cleaned:
                    kept.append({**span, "text": cleaned})
            else:
                kept.append(span)
    return kept


def _draw_drawing(page: Any, drawing: Mapping[str, Any]) -> None:
    fill = _hex_to_rgb(drawing.get("fill"))
    stroke = _hex_to_rgb(drawing.get("stroke"))
    if fill is None and stroke is None:
        return

    shape = page.new_shape()
    drew = False
    for item in drawing.get("items") or []:
        if not isinstance(item, Sequence) or not item:
            continue
        kind = item[0]
        if kind == "l" and len(item) >= 3:
            shape.draw_line(tuple(item[1]), tuple(item[2]))
            drew = True
        elif kind == "c" and len(item) >= 5:
            shape.draw_bezier(
                tuple(item[1]), tuple(item[2]), tuple(item[3]), tuple(item[4])
            )
            drew = True
        elif kind in {"re", "qu"} and len(item) >= 2:
            bbox = item[1]
            if (
                isinstance(bbox, Sequence)
                and not isinstance(bbox, (str, bytes))
                and len(bbox) >= 4
            ):
                shape.draw_rect(pymupdf.Rect([float(value) for value in bbox[:4]]))
                drew = True
    if not drew:
        return

    dashes = drawing.get("dashes")
    fill_opacity = drawing.get("fillOpacity")
    stroke_opacity = drawing.get("strokeOpacity")
    shape.finish(
        color=stroke,
        fill=fill,
        width=float(drawing.get("width") or 0.0),
        closePath=bool(drawing.get("closePath", False)),
        even_odd=bool(drawing.get("evenOdd", False)),
        fill_opacity=float(fill_opacity) if fill_opacity is not None else 1.0,
        stroke_opacity=float(stroke_opacity) if stroke_opacity is not None else 1.0,
        lineCap=_as_int(drawing.get("lineCap")),
        lineJoin=_as_int(drawing.get("lineJoin")),
        dashes=dashes if isinstance(dashes, str) else None,
    )
    shape.commit()


def _draw_image(page: Any, image: Mapping[str, Any]) -> None:
    bbox = image.get("bbox")
    data = image.get("data")
    if not isinstance(bbox, Sequence) or len(bbox) < 4 or not isinstance(data, str):
        return
    try:
        stream = base64.b64decode(data)
        page.insert_image(pymupdf.Rect(bbox), stream=stream)
    except Exception:  # noqa: BLE001 - skip unreadable embedded images
        return


def render_decomposition(
    document: Mapping[str, Any],
    output_path: str | Path | None = None,
    *,
    blank: bool = True,
) -> bytes:
    """Rebuild a PDF from a PyMuPDF decomposition JSON.

    ``blank`` keeps labels/headings/options but drops value-like text spans, so
    the output is a blank form. Pass ``blank=False`` to reproduce the source.
    """
    pages = document.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("layout document has no pages")

    output = pymupdf.open()
    try:
        for raw_page in pages:
            page_data = raw_page if isinstance(raw_page, Mapping) else {}
            width = float(page_data.get("width") or 595.28)
            height = float(page_data.get("height") or 841.89)
            page = output.new_page(width=width, height=height)
            fonts = _register_fonts(page)

            for drawing in page_data.get("drawings") or []:
                if isinstance(drawing, Mapping):
                    _draw_drawing(page, drawing)
            for image in page_data.get("images") or []:
                if isinstance(image, Mapping):
                    _draw_image(page, image)
            raw_spans = page_data.get("text") or []
            spans = _blank_spans(raw_spans) if blank else raw_spans
            for span in spans:
                if isinstance(span, Mapping):
                    _draw_text(page, span, fonts)

        pdf_bytes = output.tobytes()
    finally:
        output.close()

    if output_path is not None:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(pdf_bytes)
    return pdf_bytes


def is_digital_pdf(path: str | Path, min_chars: int = 40) -> bool:
    """Return True when the PDF has a real text layer (not just a scan)."""
    pdf_path = Path(path)
    if pdf_path.suffix.lower() not in VECTOR_SUFFIXES or not pdf_path.is_file():
        return False

    document = pymupdf.open(str(pdf_path))
    try:
        for page in document:
            if _non_space_chars(str(page.get_text("text") or "")) >= min_chars:
                return True
        return False
    finally:
        document.close()


def decompose_pdf(
    path: str | Path,
    *,
    include_images: bool = True,
) -> dict[str, Any]:
    """Decompose a digital PDF into exact text spans and vector drawings."""
    pdf_path = Path(path)
    document = pymupdf.open(str(pdf_path))
    if document.needs_pass:
        document.close()
        raise RuntimeError(f"PDF is password-protected: {pdf_path}")

    pages: list[dict[str, Any]] = []
    try:
        for index in range(len(document)):
            page = document[index]
            raw_dict = page.get_text("dict")
            page_dict = raw_dict if isinstance(raw_dict, dict) else {}
            text: list[dict[str, Any]] = []
            images: list[dict[str, Any]] = []
            for block in page_dict.get("blocks") or []:
                block_type = block.get("type")
                if block_type == 0:
                    for line in block.get("lines") or []:
                        for span in line.get("spans") or []:
                            serialized = _serialize_span(span)
                            if serialized["text"]:
                                text.append(serialized)
                elif block_type == 1:
                    images.append(_serialize_image(block, include_images))

            rect = page.rect
            pages.append(
                {
                    "page": index + 1,
                    "width": round(float(rect.width), 2),
                    "height": round(float(rect.height), 2),
                    "rotation": page.rotation,
                    "mediabox": [
                        round(float(page.mediabox.x0), 2),
                        round(float(page.mediabox.y0), 2),
                        round(float(page.mediabox.x1), 2),
                        round(float(page.mediabox.y1), 2),
                    ],
                    "text": text,
                    "drawings": [
                        _serialize_drawing(drawing) for drawing in page.get_drawings()
                    ],
                    "images": images,
                }
            )
    finally:
        document.close()

    return {
        "source": pdf_path.name,
        "mode": "vector",
        "pagesCount": len(pages),
        "pages": pages,
    }


def write_layout_sidecar(
    pdf_path: str | Path,
    *,
    include_images: bool = False,
    min_chars: int = 40,
    output_dir: str | Path | None = None,
) -> Path | None:
    """Write ``<name>.layout.json`` for a digital PDF; return the path.

    By default the sidecar is written next to the PDF. Pass ``output_dir`` to
    keep layouts in a dedicated folder.
    """
    source = Path(pdf_path)
    if not source.is_file() or not is_digital_pdf(source, min_chars=min_chars):
        return None
    document = decompose_pdf(source, include_images=include_images)
    if output_dir is None:
        output = source.with_suffix(".layout.json")
    else:
        output = Path(output_dir) / f"{source.stem}.layout.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output


def decompose(
    path: str | Path,
    output_path: str | Path | None = None,
    *,
    force: Mode = "auto",
    include_images: bool = True,
) -> dict[str, Any]:
    """Decompose a digital PDF into exact spans and vector drawings."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"input file not found: {source}")
    if source.suffix.lower() not in VECTOR_SUFFIXES:
        raise ValueError(
            f"{source.name} is not a PDF; this engine only decomposes PDF files."
        )
    if force == "auto" and not is_digital_pdf(source):
        raise ValueError(
            f"{source.name} has no usable text layer; scanned PDFs are not supported."
        )

    document = decompose_pdf(source, include_images=include_images)
    if output_path is not None:
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(document, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return document


def _default_output(input_path: Path) -> Path:
    return Path("data") / "layout_output" / input_path.stem / "layout.json"


def _render_cli(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    layout_path = args.render
    if layout_path is None or not layout_path.is_file():
        parser.error(f"layout file not found: {layout_path}")

    output = args.output or layout_path.with_suffix(".pdf")
    if output.exists() and output.is_dir():
        output = output / f"{layout_path.stem}.pdf"

    raw = json.loads(layout_path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        parser.error("layout file must contain a JSON object")

    try:
        pdf_bytes = render_decomposition(raw, output, blank=args.blank)
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    pages = len(raw.get("pages") or [])
    print(f"PDF written to {output} ({pages} page(s), {len(pdf_bytes)} bytes)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Decompose a digital PDF into exact layout JSON with PyMuPDF, or "
            "rebuild a PDF from that layout."
        ),
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=None,
        help="Digital PDF to decompose.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help=(
            "Decompose: JSON file or directory. Render: PDF file. "
            "Defaults: data/layout_output/<stem>/layout.json or <layout-stem>.pdf."
        ),
    )
    parser.add_argument(
        "--render",
        type=Path,
        default=None,
        metavar="LAYOUT_JSON",
        help="Rebuild a PDF from a decomposed layout.json.",
    )
    parser.add_argument(
        "--blank",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Drop value-like text and keep labels/headings/options when "
            "rendering (default: on). Use --no-blank to reproduce the source."
        ),
    )
    parser.add_argument(
        "--force",
        choices=("auto", "vector"),
        default="auto",
        help=(
            "auto checks for a text layer and rejects scans (default); "
            "vector forces PyMuPDF decomposition."
        ),
    )
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Omit base64 image data from the decomposition output.",
    )
    args = parser.parse_args(argv)

    if args.render is not None:
        return _render_cli(parser, args)
    if args.input is None:
        parser.error("provide a digital PDF, or use --render <layout.json>")
    if not args.input.is_file():
        parser.error(f"input file not found: {args.input}")

    output = args.output or _default_output(args.input)
    if output.suffix.lower() != ".json":
        output = output / "layout.json"

    print(f"Decomposing {args.input} (backend: {args.force})...")
    try:
        document = decompose(
            args.input,
            output,
            force=args.force,
            include_images=not args.no_images,
        )
    except (FileNotFoundError, RuntimeError, ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Mode: {document.get('mode')} | pages: {document.get('pagesCount')}")
    for page in document.get("pages") or []:
        print(
            f"  - page {page['page']}: {page['width']}x{page['height']} pt, "
            f"{len(page.get('text') or [])} spans, "
            f"{len(page.get('drawings') or [])} drawings, "
            f"{len(page.get('images') or [])} images"
        )

    print(f"\nLayout JSON written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
