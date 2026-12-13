"""PDF template generation and user-data filling engine (ReportLab + pypdfium2).

Generates the initial ROSPIN Legea 78/2014 PDF templates (Contract, Fișa de
voluntariat, Fișa de protecție, Certificat de voluntariat, Raport de activitate)
and fills either the built-in templates or admin-uploaded replacement PDFs with
the user's profile data, registry number, and logged hours.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sqlite3
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..core.config import settings
from ..core.database import utcnow
from ..models.domain import DocumentType
from .pdf_decompose import decompose_pdf

ROSPIN_NAVY = colors.HexColor("#0B2545")
ROSPIN_ACCENT = colors.HexColor("#134074")
ROSPIN_LIGHT = colors.HexColor("#EEF4FA")
BORDER_GRAY = colors.HexColor("#C9D6E3")
TEXT_DARK = colors.HexColor("#1B263B")
TEXT_MUTED = colors.HexColor("#5C6B73")

ORG_INFO = {
    "name": "Asociația ROSPIN – Romanian Space Initiative",
    "hq": "București, România (filiale: București, Cluj-Napoca, Timișoara, Pitești, Buzău)",
    "email": "contact@rospin.org",
    "website": "https://rospin.org",
    "legal_rep": "Reprezentant Legal ROSPIN",
}


@dataclass(frozen=True)
class TemplateSpec:
    doc_type: DocumentType
    title: str
    description: str
    slug: str


TEMPLATE_SPECS: tuple[TemplateSpec, ...] = (
    TemplateSpec(
        doc_type=DocumentType.CONTRACT,
        title="Contract de voluntariat",
        description=(
            "Contract scris conform Legii 78/2014 art. 11 alin. 6: părți, activități, "
            "durată, drepturi și obligații, cerințe și condiții de încetare (preaviz 15 zile)."
        ),
        slug="contract_de_voluntariat",
    ),
    TemplateSpec(
        doc_type=DocumentType.FISA_VOLUNTARIAT,
        title="Anexa 1 – Fișa de voluntariat",
        description=(
            "Anexă obligatorie (Legea 78/2014 art. 11 alin. 5): descrierea detaliată a "
            "activităților, responsabilităților, programului și coordonatorului."
        ),
        slug="fisa_de_voluntariat",
    ),
    TemplateSpec(
        doc_type=DocumentType.FISA_PROTECTIE,
        title="Anexa 2 – Fișa de protecție a voluntarului",
        description=(
            "Anexă obligatorie (Legea 78/2014 art. 11 alin. 5): reguli de securitate, "
            "protecție și conduită pe durata activității de voluntariat."
        ),
        slug="fisa_de_protectie_a_voluntarului",
    ),
    TemplateSpec(
        doc_type=DocumentType.CERTIFICAT,
        title="Certificat (Adeverință) de voluntariat",
        description=(
            "Certificat conform Legii 78/2014 art. 10 alin. 4: datele organizației și "
            "voluntarului, numărul contractului, perioada, numărul total de ore și declarația de corectitudine."
        ),
        slug="certificat_de_voluntariat",
    ),
    TemplateSpec(
        doc_type=DocumentType.RAPORT_ACTIVITATE,
        title="Raport de activitate",
        description=(
            "Anexă la certificat (Legea 78/2014 art. 10 alin. 6): activitățile desfășurate, "
            "responsabilitățile și competențele dobândite."
        ),
        slug="raport_de_activitate",
    ),
)

TEMPLATE_SPEC_MAP: dict[DocumentType, TemplateSpec] = {
    spec.doc_type: spec for spec in TEMPLATE_SPECS
}


def document_slug(doc_type: DocumentType) -> str:
    """Return the lowercase, underscore-separated filename stem for a document type."""
    return TEMPLATE_SPEC_MAP[doc_type].slug

_FONTS_REGISTERED = False
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"

_SERIF_FONTS_REGISTERED = False
_FONT_SERIF_REGULAR = "Times-Roman"
_FONT_SERIF_BOLD = "Times-Bold"


def _ensure_fonts() -> tuple[str, str]:
    """Register a UTF-8 TrueType font supporting Romanian diacritics (ăâîșț)."""
    global _FONTS_REGISTERED, _FONT_REGULAR, _FONT_BOLD
    if _FONTS_REGISTERED:
        return _FONT_REGULAR, _FONT_BOLD

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = (
        (win_fonts / "arial.ttf", win_fonts / "arialbd.ttf"),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
        (
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ),
    )
    for regular_path, bold_path in candidates:
        if regular_path.is_file():
            pdfmetrics.registerFont(TTFont("RospinSans", str(regular_path)))
            _FONT_REGULAR = "RospinSans"
            if bold_path.is_file():
                pdfmetrics.registerFont(TTFont("RospinSans-Bold", str(bold_path)))
                _FONT_BOLD = "RospinSans-Bold"
            else:
                _FONT_BOLD = "RospinSans"
            break

    _FONTS_REGISTERED = True
    return _FONT_REGULAR, _FONT_BOLD


def _ensure_serif_fonts() -> tuple[str, str]:
    """Register a UTF-8 serif font so overlaid values match Times-like templates."""
    global _SERIF_FONTS_REGISTERED, _FONT_SERIF_REGULAR, _FONT_SERIF_BOLD
    if _SERIF_FONTS_REGISTERED:
        return _FONT_SERIF_REGULAR, _FONT_SERIF_BOLD

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = (
        (win_fonts / "times.ttf", win_fonts / "timesbd.ttf"),
        (
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
        ),
    )
    for regular_path, bold_path in candidates:
        if regular_path.is_file():
            pdfmetrics.registerFont(TTFont("RospinSerif", str(regular_path)))
            _FONT_SERIF_REGULAR = "RospinSerif"
            if bold_path.is_file():
                pdfmetrics.registerFont(TTFont("RospinSerif-Bold", str(bold_path)))
                _FONT_SERIF_BOLD = "RospinSerif-Bold"
            else:
                _FONT_SERIF_BOLD = "RospinSerif"
            break

    _SERIF_FONTS_REGISTERED = True
    return _FONT_SERIF_REGULAR, _FONT_SERIF_BOLD


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def templates_dir() -> Path:
    path = settings.database_path.parent / "templates"
    path.mkdir(parents=True, exist_ok=True)
    return path


def documents_dir() -> Path:
    path = settings.database_path.parent / "documents"
    path.mkdir(parents=True, exist_ok=True)
    return path


def layouts_dir() -> Path:
    path = settings.database_path.parent / "layouts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def layouts_manifest_path() -> Path:
    return layouts_dir() / "manifest.json"


def refresh_layout_manifest(db: sqlite3.Connection) -> Path:
    """Write an index of every document type and whether a template exists."""
    rows = db.execute('SELECT * FROM "DocumentTemplate"').fetchall()
    by_type: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        by_type.setdefault(str(row["docType"]), []).append(row)

    documents: list[dict[str, Any]] = []
    for spec in TEMPLATE_SPECS:
        entries = sorted(
            by_type.get(spec.doc_type.value, []),
            key=lambda row: int(row["version"]),
        )
        active = next((row for row in entries if bool(row["isActive"])), None)
        current = active or (entries[-1] if entries else None)
        template_path = Path(current["filePath"]) if current is not None else None
        layout_path = (
            layouts_dir() / f"{template_path.stem}.layout.json"
            if template_path is not None
            else None
        )
        documents.append(
            {
                "docType": spec.doc_type.value,
                "slug": spec.slug,
                "title": spec.title,
                "existsAsTemplate": bool(entries),
                "activeVersion": int(active["version"]) if active is not None else None,
                "isCustomUpload": bool(current["isCustomUpload"]) if current else False,
                "templatePath": str(template_path) if template_path else None,
                "templateFileExists": bool(
                    template_path is not None and template_path.is_file()
                ),
                "layoutPath": (
                    str(layout_path)
                    if layout_path is not None and layout_path.is_file()
                    else None
                ),
                "hasLayout": bool(
                    layout_path is not None and layout_path.is_file()
                ),
                "versions": [
                    {
                        "version": int(row["version"]),
                        "isActive": bool(row["isActive"]),
                        "isCustomUpload": bool(row["isCustomUpload"]),
                        "hasFile": Path(row["filePath"]).is_file(),
                    }
                    for row in entries
                ],
            }
        )

    target = layouts_manifest_path()
    target.write_text(
        json.dumps(
            {
                "generatedAt": utcnow().isoformat(),
                "documentsCount": len(documents),
                "documents": documents,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return target


def _styles() -> dict[str, ParagraphStyle]:
    regular, bold = _ensure_fonts()
    base = getSampleStyleSheet()
    return {
        "org": ParagraphStyle(
            "RospinOrg",
            parent=base["Normal"],
            fontName=bold,
            fontSize=10,
            textColor=colors.white,
            leading=13,
        ),
        "org_sub": ParagraphStyle(
            "RospinOrgSub",
            parent=base["Normal"],
            fontName=regular,
            fontSize=8.5,
            textColor=colors.HexColor("#DCE8F5"),
            leading=11,
        ),
        "title": ParagraphStyle(
            "RospinTitle",
            parent=base["Heading1"],
            fontName=bold,
            fontSize=15,
            textColor=ROSPIN_NAVY,
            alignment=1,
            spaceBefore=8,
            spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "RospinSubtitle",
            parent=base["Normal"],
            fontName=regular,
            fontSize=9.5,
            textColor=TEXT_MUTED,
            alignment=1,
            spaceAfter=10,
        ),
        "heading": ParagraphStyle(
            "RospinHeading",
            parent=base["Heading2"],
            fontName=bold,
            fontSize=10.5,
            textColor=ROSPIN_ACCENT,
            spaceBefore=10,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "RospinBody",
            parent=base["Normal"],
            fontName=regular,
            fontSize=9.5,
            textColor=TEXT_DARK,
            leading=13.5,
            spaceAfter=4,
        ),
        "cell_label": ParagraphStyle(
            "RospinCellLabel",
            parent=base["Normal"],
            fontName=bold,
            fontSize=9,
            textColor=ROSPIN_NAVY,
            leading=12,
        ),
        "cell_val": ParagraphStyle(
            "RospinCellVal",
            parent=base["Normal"],
            fontName=regular,
            fontSize=9,
            textColor=TEXT_DARK,
            leading=12,
        ),
        "footer": ParagraphStyle(
            "RospinFooter",
            parent=base["Normal"],
            fontName=regular,
            fontSize=8,
            textColor=TEXT_MUTED,
            alignment=1,
            spaceBefore=12,
        ),
    }


def _e(value: Any) -> str:
    return escape(str(value if value is not None else "—"))


def _header_banner(styles: dict[str, ParagraphStyle], registry_number: str, issue_date: str) -> Table:
    left = Paragraph(
        f"{_e(ORG_INFO['name'])}<br/><font size='8'>{_e(ORG_INFO['hq'])}</font>",
        styles["org"],
    )
    right = Paragraph(
        f"Nr. registru: <b>{_e(registry_number)}</b><br/>Data: {_e(issue_date)}",
        styles["org_sub"],
    )
    table = Table([[left, right]], colWidths=[122 * mm, 52 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ROSPIN_NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    return table


def _kv_table(styles: dict[str, ParagraphStyle], rows: list[tuple[str, Any]]) -> Table:
    data = [
        [Paragraph(_e(label), styles["cell_label"]), Paragraph(_e(val), styles["cell_val"])]
        for label, val in rows
    ]
    table = Table(data, colWidths=[56 * mm, 118 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), ROSPIN_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _signature_table(
    styles: dict[str, ParagraphStyle],
    *,
    volunteer_name: str,
    coordinator_name: str,
    parent_name: str | None = None,
) -> Table:
    headers = [
        Paragraph("<b>Organizația gazdă (ROSPIN)</b>", styles["cell_label"]),
        Paragraph("<b>Voluntar</b>", styles["cell_label"]),
    ]
    names = [
        Paragraph(
            f"{_e(ORG_INFO['legal_rep'])}<br/>Coordonator: {_e(coordinator_name)}<br/><br/>Semnătură: ____________________",
            styles["cell_val"],
        ),
        Paragraph(
            f"{_e(volunteer_name)}<br/><br/><br/>Semnătură: ____________________",
            styles["cell_val"],
        ),
    ]
    col_widths = [87 * mm, 87 * mm]
    if parent_name:
        headers.append(Paragraph("<b>Părinte / Tutore legal</b>", styles["cell_label"]))
        names.append(
            Paragraph(
                f"{_e(parent_name)}<br/>(Acord minor)<br/><br/>Semnătură: _______________",
                styles["cell_val"],
            )
        )
        col_widths = [58 * mm, 58 * mm, 58 * mm]

    table = Table([headers, names], colWidths=col_widths)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ROSPIN_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def blank_context() -> dict[str, Any]:
    """Placeholder context used to generate the initial blank ROSPIN template PDFs."""
    return {
        "registry_number": "{{registru.numar}}",
        "issue_date": "{{document.data}}",
        "template_version": 1,
        "contract_number": "{{contract.numar}}",
        "contract_date": "{{contract.data}}",
        "period_start": "{{contract.data_inceput}}",
        "period_end": "{{contract.data_sfarsit}}",
        "coordinator_name": "{{coordonator.nume}}",
        "termination_notice_days": 15,
        "volunteer": {
            "name": "{{voluntar.nume}}",
            "cnp": "{{voluntar.cnp}}",
            "id_document": "{{voluntar.serie_ci}} {{voluntar.numar_ci}}",
            "address": "{{voluntar.adresa}}",
            "birthDate": "{{voluntar.data_nasterii}}",
            "email": "{{voluntar.email}}",
            "phone": "{{voluntar.telefon}}",
            "branch": "{{voluntar.filiala}}",
            "is_minor": False,
        },
        "parent": None,
        "activities_summary": "{{voluntar.activitati}}",
        "competencies": "{{voluntar.competente}}",
        "health_requirements": "Apt din punct de vedere medical pentru activități educaționale și organizatorice.",
        "total_hours": "{{ore.total}}",
        "hours_entries": [],
    }


def _build_story_for_doc_type(
    doc_type: DocumentType,
    ctx: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    """Build ReportLab flowables for a single ROSPIN document section."""
    v = ctx["volunteer"]
    parent = ctx.get("parent")
    parent_name = parent["parentName"] if parent else None
    reg_no = ctx["registry_number"]
    issue_date = ctx["issue_date"]
    coordinator = ctx.get("coordinator_name") or "Coordonator Voluntari ROSPIN"
    notice_days = ctx.get("termination_notice_days", 15)

    story: list[Any] = [
        _header_banner(styles, reg_no, issue_date),
        Spacer(1, 4 * mm),
    ]

    volunteer_rows = [
        ("Nume și prenume", v["name"]),
        ("CNP", v["cnp"]),
        ("Act de identitate (CI / Pașaport)", v["id_document"]),
        ("Adresă de domiciliu", v["address"]),
        ("Data nașterii", v["birthDate"] or "—"),
        ("Email / Telefon", f"{v['email']} · {v['phone']}"),
        ("Filială ROSPIN", v["branch"] or "Toate filialele"),
    ]
    if parent:
        volunteer_rows.append(
            (
                "Părinte / Tutore legal (minor)",
                f"{parent['parentName']} (CNP: {parent.get('parentCnp') or '—'}, Email: {parent.get('parentContact') or '—'})",
            )
        )

    if doc_type == DocumentType.CONTRACT:
        story.append(Paragraph("CONTRACT DE VOLUNTARIAT", styles["title"]))
        story.append(
            Paragraph(
                f"Încheiat în temeiul Legii nr. 78/2014 privind reglementarea activității de voluntariat în România · Nr. {_e(reg_no)} / {_e(issue_date)}",
                styles["subtitle"],
            )
        )
        story.append(Paragraph("1. Părțile contractante", styles["heading"]))
        story.append(
            Paragraph(
                f"<b>Organizația gazdă:</b> {_e(ORG_INFO['name'])}, cu sediul în {_e(ORG_INFO['hq'])}, "
                f"reprezentată de {_e(ORG_INFO['legal_rep'])}, și <b>Voluntarul</b> identificat mai jos:",
                styles["body"],
            )
        )
        story.append(_kv_table(styles, volunteer_rows))

        story.append(Paragraph("2. Obiectul, activitățile și durata contractului", styles["heading"]))
        story.append(
            _kv_table(
                styles,
                [
                    ("Activități principale", ctx.get("activities_summary") or "Activități educaționale și evenimente spațiale ROSPIN"),
                    ("Perioada de desfășurare", f"{ctx.get('period_start', issue_date)} – {ctx.get('period_end', 'Nedeterminată (12 luni)')}"),
                    ("Coordonator desemnat", coordinator),
                    ("Competențe și stare de sănătate", f"{ctx.get('competencies') or 'Interes pentru educație STEM/spațială'}; {ctx.get('health_requirements')}"),
                ],
            )
        )

        story.append(Paragraph("3. Drepturi, obligații și condiții de încetare (art. 11 alin. 6)", styles["heading"]))
        story.append(
            Paragraph(
                "• Voluntarul are dreptul de a primi o copie a contractului și a anexelor obligatorii (Fișa de voluntariat și Fișa de protecție) înainte de începerea activității (art. 11 alin. 3 și 5).<br/>"
                "• Voluntarul are dreptul la eliberarea Certificatului de voluntariat și a Raportului de activitate, la cerere (art. 10).<br/>"
                "• Voluntarul se obligă să respecte regulamentul intern ROSPIN, normele de protecție și confidențialitatea datelor.<br/>"
                f"• Încetarea contractului poate interveni prin acordul părților sau prin denunțare unilaterală cu un preaviz scris de minimum <b>{_e(notice_days)} zile</b> (art. 21).",
                styles["body"],
            )
        )

    elif doc_type == DocumentType.FISA_VOLUNTARIAT:
        story.append(Paragraph("ANEXA 1 – FIȘA DE VOLUNTARIAT", styles["title"]))
        story.append(
            Paragraph(
                f"Anexă la Contractul de voluntariat nr. {_e(ctx.get('contract_number', reg_no))} / {_e(ctx.get('contract_date', issue_date))} (Legea 78/2014 art. 11 alin. 5)",
                styles["subtitle"],
            )
        )
        story.append(Paragraph("1. Datele voluntarului", styles["heading"]))
        story.append(_kv_table(styles, volunteer_rows))
        story.append(Paragraph("2. Descrierea activităților și responsabilităților", styles["heading"]))
        story.append(
            _kv_table(
                styles,
                [
                    ("Filială / Departament", v["branch"] or "ROSPIN"),
                    ("Coordonator direct", coordinator),
                    ("Activități atribuite", ctx.get("activities_summary") or "Sprijin în organizarea cursurilor, atelierelor și evenimentelor ROSPIN."),
                    ("Responsabilități", "Participare activă, raportarea orelor lucrate, respectarea termenelor și a codului de conduită."),
                    ("Competențe urmărite", ctx.get("competencies") or "Comunicare, lucru în echipă, management de proiecte educaționale spațiale."),
                ],
            )
        )

    elif doc_type == DocumentType.FISA_PROTECTIE:
        story.append(Paragraph("ANEXA 2 – FIȘA DE PROTECȚIE A VOLUNTARULUI", styles["title"]))
        story.append(
            Paragraph(
                f"Anexă la Contractul de voluntariat nr. {_e(ctx.get('contract_number', reg_no))} / {_e(ctx.get('contract_date', issue_date))} (Legea 78/2014 art. 11 alin. 5)",
                styles["subtitle"],
            )
        )
        story.append(Paragraph("1. Identificarea voluntarului", styles["heading"]))
        story.append(_kv_table(styles, volunteer_rows[:5]))
        story.append(Paragraph("2. Instruire și reguli de securitate și protecție", styles["heading"]))
        story.append(
            Paragraph(
                "• Voluntarul a fost instruit cu privire la regulile de securitate și sănătate specifice activităților educaționale, atelierelor și evenimentelor publice ROSPIN.<br/>"
                "• Utilizarea echipamentelor tehnice (proiectoare, kit-uri educaționale, materiale de laborator) se face exclusiv conform instrucțiunilor coordonatorului.<br/>"
                "• În cazul activităților cu elevi minori, se respectă strict politica de siguranță și supraveghere a ROSPIN.<br/>"
                "• Orice incident sau risc identificat va fi raportat imediat coordonatorului de filială.",
                styles["body"],
            )
        )

    elif doc_type == DocumentType.CERTIFICAT:
        story.append(Paragraph("CERTIFICAT DE VOLUNTARIAT", styles["title"]))
        story.append(
            Paragraph(
                f"Adeverință emisă conform Legii nr. 78/2014 art. 10 alin. 4 · Nr. {_e(reg_no)} / {_e(issue_date)}",
                styles["subtitle"],
            )
        )
        story.append(Paragraph("1. Datele organizației și ale contractului", styles["heading"]))
        story.append(
            _kv_table(
                styles,
                [
                    ("Organizația gazdă", ORG_INFO["name"]),
                    ("Sediu / Filiale", ORG_INFO["hq"]),
                    ("Nr. și data certificatului", f"{reg_no} / {issue_date}"),
                    ("Nr. și data contractului", f"{ctx.get('contract_number', '—')} / {ctx.get('contract_date', '—')}"),
                    ("Coordonator voluntari", coordinator),
                    ("Reprezentant legal", ORG_INFO["legal_rep"]),
                ],
            )
        )
        story.append(Paragraph("2. Datele voluntarului și activitatea certificată", styles["heading"]))
        story.append(
            _kv_table(
                styles,
                volunteer_rows
                + [
                    ("Perioada activității", f"{ctx.get('period_start', '—')} – {ctx.get('period_end', issue_date)}"),
                    ("Număr total de ore efectuate", f"{ctx.get('total_hours', 0)} ore"),
                ],
            )
        )
        story.append(Paragraph("3. Declarație de corectitudine (Legea 78/2014 art. 10 alin. 4)", styles["heading"]))
        story.append(
            Paragraph(
                "<i>Voluntarul și organizația gazdă (ROSPIN) răspund pentru corectitudinea și veridicitatea datelor cuprinse în prezentul certificat de voluntariat și în raportul de activitate anexat.</i>",
                styles["body"],
            )
        )

    elif doc_type == DocumentType.RAPORT_ACTIVITATE:
        story.append(Paragraph("RAPORT DE ACTIVITATE", styles["title"]))
        story.append(
            Paragraph(
                f"Anexă la Certificatul de voluntariat · Contract nr. {_e(ctx.get('contract_number', '—'))} (Legea 78/2014 art. 10 alin. 6)",
                styles["subtitle"],
            )
        )
        story.append(
            _kv_table(
                styles,
                [
                    ("Voluntar", v["name"]),
                    ("Filială", v["branch"] or "ROSPIN"),
                    ("Total ore raportate", f"{ctx.get('total_hours', 0)} ore"),
                    ("Coordonator", coordinator),
                ],
            )
        )
        story.append(Paragraph("Detalierea activităților, responsabilităților și competențelor dobândite", styles["heading"]))
        entries = ctx.get("hours_entries") or []
        if entries:
            table_data = [
                [
                    Paragraph("<b>Data</b>", styles["cell_label"]),
                    Paragraph("<b>Ore</b>", styles["cell_label"]),
                    Paragraph("<b>Activitate și responsabilități</b>", styles["cell_label"]),
                    Paragraph("<b>Competențe dobândite</b>", styles["cell_label"]),
                ]
            ]
            for item in entries:
                desc = item["activityDescription"]
                if item.get("responsibilities"):
                    desc += f" ({item['responsibilities']})"
                table_data.append(
                    [
                        Paragraph(_e(item["activityDate"]), styles["cell_val"]),
                        Paragraph(_e(item["hours"]), styles["cell_val"]),
                        Paragraph(_e(desc), styles["cell_val"]),
                        Paragraph(_e(item.get("competenciesAcquired") or "—"), styles["cell_val"]),
                    ]
                )
            hours_table = Table(table_data, colWidths=[24 * mm, 16 * mm, 80 * mm, 54 * mm])
            hours_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), ROSPIN_LIGHT),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(hours_table)
        elif ctx.get("activities_summary") or ctx.get("competencies"):
            story.append(
                _kv_table(
                    styles,
                    [
                        ("Activități principale", ctx.get("activities_summary") or "—"),
                        ("Competențe dobândite", ctx.get("competencies") or "—"),
                    ],
                )
            )
        elif reg_no == "{{registru.numar}}":
            story.append(
                Paragraph(
                    "{{raport.activitati_si_competente}} — Activitățile și competențele vor fi completate automat din orele înregistrate ale voluntarului.",
                    styles["body"],
                )
            )
        else:
            story.append(
                Paragraph(
                    "Nu există ore de voluntariat înregistrate încă pentru acest voluntar.",
                    styles["body"],
                )
            )

    story.append(Spacer(1, 8 * mm))
    story.append(
        _signature_table(
            styles,
            volunteer_name=v["name"],
            coordinator_name=coordinator,
            parent_name=parent_name,
        )
    )
    story.append(
        Paragraph(
            f"Document generat prin ROSPIN Platform · Șablon {_e(doc_type.value)} v{_e(ctx.get('template_version', 1))} · Nr. registru {_e(reg_no)}",
            styles["footer"],
        )
    )
    return story


def render_standard_pdf(doc_type: DocumentType, ctx: dict[str, Any]) -> bytes:
    """Render a single Legea 78/2014 ROSPIN PDF (blank template or filled)."""
    return render_bundled_standard_pdf([doc_type], ctx)


def render_bundled_standard_pdf(
    doc_types: list[DocumentType],
    ctx: dict[str, Any],
) -> bytes:
    """Render one or more ROSPIN documents into a single multi-page vector PDF."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=TEMPLATE_SPEC_MAP[doc_types[0]].title,
    )
    styles = _styles()
    story: list[Any] = []
    for idx, dt in enumerate(doc_types):
        if idx > 0:
            story.append(PageBreak())
        story.extend(_build_story_for_doc_type(dt, ctx, styles))

    doc.build(story)
    return buffer.getvalue()


def _find_registry_box(
    template_pdf_path: Path,
) -> tuple[float, float, float, float] | None:
    """Locate the dark rounded registry/date box in the top-right of page 1."""
    try:
        import pymupdf
    except Exception:  # noqa: BLE001 - the light stamp remains available
        return None
    try:
        document = pymupdf.open(str(template_pdf_path))
    except Exception:  # noqa: BLE001 - unreadable templates use the fallback stamp
        return None
    try:
        if not len(document):
            return None
        page = document[0]
        page_width = float(page.rect.width)
        for drawing in page.get_drawings():
            rect = drawing.get("rect")
            fill = drawing.get("fill")
            if rect is None or not isinstance(fill, tuple) or len(fill) < 3:
                continue
            luminance = 0.2126 * fill[0] + 0.7152 * fill[1] + 0.0722 * fill[2]
            width = float(rect.width)
            height = float(rect.height)
            if (
                luminance < 0.5
                and float(rect.x0) >= page_width * 0.55
                and float(rect.x1) <= page_width
                and float(rect.y0) < 120
                and 80.0 <= width <= 280.0
                and 24.0 <= height <= 90.0
            ):
                return (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
    finally:
        document.close()
    return None


def _draw_registry_box(
    c: canvas.Canvas,
    box: tuple[float, float, float, float],
    *,
    page_width: float,
    page_height: float,
    x_offset: float,
    y_offset: float,
    draw_width: float,
    draw_height: float,
    regular: str,
    bold: str,
    registry_number: str,
    issue_date: str,
) -> None:
    """Fill the template's own dark box with the two registry/date rows."""
    x0, y0, x1, y1 = box
    scale_x = draw_width / page_width if page_width else 1.0
    scale_y = draw_height / page_height if page_height else 1.0
    box_height = max(1.0, y1 - y0)

    label_size = 7.5 * scale_y
    value_size = 10.5 * scale_y
    label_x = x_offset + (x0 + 7.0) * scale_x
    value_x = x_offset + (x0 + (x1 - x0) * 0.45) * scale_x
    row1 = y_offset + (page_height - (y0 + box_height * 0.30)) * scale_y
    row2 = y_offset + (page_height - (y0 + box_height * 0.70)) * scale_y

    c.setFillColor(colors.HexColor("#8FB3D9"))
    c.setFont(regular, label_size)
    c.drawString(label_x, row1, "NR. REGISTRU")
    c.drawString(label_x, row2, "DATA")

    c.setFillColor(colors.white)
    c.setFont(bold, value_size)
    c.drawString(value_x, row1, registry_number[:18])
    c.drawString(value_x, row2, issue_date[:12])


_PLACEHOLDER_TOKEN_RE = re.compile(r"\[[^\[\]]+\]")
_SERIF_FONT_MARKERS = (
    "times",
    "serif",
    "georgia",
    "cambria",
    "constantia",
    "garamond",
    "palatino",
    "antiqua",
    "bookman",
)
_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"


def _normalize_placeholder(token: str) -> str:
    text = token.strip().strip("[]")
    text = text.replace("\u00ad", "-").replace("\u00a0", " ")
    text = text.replace("\u037e", ";")
    for dash in _DASHES:
        text = text.replace(dash, "-")
    return " ".join(text.split()).strip(" .,;:").upper()


def _placeholder_values(ctx: dict[str, Any]) -> dict[str, str]:
    """Map bracketed template placeholders to database-driven context values."""
    raw_volunteer = ctx.get("volunteer")
    volunteer = raw_volunteer if isinstance(raw_volunteer, dict) else {}
    activities = str(ctx.get("activities_summary") or "Sprijin în organizarea activităților educaționale și a evenimentelor ROSPIN").strip().removesuffix(".")
    competencies = str(ctx.get("competencies") or activities).strip().removesuffix(".")
    coordinator = str(ctx.get("coordinator_name") or "Coordonator Voluntari ROSPIN")
    registry_number = str(ctx.get("registry_number") or "")
    issue_date = str(ctx.get("issue_date") or "")
    period_end = str(ctx.get("period_end") or issue_date)
    name = str(volunteer.get("name") or "")
    email = str(volunteer.get("email") or "")
    branch = str(volunteer.get("branch") or "ROSPIN").replace("_", " ").title()
    contact = f"{coordinator} (ROSPIN) · {name}" + (f" ({email})" if email else "")
    return {
        "NUMĂR": registry_number,
        "DATA": issue_date,
        "DATA SEMNĂRII": issue_date,
        "DATA ÎNCETĂRII SAU FINALIZAREA ACTIVITĂȚILOR PREVĂZUTE LA ART. 1": period_end,
        "DENUMIREA COMPLETĂ A ENTITĂȚII PARTENERE": name,
        "DENUMIREA ENTITĂȚII PARTENERE": name,
        "ADRESA COMPLETĂ": str(volunteer.get("address") or ""),
        "CIF/CUI": str(volunteer.get("cnp") or ""),
        "NUME ȘI PRENUME REPREZENTANT": name,
        "NUME REPREZENTANT PARTENER": name,
        "FUNCȚIE": "Voluntar",
        "E-MAIL PARTENER": email,
        "SCOPUL COLABORĂRII": activities,
        "DESCRIEREA OBIECTULUI COLABORĂRII ȘI A OBIECTIVELOR URMĂRITE": activities,
        "DESCRIEREA ENTITĂȚII ȘI A DOMENIULUI SĂU DE ACTIVITATE": f"Voluntar ROSPIN, filiala {branch}",
        "DENUMIREA ȘI DESCRIEREA ACTIVITĂȚILOR/PROIECTELOR, PERIOADA ȘI LOCUL DESFĂȘURĂRII, DUPĂ CAZ": activities,
        "ACTIVITĂȚI, CONTRIBUȚII, LIVRABILE ȘI TERMENE ASUMATE DE ROSPIN": (
            "Coordonare, îndrumare și sprijin logistic din partea ROSPIN"
        ),
        "ACTIVITĂȚI, CONTRIBUȚII, LIVRABILE ȘI TERMENE ASUMATE DE PARTENER": competencies,
        "CONTRIBUȚII MATERIALE, LOGISTICE ȘI/SAU FINANCIARE, REPARTIZAREA COSTURILOR ȘI, DACĂ ESTE CAZUL, DATE BANCARE; DACĂ NU SE APLICĂ, SE PRECIZEAZĂ ACEST LUCRU": "Nu se aplică",
        "RESPONSABILI DE PROIECT DIN PARTEA FIECĂREI PĂRȚI, DATE DE CONTACT, MODUL ȘI FRECVENȚA COORDONĂRII, DUPĂ CAZ": contact,
    }


def _span_box(span: dict[str, Any]) -> list[float]:
    bbox = span.get("bbox")
    if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
        return [float(part) for part in bbox[:4]]
    return [0.0, 0.0, 0.0, 0.0]


def _substitute_span_texts(
    spans: list[dict[str, Any]], values: dict[str, str]
) -> dict[int, str]:
    """Replace bracket tokens across spans; return ``{span_index: new_text}``."""
    ordered = [
        index
        for index, span in enumerate(spans)
        if isinstance(span, dict) and str(span.get("text") or "")
    ]
    if not ordered:
        return {}
    ordered.sort(
        key=lambda index: (round(_span_box(spans[index])[1], 1), _span_box(spans[index])[0])
    )

    parts: list[str] = []
    bounds: list[tuple[int, int, int]] = []
    cursor = 0
    for index in ordered:
        if parts:
            parts.append(" ")
            cursor += 1
        text = str(spans[index].get("text") or "")
        bounds.append((index, cursor, cursor + len(text)))
        parts.append(text)
        cursor += len(text)
    page_text = "".join(parts)

    edits: dict[int, list[tuple[int, int, str]]] = {}
    for match in _PLACEHOLDER_TOKEN_RE.finditer(page_text):
        value = values.get(_normalize_placeholder(match.group(0)))
        if value is None:
            continue
        start, end = match.span()
        covered = [item for item in bounds if item[2] > start and item[1] < end]
        for position, (index, span_start, span_end) in enumerate(covered):
            local_start = max(start, span_start) - span_start
            local_end = min(end, span_end) - span_start
            replacement = value if position == 0 else ""
            edits.setdefault(index, []).append((local_start, local_end, replacement))

    new_texts: dict[int, str] = {}
    for index, span_edits in edits.items():
        text = str(spans[index].get("text") or "")
        for local_start, local_end, replacement in sorted(
            span_edits, key=lambda edit: edit[0], reverse=True
        ):
            text = text[:local_start] + replacement + text[local_end:]
        new_texts[index] = text.lstrip(" ,;")
    return new_texts


def _group_span_rows(
    spans: list[dict[str, Any]], order: list[int]
) -> list[list[int]]:
    """Group spans into visual rows by baseline proximity, left to right."""
    rows: list[list[int]] = []
    current: list[int] = []
    anchor = None
    for index in order:
        y0 = _span_box(spans[index])[1]
        if anchor is not None and abs(y0 - anchor) <= 3.0:
            current.append(index)
        else:
            if current:
                rows.append(current)
            current = [index]
            anchor = y0
    if current:
        rows.append(current)
    for row in rows:
        row.sort(key=lambda index: _span_box(spans[index])[0])
    return rows


def _placeholder_overlays(
    template_pdf_path: Path, ctx: dict[str, Any]
) -> dict[int, list[dict[str, Any]]]:
    """Return per-page rows that should be redrawn with database values."""
    try:
        document = decompose_pdf(template_pdf_path, include_images=False)
    except Exception:  # noqa: BLE001 - non-digital templates simply get no overlay
        return {}
    values = _placeholder_values(ctx)
    overlays: dict[int, list[dict[str, Any]]] = {}
    for page_index, page in enumerate(document.get("pages") or []):
        if int(page.get("rotation") or 0):
            continue
        raw_spans = page.get("text") or []
        spans = [span if isinstance(span, dict) else {} for span in raw_spans]
        new_texts = _substitute_span_texts(spans, values)
        if not new_texts:
            continue
        usable = [
            index
            for index, span in enumerate(spans)
            if str(span.get("text") or "") and _span_box(span)[2] > _span_box(span)[0]
        ]
        order = sorted(
            usable,
            key=lambda index: (round(_span_box(spans[index])[1], 1), _span_box(spans[index])[0]),
        )
        entries: list[dict[str, Any]] = []
        for row in _group_span_rows(spans, order):
            if not any(index in new_texts for index in row):
                continue
            row_spans: list[dict[str, Any]] = []
            for index in row:
                span = spans[index]
                x0, _y0, _x1, y1 = _span_box(span)
                origin = span.get("origin")
                if not isinstance(origin, (list, tuple)) or len(origin) < 2:
                    origin = (x0, y1)
                row_spans.append(
                    {
                        "text": new_texts.get(index, str(span.get("text") or "")),
                        "orig_text": str(span.get("text") or ""),
                        "origin": (float(origin[0]), float(origin[1])),
                        "font": span.get("font"),
                        "flags": span.get("flags"),
                        "size": float(span.get("size") or 10.0),
                        "color": span.get("color"),
                    }
                )
            boxes = [_span_box(spans[index]) for index in row]
            entries.append(
                {
                    "bbox": [
                        min(box[0] for box in boxes),
                        min(box[1] for box in boxes),
                        max(box[2] for box in boxes),
                        max(box[3] for box in boxes),
                    ],
                    "spans": row_spans,
                }
            )
        if entries:
            _fold_orphan_punctuation(entries)
            overlays[page_index] = entries
    return overlays


def _fold_orphan_punctuation(entries: list[dict[str, Any]]) -> None:
    """Move punctuation left on a blanked continuation line onto the row above."""
    for position, entry in enumerate(entries):
        stripped = "".join(span["text"] for span in entry["spans"]).strip()
        if not stripped or stripped.strip(" .,;:"):
            continue
        if position > 0:
            for earlier in range(position - 1, -1, -1):
                target = next(
                    (span for span in reversed(entries[earlier]["spans"]) if span["text"]),
                    None,
                )
                if target is not None:
                    target["text"] += stripped
                    break
        for span in entry["spans"]:
            span["text"] = ""


def _overlay_font_name(
    entry: dict[str, Any],
    *,
    sans_regular: str,
    sans_bold: str,
    serif_regular: str,
    serif_bold: str,
) -> str:
    font = str(entry.get("font") or "").lower()
    flags = int(entry.get("flags") or 0)
    bold = "bold" in font or bool(flags & 16)
    serif = "sans" not in font and any(marker in font for marker in _SERIF_FONT_MARKERS)
    if serif:
        return serif_bold if bold else serif_regular
    return sans_bold if bold else sans_regular


def _draw_overlay_span(
    c: canvas.Canvas,
    span: dict[str, Any],
    font_name: str,
    text: str,
    x: float,
    *,
    factor: float,
    scale_x: float,
    scale_y: float,
    page_height: float,
    x_offset: float,
    y_offset: float,
) -> None:
    color = span.get("color")
    c.setFillColor(
        colors.HexColor(color)
        if isinstance(color, str) and color.startswith("#")
        else colors.black
    )
    c.setFont(font_name, max(5.0, span["size"] * factor * scale_y))
    c.drawString(
        x_offset + x * scale_x,
        y_offset + (page_height - span["origin"][1]) * scale_y,
        text,
    )


def _draw_placeholder_overlays(
    c: canvas.Canvas,
    entries: list[dict[str, Any]],
    *,
    page_width: float,
    page_height: float,
    x_offset: float,
    y_offset: float,
    draw_width: float,
    draw_height: float,
    sans_regular: str,
    sans_bold: str,
    serif_regular: str,
    serif_bold: str,
) -> None:
    """Cover each affected row and redraw its spans left-to-right with data."""
    scale_x = draw_width / page_width if page_width else 1.0
    scale_y = draw_height / page_height if page_height else 1.0
    right_edge = page_width - 18.0

    for entry in entries:
        x0, y0, x1, y1 = entry["bbox"]
        x0 = max(0.0, x0 - 2.0)
        y0 -= 1.0
        x1 = page_width - 18.0
        y1 += 1.0
        c.setFillColor(colors.white)
        c.rect(
            x_offset + x0 * scale_x,
            y_offset + (page_height - y1) * scale_y,
            max(1.0, (x1 - x0) * scale_x),
            max(1.0, (y1 - y0) * scale_y),
            fill=1,
            stroke=0,
        )
        row_spans = entry["spans"]
        combined = "".join(span["text"] for span in row_spans)
        if not combined.strip(" .,;:·-—"):
            continue

        metrics: list[tuple[dict[str, Any], str, float, float, float]] = []
        previous_right = None
        column_layout = False
        for span in row_spans:
            font_name = _overlay_font_name(
                span,
                sans_regular=sans_regular,
                sans_bold=sans_bold,
                serif_regular=serif_regular,
                serif_bold=serif_bold,
            )
            size = span["size"]
            orig_text = span["orig_text"]
            new_text = span["text"]
            old_width = pdfmetrics.stringWidth(orig_text, font_name, size) if orig_text else 0.0
            new_width = pdfmetrics.stringWidth(new_text, font_name, size) if new_text else 0.0
            gap = 0.0 if previous_right is None else span["origin"][0] - previous_right
            if gap > 48.0:
                column_layout = True
            metrics.append((span, font_name, old_width, new_width, gap))
            previous_right = span["origin"][0] + old_width

        start_x = row_spans[0]["origin"][0]
        available = max(12.0, right_edge - start_x)

        if column_layout:
            delta = 0.0
            rightmost = start_x
            for span, _font, old_width, new_width, _gap in metrics:
                rightmost = max(rightmost, span["origin"][0] + delta + new_width)
                delta += new_width - old_width
            width_span = rightmost - start_x
            factor = available / width_span if width_span > available > 0 else 1.0
            delta = 0.0
            for span, font_name, old_width, new_width, _gap in metrics:
                text = span["text"]
                if text:
                    _draw_overlay_span(
                        c, span, font_name, text,
                        span["origin"][0] + delta,
                        factor=factor, scale_x=scale_x, scale_y=scale_y,
                        page_height=page_height, x_offset=x_offset, y_offset=y_offset,
                    )
                delta += (new_width - old_width) * factor
        else:
            total = 0.0
            drawn = False
            for span, font_name, _old, new_width, gap in metrics:
                if not span["text"]:
                    continue
                if drawn and gap > 0.6:
                    total += pdfmetrics.stringWidth(" ", font_name, span["size"])
                total += new_width
                drawn = True
            factor = available / total if total > available > 0 else 1.0
            run_x = start_x
            drawn = False
            for span, font_name, _old, new_width, gap in metrics:
                text = span["text"]
                if not text:
                    continue
                if drawn and gap > 0.6:
                    run_x += pdfmetrics.stringWidth(" ", font_name, span["size"] * factor)
                _draw_overlay_span(
                    c, span, font_name, text, run_x,
                    factor=factor, scale_x=scale_x, scale_y=scale_y,
                    page_height=page_height, x_offset=x_offset, y_offset=y_offset,
                )
                run_x += new_width * factor
                drawn = True


def render_custom_template_pdf(
    template_pdf_path: Path,
    doc_type: DocumentType,
    ctx: dict[str, Any],
) -> bytes:
    """Fill an admin-uploaded custom PDF layout with user data and registry metadata.

    Renders every page of the admin's uploaded PDF as the exact layout background
    (stamping registry number, date, and volunteer name on page 1) and appends a
    clean filled-data annex page with all user fields and logged hours.
    """
    import pypdfium2 as pdfium

    regular, bold = _ensure_fonts()
    serif_regular, serif_bold = _ensure_serif_fonts()
    pdf_doc = pdfium.PdfDocument(str(template_pdf_path))
    registry_box = _find_registry_box(template_pdf_path)
    overlays = _placeholder_overlays(template_pdf_path, ctx)
    v = ctx["volunteer"]
    reg_no = ctx["registry_number"]
    issue_date = ctx["issue_date"]
    version = ctx.get("template_version", 1)

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    page_w, page_h = A4

    try:
        for index in range(len(pdf_doc)):
            page = pdf_doc[index]
            pil_image = page.render(scale=2).to_pil()
            img_w, img_h = pil_image.size
            scale = min(page_w / img_w, page_h / img_h)
            draw_w = img_w * scale
            draw_h = img_h * scale
            x_offset = (page_w - draw_w) / 2
            y_offset = (page_h - draw_h) / 2
            c.drawImage(
                ImageReader(pil_image),
                x_offset,
                y_offset,
                width=draw_w,
                height=draw_h,
            )

            pdf_page_width, pdf_page_height = (
                float(part) for part in page.get_size()
            )
            entries = overlays.get(index)
            if entries:
                _draw_placeholder_overlays(
                    c,
                    entries,
                    page_width=pdf_page_width,
                    page_height=pdf_page_height,
                    x_offset=x_offset,
                    y_offset=y_offset,
                    draw_width=draw_w,
                    draw_height=draw_h,
                    sans_regular=regular,
                    sans_bold=bold,
                    serif_regular=serif_regular,
                    serif_bold=serif_bold,
                )

            # Stamp the official registry/date in the template's own header box,
            # falling back to the light stamp when no such box exists.
            if index == 0:
                if registry_box is not None:
                    _draw_registry_box(
                        c,
                        registry_box,
                        page_width=pdf_page_width,
                        page_height=pdf_page_height,
                        x_offset=x_offset,
                        y_offset=y_offset,
                        draw_width=draw_w,
                        draw_height=draw_h,
                        regular=regular,
                        bold=bold,
                        registry_number=reg_no,
                        issue_date=issue_date,
                    )
                else:
                    box_w = 78 * mm
                    box_h = 18 * mm
                    box_x = page_w - box_w - 10 * mm
                    box_y = page_h - box_h - 8 * mm
                    c.setFillColor(colors.Color(0.95, 0.97, 1.0, alpha=0.92))
                    c.setStrokeColor(ROSPIN_NAVY)
                    c.setLineWidth(0.8)
                    c.roundRect(box_x, box_y, box_w, box_h, 3, fill=1, stroke=1)
                    c.setFillColor(ROSPIN_NAVY)
                    c.setFont(bold, 8)
                    c.drawString(
                        box_x + 4 * mm,
                        box_y + 12.5 * mm,
                        f"Nr. registru: {reg_no}  |  Data: {issue_date}",
                    )
                    c.setFont(regular, 7.5)
                    c.drawString(box_x + 4 * mm, box_y + 7.5 * mm, f"Voluntar: {v['name'][:36]}")
                    c.drawString(
                        box_x + 4 * mm,
                        box_y + 3 * mm,
                        f"ROSPIN {doc_type.value} · Șablon personalizat v{version}",
                    )

            c.showPage()
    finally:
        pdf_doc.close()

    # Append a structured filled-data annex page so all user data is always present
    c.setFillColor(ROSPIN_NAVY)
    c.rect(0, page_h - 24 * mm, page_w, 24 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(bold, 12)
    c.drawString(18 * mm, page_h - 12 * mm, f"DATE COMPLETATE – {TEMPLATE_SPEC_MAP[doc_type].title.upper()}")
    c.setFont(regular, 9)
    c.drawString(
        18 * mm,
        page_h - 19 * mm,
        f"Nr. registru: {reg_no}  ·  Data: {issue_date}  ·  Șablon personalizat v{version}",
    )

    y = page_h - 36 * mm
    rows: list[tuple[str, str]] = [
        ("Organizația gazdă", ORG_INFO["name"]),
        ("Nume și prenume voluntar", str(v["name"])),
        ("CNP", str(v["cnp"])),
        ("Act de identitate", str(v["id_document"])),
        ("Adresă de domiciliu", str(v["address"])),
        ("Data nașterii", str(v["birthDate"] or "—")),
        ("Email / Telefon", f"{v['email']} · {v['phone']}"),
        ("Filială ROSPIN", str(v["branch"] or "Toate filialele")),
        ("Coordonator", str(ctx.get("coordinator_name") or "Coordonator Voluntari ROSPIN")),
    ]
    if ctx.get("contract_number"):
        rows.append(("Contract referință", f"{ctx['contract_number']} / {ctx.get('contract_date', '—')}"))
    if doc_type in {DocumentType.CERTIFICAT, DocumentType.RAPORT_ACTIVITATE}:
        rows.append(("Număr total de ore", f"{ctx.get('total_hours', 0)} ore"))
    if ctx.get("parent"):
        p = ctx["parent"]
        rows.append(("Părinte / Tutore legal", f"{p['parentName']} ({p.get('parentContact') or 'acord înregistrat'})"))

    for label, value in rows:
        c.setFillColor(ROSPIN_LIGHT)
        c.rect(18 * mm, y - 2 * mm, 54 * mm, 8 * mm, fill=1, stroke=0)
        c.setStrokeColor(BORDER_GRAY)
        c.rect(18 * mm, y - 2 * mm, 174 * mm, 8 * mm, fill=0, stroke=1)
        c.setFillColor(ROSPIN_NAVY)
        c.setFont(bold, 8.5)
        c.drawString(20 * mm, y + 0.5 * mm, label)
        c.setFillColor(TEXT_DARK)
        c.setFont(regular, 8.5)
        c.drawString(75 * mm, y + 0.5 * mm, value[:78])
        y -= 8 * mm

    entries = ctx.get("hours_entries") or []
    if entries and y > 45 * mm:
        y -= 6 * mm
        c.setFillColor(ROSPIN_ACCENT)
        c.setFont(bold, 10)
        c.drawString(18 * mm, y, "Activități și ore înregistrate:")
        y -= 6 * mm
        c.setFont(regular, 8.5)
        c.setFillColor(TEXT_DARK)
        for item in entries[:10]:
            line = f"• {item['activityDate']} ({item['hours']}h): {item['activityDescription']}"
            c.drawString(20 * mm, y, line[:95])
            y -= 5 * mm
            if y < 30 * mm:
                break

    c.setFont(regular, 8)
    c.setFillColor(TEXT_MUTED)
    c.drawString(
        18 * mm,
        16 * mm,
        "Voluntarul și organizația gazdă răspund pentru corectitudinea datelor (Legea 78/2014).",
    )
    c.showPage()
    c.save()
    return buffer.getvalue()


def _migrate_template_storage(db: sqlite3.Connection) -> None:
    """Keep template files in ``templates/`` and generated documents in ``documents/``."""
    target_dir = templates_dir()
    generated_dir = documents_dir()
    if generated_dir.resolve() == target_dir.resolve():
        return

    rows = db.execute(
        'SELECT id, docType, version, filePath FROM "DocumentTemplate"'
    ).fetchall()
    moved = 0
    for row in rows:
        path = Path(row["filePath"])
        try:
            in_generated_dir = path.parent.resolve() == generated_dir.resolve()
        except OSError:
            in_generated_dir = False
        if not in_generated_dir or not path.is_file():
            continue

        slug = document_slug(DocumentType(row["docType"]))
        new_path = target_dir / f"{slug}_v{int(row['version'])}.pdf"
        if not new_path.exists():
            os.replace(path, new_path)
        old_source = path.with_suffix(".source.pdf")
        new_source = new_path.with_suffix(".source.pdf")
        if old_source.is_file() and not new_source.exists():
            os.replace(old_source, new_source)
        db.execute(
            'UPDATE "DocumentTemplate" SET filePath = ? WHERE id = ?',
            (str(new_path), int(row["id"])),
        )
        moved += 1
    if moved:
        db.commit()


def _migrate_layout_storage() -> None:
    """Move template ``*.layout.json`` sidecars into ``data/layouts/``."""
    target_dir = layouts_dir()
    for source_dir in (templates_dir(), documents_dir()):
        if source_dir.resolve() == target_dir.resolve():
            continue
        for layout in source_dir.glob("*.layout.json"):
            if not layout.is_file():
                continue
            target = target_dir / layout.name
            if target.exists():
                target.unlink(missing_ok=True)
            os.replace(layout, target)


def ensure_default_templates(
    db: sqlite3.Connection,
    doc_types: Iterable[DocumentType] | None = None,
    *,
    seed_missing: bool = True,
) -> None:
    """Repair existing templates and optionally seed missing built-in ones.

    ``doc_types`` limits the work to specific document types (``None`` = all).
    With ``seed_missing=False`` only files/sidecars for existing rows are
    repaired; no default template is created.
    """
    from .pdf_decompose import write_layout_sidecar

    _migrate_template_storage(db)
    _migrate_layout_storage()
    selected = set(doc_types) if doc_types is not None else None
    specs = [
        spec
        for spec in TEMPLATE_SPECS
        if selected is None or spec.doc_type in selected
    ]
    now = utcnow().isoformat()
    t_dir = templates_dir()
    ctx = blank_context()

    for spec in specs:
        existing = db.execute(
            'SELECT id, filePath FROM "DocumentTemplate" WHERE docType = ? ORDER BY version DESC LIMIT 1',
            (spec.doc_type.value,),
        ).fetchone()
        if existing is not None:
            # Regenerate the file if it was deleted on disk
            path = Path(existing["filePath"])
            if not path.is_file():
                pdf_bytes = render_standard_pdf(spec.doc_type, ctx)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(pdf_bytes)
            if not (layouts_dir() / f"{path.stem}.layout.json").is_file():
                write_layout_sidecar(path, output_dir=layouts_dir())
            continue

        if not seed_missing:
            continue

        pdf_bytes = render_standard_pdf(spec.doc_type, ctx)
        file_path = t_dir / f"{spec.slug}_v1.pdf"
        file_path.write_bytes(pdf_bytes)
        write_layout_sidecar(file_path, output_dir=layouts_dir())
        db.execute(
            """
            INSERT INTO "DocumentTemplate" (
                docType, version, title, description, filePath,
                sha256Hash, isCustomUpload, isActive, uploadedBy, createdAt
            )
            VALUES (?, 1, ?, ?, ?, ?, 0, 1, NULL, ?)
            """,
            (
                spec.doc_type.value,
                spec.title,
                spec.description,
                str(file_path),
                sha256_bytes(pdf_bytes),
                now,
            ),
        )
    db.commit()
    refresh_layout_manifest(db)


def extract_pdf_text(pdf_source: bytes | Path) -> str:
    """Extract readable text from all pages of a PDF for full-text search indexing."""
    try:
        import pymupdf

        if isinstance(pdf_source, Path):
            document = pymupdf.open(str(pdf_source))
        else:
            document = pymupdf.open(stream=pdf_source, filetype="pdf")
        try:
            parts = [cast(str, page.get_text("text")) for page in document]
        finally:
            document.close()
        text = " ".join(" ".join(parts).split())
        if text:
            return text
    except Exception:  # noqa: BLE001, S110 - fall back to pypdfium2
        pass

    import pypdfium2 as pdfium

    source = str(pdf_source) if isinstance(pdf_source, Path) else pdf_source
    pdf_doc = pdfium.PdfDocument(source)
    parts: list[str] = []
    try:
        for i in range(len(pdf_doc)):
            page = pdf_doc[i]
            textpage = page.get_textpage()
            try:
                raw = textpage.get_text_range()
            finally:
                textpage.close()
            if raw:
                parts.append(raw)
    finally:
        pdf_doc.close()

    return " ".join(" ".join(parts).split())


def index_generated_document(
    db: sqlite3.Connection,
    *,
    document_id: int,
    registry_number: str,
    doc_type: str,
    volunteer_name: str,
    branch: str | None,
    pdf_source: bytes | Path,
    extra_text: str = "",
) -> None:
    """Index a generated PDF's extracted text into the SQLite FTS5 virtual table."""
    extracted = extract_pdf_text(pdf_source)
    content = f"{extracted} {extra_text}".strip() if extra_text else extracted
    db.execute(
        'DELETE FROM "DocumentSearchIndex" WHERE documentId = ?',
        (document_id,),
    )
    db.execute(
        """
        INSERT INTO "DocumentSearchIndex" (
            documentId, registryNumber, docType, volunteerName, branch, content
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            document_id,
            registry_number,
            doc_type,
            volunteer_name,
            branch or "",
            content,
        ),
    )


def backfill_search_index(db: sqlite3.Connection) -> int:
    """Prune orphaned FTS5 rows and index any unindexed GeneratedDocument rows."""
    db.execute(
        'DELETE FROM "DocumentSearchIndex" WHERE documentId NOT IN (SELECT id FROM "GeneratedDocument")'
    )
    rows = db.execute(
        """
        SELECT
            d.id,
            d.registryNumber,
            d.docType,
            d.filePath,
            u.name AS volunteerName,
            u.branch AS branch
        FROM "GeneratedDocument" d
        JOIN "User" u ON u.id = d.userId
        WHERE d.id NOT IN (SELECT documentId FROM "DocumentSearchIndex")
        """
    ).fetchall()

    indexed = 0
    for row in rows:
        path = Path(row["filePath"])
        if not path.is_file():
            continue
        index_generated_document(
            db,
            document_id=int(row["id"]),
            registry_number=row["registryNumber"],
            doc_type=row["docType"],
            volunteer_name=row["volunteerName"],
            branch=row["branch"],
            pdf_source=path,
        )
        indexed += 1

    if indexed:
        db.commit()
    return indexed


_QUERY_TERM_RE = re.compile(r'"([^"]+)"|(\S+)')
_QUERY_OPS = {"AND", "OR", "NOT"}


def _fold_char(ch: str) -> str:
    """Fold a single character to lowercase ASCII while keeping 1:1 index alignment."""
    if ch.isascii():
        return ch.lower()
    decomposed = unicodedata.normalize("NFKD", ch)
    for part in decomposed:
        if part.isascii() and not unicodedata.combining(part):
            return part.lower()
    return ch.lower()


def extract_search_terms(raw_query: str) -> list[tuple[str, bool]]:
    """Return ``(normalized_term, is_prefix)`` pairs from a user search query."""
    terms: list[tuple[str, bool]] = []
    for phrase, token in _QUERY_TERM_RE.findall(raw_query):
        if phrase:
            folded = "".join(_fold_char(c) for c in phrase.strip())
            if folded:
                terms.append((folded, False))
            continue
        if token in _QUERY_OPS:
            continue
        is_prefix = token.endswith("*") and len(token) > 1
        raw_word = token[:-1] if is_prefix else token
        folded = "".join(_fold_char(c) for c in raw_word.strip())
        if folded:
            terms.append((folded, is_prefix))
    return terms


def _find_term_boxes(
    textpage: Any,
    terms: list[tuple[str, bool]],
) -> list[tuple[float, float, float, float]]:
    """Find PDF-coordinate bounding boxes ``(l, b, r, t)`` for all matched terms."""
    if not terms:
        return []
    raw_text = textpage.get_text_range() or ""
    if not raw_text:
        return []

    folded_text = "".join(_fold_char(c) for c in raw_text)
    spans: list[tuple[int, int]] = []
    for term, is_prefix in terms:
        if is_prefix:
            pattern = re.compile(rf"(?<!\w){re.escape(term)}\w*")
        else:
            pattern = re.compile(re.escape(term))
        for match in pattern.finditer(folded_text):
            spans.append((match.start(), match.end()))

    boxes: list[tuple[float, float, float, float]] = []
    for start, end in spans:
        line_box: list[float] | None = None
        for idx in range(start, end):
            if raw_text[idx].isspace():
                continue
            try:
                left, bottom, right, top = textpage.get_charbox(idx)
            except (IndexError, ValueError, RuntimeError):
                continue
            if right <= left or top <= bottom:
                continue
            if line_box is None:
                line_box = [left, bottom, right, top]
            elif abs(bottom - line_box[1]) > 8.0:
                boxes.append(tuple(line_box))  # type: ignore[arg-type]
                line_box = [left, bottom, right, top]
            else:
                line_box[0] = min(line_box[0], left)
                line_box[1] = min(line_box[1], bottom)
                line_box[2] = max(line_box[2], right)
                line_box[3] = max(line_box[3], top)
        if line_box is not None:
            boxes.append(tuple(line_box))  # type: ignore[arg-type]
    return boxes


def render_highlighted_pdf(pdf_path: Path, query: str) -> bytes:
    """Return a copy of the PDF with yellow highlights over every matched search term."""
    import pypdfium2 as pdfium

    terms = extract_search_terms(query)
    if not terms:
        return pdf_path.read_bytes()

    pdf_doc = pdfium.PdfDocument(str(pdf_path))
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    try:
        for index in range(len(pdf_doc)):
            page = pdf_doc[index]
            page_w, page_h = page.get_size()
            c.setPageSize((page_w, page_h))

            pil_image = page.render(scale=2).to_pil()
            c.drawImage(ImageReader(pil_image), 0, 0, width=page_w, height=page_h)

            tp = page.get_textpage()
            try:
                boxes = _find_term_boxes(tp, terms)
            finally:
                tp.close()

            if boxes:
                c.saveState()
                c.setFillColor(colors.Color(1.0, 0.92, 0.23, alpha=0.45))
                c.setStrokeColor(colors.Color(0.95, 0.72, 0.0, alpha=0.8))
                c.setLineWidth(0.6)
                pad = 1.5
                for left, bottom, right, top in boxes:
                    c.roundRect(
                        left - pad,
                        bottom - pad,
                        (right - left) + 2 * pad,
                        (top - bottom) + 2 * pad,
                        1.5,
                        fill=1,
                        stroke=1,
                    )
                c.restoreState()

            c.showPage()
    finally:
        pdf_doc.close()

    c.save()
    return buffer.getvalue()


def render_highlighted_page_png(
    pdf_path: Path,
    query: str,
    page_number: int | None = None,
) -> tuple[bytes, int, int]:
    """Render a PDF page as PNG with yellow highlights over matched terms.

    If ``page_number`` is ``None``, automatically picks the first page containing
    a match (falling back to page 1). Returns ``(png_bytes, rendered_page, match_count)``.
    """
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    terms = extract_search_terms(query)
    pdf_doc = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(pdf_doc)
        if total_pages == 0:
            raise ValueError("PDF has no pages.")

        chosen_index = 0
        chosen_boxes: list[tuple[float, float, float, float]] = []

        if page_number is not None:
            chosen_index = max(0, min(page_number - 1, total_pages - 1))
            tp = pdf_doc[chosen_index].get_textpage()
            try:
                chosen_boxes = _find_term_boxes(tp, terms)
            finally:
                tp.close()
        else:
            for idx in range(total_pages):
                tp = pdf_doc[idx].get_textpage()
                try:
                    boxes = _find_term_boxes(tp, terms)
                finally:
                    tp.close()
                if boxes:
                    chosen_index = idx
                    chosen_boxes = boxes
                    break

        page = pdf_doc[chosen_index]
        _page_w, page_h = page.get_size()
        scale = 2
        base_img = page.render(scale=scale).to_pil().convert("RGBA")

        if chosen_boxes:
            overlay = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            pad = 2.0 * scale
            for left, bottom, right, top in chosen_boxes:
                x0 = left * scale - pad
                x1 = right * scale + pad
                y0 = (page_h - top) * scale - pad
                y1 = (page_h - bottom) * scale + pad
                draw.rounded_rectangle(
                    [x0, y0, x1, y1],
                    radius=3,
                    fill=(255, 235, 59, 120),
                    outline=(230, 165, 0, 220),
                    width=2,
                )
            base_img = Image.alpha_composite(base_img, overlay)

        out = io.BytesIO()
        base_img.convert("RGB").save(out, format="PNG")
        return out.getvalue(), chosen_index + 1, len(chosen_boxes)
    finally:
        pdf_doc.close()
