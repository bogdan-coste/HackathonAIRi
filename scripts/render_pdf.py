"""Reconstruct and populate an A4 PDF from PP-StructureV3 layout.json + Pydantic fields.json.

Standalone developer tool that renders a single page from an existing layout
output; prefer ``scripts/render_user_pdf.py`` for multi-page documents.

Usage::

    uv run python scripts/render_pdf.py --layout path/to/layout.json \\
      --fields path/to/fields.json [--token <session-token>] [-o out.pdf]
"""

from __future__ import annotations

import argparse
import getpass
import json
import keyword
import re
import sys
import unicodedata
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from hackathon.find_user import find_user_by_token

BRANCH_TO_COUNTY = {
    "BUCURESTI": "BUCURESTI",
    "CLUJ_NAPOCA": "CLUJ",
    "TIMISOARA": "TIMIS",
    "PITESTI": "ARGES",
    "BUZAU": "BUZAU",
}


def _load_utf8_fonts() -> tuple[str, str]:
    base_dir = Path(__file__).resolve().parent
    regular_candidates = [
        base_dir / "assets" / "DejaVuSans.ttf",
        Path("assets/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    bold_candidates = [
        base_dir / "assets" / "DejaVuSans-Bold.ttf",
        Path("assets/DejaVuSans-Bold.ttf"),
        Path("C:/Windows/Fonts/DejaVuSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]

    regular_name = "Helvetica"
    for path in regular_candidates:
        if path.is_file():
            pdfmetrics.registerFont(TTFont("RoFont", str(path)))
            regular_name = "RoFont"
            break

    bold_name = "Helvetica-Bold" if regular_name == "Helvetica" else regular_name
    for path in bold_candidates:
        if path.is_file():
            pdfmetrics.registerFont(TTFont("RoFont-Bold", str(path)))
            bold_name = "RoFont-Bold"
            break

    return regular_name, bold_name


FONT_REGULAR, FONT_BOLD = _load_utf8_fonts()


@dataclass
class _OcrItem:
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    color: Any = None

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0


def _slugify_label(label: str) -> str:
    normalized = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in normalized)
    slug = "_".join(part for part in cleaned.split("_") if part) or "field"
    if slug[0].isdigit():
        slug = f"field_{slug}"
    if keyword.iskeyword(slug):
        slug = f"{slug}_field"
    return slug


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
    county = BRANCH_TO_COUNTY.get(str(user.get("branch") or ""), "")
    return {
        "nume": nume,
        "prenume": prenume,
        "sex": sex,
        "cnp": cnp,
        "telefon": phone,
        "email": email,
        "name": full_name,
        "full_name": full_name,
        "last_name": nume,
        "first_name": prenume,
        "gender": sex,
        "phone": phone,
        "codul_numeric_personal": cnp,
        "cod_numeric_personal": cnp,
        "personal_numeric_code": cnp,
        "data_nasterii": birth_date,
        "date_of_birth": birth_date,
        "birth_date": birth_date,
        "birthDate": birth_date,
        "judet": county,
        "county": county,
    }


def _field_lookup_keys(field_key: str, prop: Any) -> list[str]:
    keys = [field_key, _slugify_label(field_key)]
    if isinstance(prop, dict):
        for label_key in ("title", "description", "raw_text"):
            label = prop.get(label_key)
            if label:
                keys.append(_slugify_label(str(label)))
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
                value = ""
        values[field_key] = value

    missing = [
        key for key in fields_schema.get("required", []) if not values.get(str(key))
    ]
    if missing:
        print(f"warning: no value for: {', '.join(missing)}", file=sys.stderr)
    return values


def _parse_pydantic_schema(
    fields_schema: dict[str, Any] | None,
) -> tuple[dict[str, tuple[str, int]], dict[str, tuple[str, str]]]:
    label_map: dict[str, tuple[str, int]] = {}
    radio_map: dict[str, tuple[str, str]] = {}

    if not fields_schema or not isinstance(fields_schema, dict):
        return label_map, radio_map

    properties = fields_schema.get("properties")
    if not isinstance(properties, dict):
        return label_map, radio_map

    for field_key, prop in properties.items():
        if not isinstance(prop, dict):
            continue

        raw_text = str(prop.get("raw_text") or "").strip()
        extra_lines = int(prop.get("extra_lines") or 0)
        if raw_text:
            label_map[raw_text.lower()] = (field_key, extra_lines)

        enum_values = prop.get("enum")
        if isinstance(enum_values, list):
            for option in enum_values:
                opt_str = str(option).strip()
                if opt_str:
                    radio_map[opt_str.lower()] = (field_key, opt_str)

    return label_map, radio_map


def _group_into_rows(items: list[_OcrItem], y_tolerance_px: float = 11.0) -> list[list[_OcrItem]]:
    """Cluster OCR detections into horizontal rows sorted top-to-bottom, left-to-right."""
    if not items:
        return []

    sorted_items = sorted(items, key=lambda it: (it.cy, it.x0))
    rows: list[list[_OcrItem]] = [[sorted_items[0]]]

    for item in sorted_items[1:]:
        current_row = rows[-1]
        row_cy = sum(it.cy for it in current_row) / len(current_row)
        if abs(item.cy - row_cy) <= y_tolerance_px:
            current_row.append(item)
        else:
            rows.append([item])

    for row in rows:
        row.sort(key=lambda it: it.x0)
    return rows


def _label_prefix(text: str) -> str | None:
    """Turn ``'Data: 2026-12-12'`` into ``'Data:'``; ignore pure values."""
    prefix, separator, rest = text.partition(":")
    if not separator or not rest.strip() or "//" in text:
        return None
    label = f"{prefix.strip()}:"
    if len(label) > 40 or not any(ch.isalpha() for ch in label):
        return None
    return label


def _blank_rows(
    rows: list[list[_OcrItem]], radio_map: dict[str, tuple[str, str]]
) -> list[list[_OcrItem]]:
    """Drop value-like OCR text so a filled document renders as a blank form."""
    blanked: list[list[_OcrItem]] = []
    value_x_start: float | None = None
    last_value_bottom: float | None = None
    last_row_height = 12.0

    for row in rows:
        # A lone line close below a value, aligned with the value column, is a
        # wrapped continuation of that value (e.g. the tail of a textarea).
        if len(row) == 1 and value_x_start is not None and last_value_bottom is not None:
            item = row[0]
            lower = item.text.lower()
            is_label = item.text.endswith(":") or lower in radio_map
            close = abs(item.y0 - last_value_bottom) <= max(18.0, last_row_height * 2.2)
            if not is_label and item.x0 >= value_x_start - 25.0 and close:
                last_value_bottom = item.y1
                continue

        kept: list[_OcrItem] = []
        dropped_x: list[float] = []
        for index, item in enumerate(row):
            lower = item.text.lower()
            if lower in radio_map or lower in {"masculin", "feminin", "da", "nu"}:
                kept.append(item)
                continue

            label = _label_prefix(item.text)
            if index == 0:
                kept.append(replace(item, text=label) if label else item)
            elif label is not None:
                kept.append(replace(item, text=label))
            else:
                dropped_x.append(item.x0)

        if dropped_x:
            candidate = min(dropped_x)
            value_x_start = candidate if value_x_start is None else min(value_x_start, candidate)
            last_value_bottom = max(item.y1 for item in row)
            last_row_height = max(8.0, max(item.y1 - item.y0 for item in row))
        if kept:
            blanked.append(kept)
    return blanked


def _fit_font_size(text: str, font_name: str, base_size: float, max_w: float, min_size: float = 6.5) -> float:
    size = base_size
    while size > min_size and pdfmetrics.stringWidth(text, font_name, size) > max_w:
        size -= 0.5
    return size


def _draw_wrapped(
    c: canvas.Canvas,
    text: str,
    x: float,
    y: float,
    max_w: float,
    line_h: float,
    font_size: float = 9.5,
) -> None:
    words = text.split()
    line = ""
    curr_y = y
    c.setFont(FONT_REGULAR, font_size)
    for word in words:
        candidate = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(candidate, FONT_REGULAR, font_size) <= max_w:
            line = candidate
        else:
            c.drawString(x, curr_y, line)
            curr_y -= line_h
            line = word
    if line:
        c.drawString(x, curr_y, line)


def _parse_color(value: Any) -> Any:
    if not isinstance(value, str):
        return None
    try:
        return HexColor(value)
    except Exception:  # noqa: BLE001 - ignore malformed colors
        return None


def _draw_style_rectangles(
    c: Any,
    style: dict[str, Any],
    src_w: float,
    src_h: float,
    pdf_w: float,
    pdf_h: float,
) -> None:
    """Draw sampled fills/borders, largest first, before the text."""
    rectangles: list[tuple[float, float, float, float, dict[str, Any]]] = []
    for raw_rect in style.get("rectangles") or []:
        if not isinstance(raw_rect, dict):
            continue
        bbox = raw_rect.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            x0, y0, x1, y1 = (float(value) for value in bbox[:4])
        except (TypeError, ValueError):
            continue
        if x1 > x0 and y1 > y0:
            rectangles.append((x0, y0, x1, y1, raw_rect))

    rectangles.sort(key=lambda item: (item[2] - item[0]) * (item[3] - item[1]), reverse=True)
    for x0, y0, x1, y1, rect in rectangles:
        fill = _parse_color(rect.get("fill"))
        stroke = _parse_color(rect.get("stroke"))
        borders_raw = rect.get("borders")
        borders = borders_raw if isinstance(borders_raw, dict) else {}
        if fill is None and stroke is None and not borders:
            continue
        x = (x0 / src_w) * pdf_w
        y = pdf_h * (1.0 - (y1 / src_h))
        width = ((x1 - x0) / src_w) * pdf_w
        height = ((y1 - y0) / src_h) * pdf_h
        if fill is not None:
            c.setFillColor(fill)
        line_width = float(rect.get("strokeWidth") or 0.5)

        if borders:
            if fill is not None:
                c.rect(x, y, width, height, stroke=0, fill=1)
            for side, color in borders.items():
                edge = _parse_color(color)
                if edge is None:
                    continue
                c.setStrokeColor(edge)
                c.setLineWidth(line_width)
                if side == "top":
                    c.line(x, y + height, x + width, y + height)
                elif side == "bottom":
                    c.line(x, y, x + width, y)
                elif side == "left":
                    c.line(x, y, x, y + height)
                elif side == "right":
                    c.line(x + width, y, x + width, y + height)
            continue

        if stroke is not None:
            c.setStrokeColor(stroke)
            c.setLineWidth(line_width)
        c.rect(
            x,
            y,
            width,
            height,
            stroke=1 if stroke is not None else 0,
            fill=1 if fill is not None else 0,
        )


def _draw_style_lines(
    c: Any,
    style: dict[str, Any],
    src_w: float,
    src_h: float,
    pdf_w: float,
    pdf_h: float,
) -> None:
    for raw_line in style.get("lines") or []:
        if not isinstance(raw_line, dict):
            continue
        bbox = raw_line.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            x0, y0, x1, y1 = (float(value) for value in bbox[:4])
        except (TypeError, ValueError):
            continue
        color = _parse_color(raw_line.get("color"))
        if color is None:
            continue
        c.setStrokeColor(color)
        c.setLineWidth(float(raw_line.get("width") or 0.5))
        c.line(
            (x0 / src_w) * pdf_w,
            pdf_h * (1.0 - (y0 / src_h)),
            (x1 / src_w) * pdf_w,
            pdf_h * (1.0 - (y1 / src_h)),
        )


def _scope_right(
    style: dict[str, Any],
    item: _OcrItem,
    src_w: float,
    pdf_w: float,
    default: float,
) -> float:
    """Rightmost boundary of the banner/cell that contains this label."""
    limit: float | None = None

    for raw_rect in style.get("rectangles") or []:
        if not isinstance(raw_rect, dict):
            continue
        bbox = raw_rect.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            x0, y0, x1, y1 = (float(value) for value in bbox[:4])
        except (TypeError, ValueError):
            continue
        if x0 <= item.cx <= x1 and y0 <= item.cy <= y1 and x1 > item.x1 + 2.0:
            limit = x1 if limit is None else min(limit, x1)

    for raw_line in style.get("lines") or []:
        if not isinstance(raw_line, dict):
            continue
        bbox = raw_line.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            x0, y0, x1, y1 = (float(value) for value in bbox[:4])
        except (TypeError, ValueError):
            continue
        if abs(x1 - x0) < 0.01 and y0 <= item.cy <= y1 and x0 > item.x1 + 2.0:
            limit = x0 if limit is None else min(limit, x0)

    return (limit / src_w) * pdf_w if limit is not None else default


def render_pdf_from_layout(
    doc_json: dict[str, Any] | list[Any],
    field_values: dict[str, Any],
    fields_schema: dict[str, Any] | None = None,
    min_ocr_confidence: float = 0.76,
    blank: bool = False,
) -> bytes:
    """Render an A4 PDF from layout.json, optional Pydantic fields.json, and dynamic values."""
    if isinstance(doc_json, dict) and isinstance(doc_json.get("pages"), list):
        raise TypeError(
            "Combined layout.json detected. Render it with "
            "'scripts/render_user_pdf.py --document-dir <dir>' or "
            "'python -m hackathon.api.services.pdf_decompose --render <layout.json>'."
        )

    page_obj: dict[str, Any]
    if isinstance(doc_json, list):
        if not doc_json or not isinstance(doc_json[0], dict):
            raise TypeError("Expected non-empty list of page dicts in layout.json")
        page_obj = doc_json[0]
    elif isinstance(doc_json, dict):
        page_obj = doc_json
    else:
        raise TypeError("Expected dict or list of dicts in layout.json")

    src_w = float(page_obj.get("width") or 721)
    src_h = float(page_obj.get("height") or 958)
    ocr_raw = page_obj.get("overall_ocr_res")
    ocr: dict[str, Any] = ocr_raw if isinstance(ocr_raw, dict) else {}
    texts = ocr.get("rec_texts") or []
    polys = ocr.get("dt_polys") or []
    scores = ocr.get("rec_scores") or [1.0] * len(texts)

    layout_raw = page_obj.get("layout_det_res")
    layout_boxes = layout_raw.get("boxes", []) if isinstance(layout_raw, dict) else []
    title_regions = [
        b["coordinate"]
        for b in layout_boxes
        if isinstance(b, dict)
        and b.get("label") in {"doc_title", "paragraph_title", "table_title"}
        and len(b.get("coordinate", [])) == 4
    ]

    label_map, radio_map = _parse_pydantic_schema(fields_schema)
    style_raw = page_obj.get("style")
    style: dict[str, Any] = style_raw if isinstance(style_raw, dict) else {}
    text_colors = style.get("textColors") or []
    normalized_values = {
        str(k).strip().lower(): str(v).strip()
        for k, v in field_values.items()
        if v is not None
    }

    # 1. Build clean OCR items and drop low-confidence empty-grid artifacts (e.g. "Z Z", "Naame", "Cpoo+ opo")
    items: list[_OcrItem] = []
    for index, (text, poly, score) in enumerate(zip(texts, polys, scores)):
        clean_text = " ".join(str(text).split()).strip()
        if not clean_text or len(clean_text) <= 1 or not poly or len(poly) < 4:
            continue

        lower = clean_text.lower()
        is_known_token = (
            lower in label_map
            or lower in radio_map
            or lower in {"masculin", "feminin", "da", "nu"}
            or clean_text.endswith(":")
        )
        if float(score) < min_ocr_confidence and not is_known_token:
            continue

        xs = [float(pt[0]) for pt in poly]
        ys = [float(pt[1]) for pt in poly]
        color = _parse_color(text_colors[index]) if index < len(text_colors) else None
        items.append(
            _OcrItem(
                text=clean_text,
                score=float(score),
                x0=min(xs),
                y0=min(ys),
                x1=max(xs),
                y1=max(ys),
                color=color,
            )
        )

    rows = _group_into_rows(items, y_tolerance_px=max(9.0, src_h * 0.011))
    if blank:
        rows = _blank_rows(rows, radio_map)

    # Detect whether this document is a single-column left-aligned form (like Capture.PNG)
    single_col_labels = [
        row[0]
        for row in rows
        if len(row) == 1
        and row[0].text.endswith(":")
        and (row[0].x1 / src_w) < 0.35
    ]
    is_single_col_form = len(single_col_labels) >= 4
    aligned_col_x_px = (
        max(it.x1 for it in single_col_labels) + 55.0 if is_single_col_form else 0.0
    )

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    pdf_w, pdf_h = A4
    right_margin_x = pdf_w - ((38.0 / src_w) * pdf_w)
    drawn_rules: list[tuple[float, float, float]] = []

    style_background = _parse_color(style.get("background"))
    if style_background is not None:
        c.setFillColor(style_background)
        c.rect(0, 0, pdf_w, pdf_h, stroke=0, fill=1)
    _draw_style_rectangles(c, style, src_w, src_h, pdf_w, pdf_h)
    _draw_style_lines(c, style, src_w, src_h, pdf_w, pdf_h)

    def _draw_rule_once(
        x_start: float, x_end: float, y_pos: float, color: Any = None
    ) -> None:
        if x_end - x_start < 14.0:
            return
        for prev_y, prev_x0, prev_x1 in drawn_rules:
            if abs(prev_y - y_pos) < 4.5 and not (x_end < prev_x0 or x_start > prev_x1):
                return
        c.setLineWidth(0.55)
        c.setStrokeColor(color or HexColor("#333333"))
        c.line(x_start, y_pos, x_end, y_pos)
        drawn_rules.append((y_pos, x_start, x_end))

    for row_idx, row in enumerate(rows):
        next_row_y0 = rows[row_idx + 1][0].y0 if row_idx + 1 < len(rows) else src_h

        for col_idx, item in enumerate(row):
            pdf_x = (item.x0 / src_w) * pdf_w
            pdf_y = max(28.0, pdf_h * (1.0 - (item.y1 / src_h)))
            box_h_pt = ((item.y1 - item.y0) / src_h) * pdf_h
            base_font_size = max(7.5, min(10.0, box_h_pt * 0.62))
            text_color = item.color or HexColor("#1b263b")
            lower = item.text.lower()

            is_layout_title = any(
                rx0 <= item.cx <= rx1 and ry0 <= item.cy <= ry1
                for rx0, ry0, rx1, ry1 in title_regions
            )
            is_numbered_heading = bool(re.match(r"^\d+\.\s", item.text)) and len(item.text) < 70

            # 1. Document or section title
            if (
                "formular" in lower
                or "fișa de înscriere" in lower
                or is_layout_title
                or is_numbered_heading
            ):
                title_size = max(10.0, min(12.0, box_h_pt * 0.68))
                c.setFont(FONT_BOLD, title_size)
                c.setFillColor(text_color)
                c.drawString(pdf_x, pdf_y, item.text)
                continue

            # 2. Radio / enum options
            if lower in radio_map or (not radio_map and lower in {"masculin", "feminin", "da", "nu"}):
                target_key, expected_val = radio_map.get(lower, ("sex", item.text))
                radio_x = pdf_x - 12.0
                c.setStrokeColor(text_color)
                c.circle(radio_x, pdf_y + 3.0, 3.8, stroke=1, fill=0)
                if normalized_values.get(target_key, "").lower() == expected_val.lower():
                    c.setFillColor(text_color)
                    c.circle(radio_x, pdf_y + 3.0, 1.9, stroke=0, fill=1)
                c.setFont(FONT_REGULAR, base_font_size)
                c.setFillColor(text_color)
                c.drawString(pdf_x, pdf_y, item.text)
                continue

            # 3. Resolve fillable field via Pydantic schema or colon suffix
            matched: tuple[str, int] | None = label_map.get(lower)
            if matched is None and item.text.endswith(":") and len(item.text) > 2:
                raw_label = item.text[:-1].strip()
                matched = (_slugify_label(raw_label), 2 if len(raw_label) > 35 else 0)

            label_font = FONT_BOLD if matched else FONT_REGULAR
            # Ensure multi-column labels never collide with the next element on the same row
            next_item_x_pt = (
                ((row[col_idx + 1].x0 - 6.0) / src_w) * pdf_w
                if col_idx + 1 < len(row)
                else right_margin_x
            )
            max_label_w = max(20.0, next_item_x_pt - pdf_x)
            label_size = _fit_font_size(item.text, label_font, base_font_size, max_label_w)

            c.setFont(label_font, label_size)
            c.setFillColor(text_color)
            c.drawString(pdf_x, pdf_y, item.text)

            # 4. Draw fill line bounded by the next element on the row & inject value
            if matched:
                field_key, extra_lines = matched
                rendered_label_w = pdfmetrics.stringWidth(item.text, label_font, label_size)
                label_end_x = pdf_x + rendered_label_w

                if is_single_col_form and len(row) == 1:
                    line_start_x = max((aligned_col_x_px / src_w) * pdf_w, label_end_x + 10.0)
                else:
                    line_start_x = label_end_x + 6.0

                line_end_x = next_item_x_pt if col_idx + 1 < len(row) else right_margin_x
                scope_right = _scope_right(style, item, src_w, pdf_w, right_margin_x)
                line_end_x = min(line_end_x, scope_right - 8.0)
                available_w = line_end_x - line_start_x

                _draw_rule_once(line_start_x, line_end_x, pdf_y - 2.0, text_color)

                # Only draw extra blank lines below if the next OCR row is far enough away
                vertical_gap_pt = ((next_row_y0 - item.y1) / src_h) * pdf_h
                line_step = 16.0
                safe_extra_lines = min(
                    extra_lines,
                    max(0, int((vertical_gap_pt - 6.0) // line_step)),
                )
                for idx in range(1, safe_extra_lines + 1):
                    _draw_rule_once(
                        pdf_x, line_end_x, pdf_y - 2.0 - (idx * line_step), text_color
                    )

                val = normalized_values.get(field_key.lower(), "")
                if val and available_w > 12.0:
                    c.setFillColor(text_color)
                    if safe_extra_lines > 0:
                        _draw_wrapped(
                            c,
                            val,
                            line_start_x + 2.0,
                            pdf_y + 1.0,
                            available_w - 4.0,
                            line_step,
                            font_size=base_font_size,
                        )
                    else:
                        val_size = _fit_font_size(val, FONT_REGULAR, base_font_size, available_w - 6.0)
                        c.setFont(FONT_REGULAR, val_size)
                        c.drawString(line_start_x + 3.0, pdf_y + 1.0, val)

    c.showPage()
    c.save()
    return buf.getvalue()


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description=(
            "Render a form PDF from layout.json and fields.json, optionally "
            "filled from a session token."
        ),
    )
    parser.add_argument(
        "--layout",
        type=Path,
        default=base_dir / "layout.json",
        help="Path to layout.json.",
    )
    parser.add_argument(
        "-f",
        "--fields",
        type=Path,
        default=base_dir / "fields.json",
        help="Path to fields.json.",
    )
    parser.add_argument(
        "-d",
        "--data",
        type=Path,
        default=None,
        help="JSON file with form values (keys or labels).",
    )
    parser.add_argument(
        "-t",
        "--token",
        action="append",
        default=None,
        help=(
            "Session token used to fill the form from the database. "
            "Repeat the option to process multiple tokens."
        ),
    )
    parser.add_argument(
        "--tokens-file",
        type=Path,
        default=None,
        help="File with one session token per line.",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Prompt for tokens repeatedly until an empty input.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output PDF path.",
    )
    parser.add_argument(
        "--min-ocr-confidence",
        type=float,
        default=0.76,
        help="Drop low-confidence OCR tokens below this score.",
    )
    parser.add_argument(
        "--blank",
        action="store_true",
        help=(
            "Reconstruct a blank form: keep labels and options but drop "
            "value-like text read from a filled document."
        ),
    )
    args = parser.parse_args()

    if not args.layout.is_file():
        parser.error(f"layout.json not found: {args.layout}")
    if not args.fields.is_file():
        parser.error(f"fields.json not found: {args.fields}")

    doc_json = json.loads(args.layout.read_text(encoding="utf-8"))
    fields_schema = json.loads(args.fields.read_text(encoding="utf-8"))

    overrides: dict[str, str] = {}
    if args.data is not None:
        if not args.data.is_file():
            parser.error(f"data file not found: {args.data}")
        loaded = json.loads(args.data.read_text(encoding="utf-8"))
        overrides = {
            _slugify_label(str(key)): str(value) for key, value in loaded.items()
        }

    tokens: list[str] = []
    if args.wait:
        while True:
            try:
                token = getpass.getpass("Token (empty to quit): ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not token:
                break
            tokens.append(token)

    if args.token:
        tokens.extend(args.token)

    if args.tokens_file is not None:
        if not args.tokens_file.is_file():
            parser.error(f"tokens file not found: {args.tokens_file}")
        for line in args.tokens_file.read_text(encoding="utf-8").splitlines():
            value = line.strip()
            if value and not value.startswith("#"):
                tokens.append(value)

    if len(tokens) > 1 and args.output is not None:
        print(
            "warning: --output is ignored for multiple tokens; using "
            "per-user filenames.",
            file=sys.stderr,
        )

    if not tokens:
        values = {} if args.blank else _fit_to_schema(fields_schema, overrides)
        pdf_bytes = render_pdf_from_layout(
            doc_json,
            values,
            fields_schema,
            min_ocr_confidence=args.min_ocr_confidence,
            blank=args.blank,
        )
        output = args.output or (base_dir / "formular_completat.pdf")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf_bytes)
        print(f"Wrote {output}")
        return 0

    for token in tokens:
        user = find_user_by_token(token)
        if user is None:
            print(
                "No user found for that token (unknown or expired session).",
                file=sys.stderr,
            )
            continue

        candidates = _user_values(user)
        candidates.update(overrides)
        values = {} if args.blank else _fit_to_schema(fields_schema, candidates)
        pdf_bytes = render_pdf_from_layout(
            doc_json,
            values,
            fields_schema,
            min_ocr_confidence=args.min_ocr_confidence,
            blank=args.blank,
        )

        output = (
            args.output
            if args.output is not None and len(tokens) == 1
            else base_dir / f"formular_{user['username']}.pdf"
        )
        if output.is_dir():
            output = output / f"formular_{user['username']}.pdf"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf_bytes)
        print(f"Wrote {output} for {user['name']} <{user['email']}>")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
