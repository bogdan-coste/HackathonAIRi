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
from datetime import date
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


def _normalize_label(text: str) -> str:
    """Normalize a PDF label span for diacritic- and case-insensitive matching."""
    import unicodedata

    cleaned = " ".join(text.replace("\xa0", " ").replace("\xad", "-").split())
    decomposed = unicodedata.normalize("NFKD", cleaned)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return ascii_only.strip(" :·-").lower()


def _build_custom_field_values(doc_type: DocumentType, ctx: dict[str, Any]) -> list[tuple[str, str]]:
    """Ordered (label_prefix, value) pairs for in-place custom PDF template filling."""
    v = ctx["volunteer"]
    issue_date = str(ctx["issue_date"])
    period = f"{ctx.get('period_start') or issue_date} – {ctx.get('period_end') or issue_date}"
    activities = (
        str(ctx.get("activities_summary") or "").strip()
        or "Activități educaționale, ateliere STEM/spațiale și organizare evenimente ROSPIN"
    )
    competencies = (
        str(ctx.get("competencies") or "").strip()
        or "Comunicare, lucru în echipă, management de proiecte educaționale spațiale."
    )
    health = str(
        ctx.get("health_requirements")
        or "Apt din punct de vedere medical pentru activități educaționale și organizatorice."
    )
    sep = " " if competencies.endswith((".", ";")) else "; "
    competencies_and_health = (
        f"{competencies}{sep}{health}" if health.lower() not in competencies.lower() else competencies
    )
    coordinator = str(ctx.get("coordinator_name") or "Coordonator Voluntari ROSPIN")
    branch_raw = str(v.get("branch") or "Toate filialele")
    branch_rospin = f"ROSPIN {v['branch']}" if v.get("branch") else "ROSPIN"
    email_phone = f"{v['email']} · {v['phone']}" if v.get("phone") else str(v["email"])
    responsibilities = (
        "Participare activă, raportarea orelor lucrate, respectarea termenelor și a codului de conduită."
    )
    hours_text = f"{ctx.get('total_hours', 0)} ore"
    parent_text = ""
    if ctx.get("parent"):
        p = ctx["parent"]
        parent_text = f"{p['parentName']} ({p.get('parentContact') or 'acord înregistrat'})"

    # More specific prefixes must come before shorter prefixes (e.g. 'filiala / departament' before 'filiala').
    return [
        ("nume si prenume", str(v["name"])),
        ("nume complet", str(v["name"])),
        ("cnp", str(v["cnp"])),
        ("act de identitate", str(v["id_document"])),
        ("adresa de domiciliu", str(v["address"])),
        ("adresa", str(v["address"])),
        ("data nasterii", str(v.get("birthDate") or "—")),
        ("email / telefon", email_phone),
        ("email", str(v["email"])),
        ("telefon", str(v.get("phone") or "—")),
        ("filiala / departament", branch_raw),
        ("filiala", branch_rospin),
        ("activitati principale", activities),
        ("activitati atribuite", activities),
        ("perioada de desfasurare", period),
        ("perioada", period),
        ("coordonator desemnat", coordinator),
        ("coordonator direct", coordinator),
        ("competente si stare de sanatate", competencies_and_health),
        ("competente urmarite", competencies),
        ("competente", competencies),
        ("responsabilitati", responsibilities),
        ("numar total de ore", hours_text),
        ("total ore", hours_text),
        ("ore de voluntariat", hours_text),
        ("parinte", parent_text or "—"),
        ("tutore", parent_text or "—"),
        ("contract referinta", f"{ctx.get('contract_number', '—')} / {ctx.get('contract_date', '—')}"),
    ]


def _fill_custom_template_in_place(
    template_pdf_path: Path,
    doc_type: DocumentType,
    ctx: dict[str, Any],
) -> tuple[bytes, int]:
    """Fill recognized label fields directly inside a vector/blanked custom PDF using PyMuPDF."""
    import pymupdf

    from .pdf_decompose import _font_files

    font_paths = _font_files()
    reg_font_file = font_paths.get("regular")
    bold_font_file = font_paths.get("bold") or reg_font_file

    field_rules = _build_custom_field_values(doc_type, ctx)
    v = ctx["volunteer"]
    reg_no = str(ctx["registry_number"])
    issue_date = str(ctx["issue_date"])
    coordinator = str(ctx.get("coordinator_name") or "Coordonator Voluntari ROSPIN")

    doc = pymupdf.open(str(template_pdf_path))
    filled_count = 0
    try:
        for page in doc:
            reg_name = "rospin_reg" if reg_font_file else "helv"
            bold_name = "rospin_bold" if bold_font_file else "hebo"
            if reg_font_file:
                page.insert_font(fontname=reg_name, fontfile=reg_font_file)
            if bold_font_file:
                page.insert_font(fontname=bold_name, fontfile=bold_font_file)

            page_w = float(page.rect.width)
            spans: list[dict[str, Any]] = []
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        txt = str(span.get("text") or "").strip()
                        if txt:
                            spans.append(span)

            # Determine a consistent value-column x start for table rows on this page.
            table_label_spans: list[tuple[dict[str, Any], str]] = []
            for span in spans:
                norm = _normalize_label(str(span.get("text") or ""))
                if not norm:
                    continue
                x0 = float(span["bbox"][0])
                # Table labels live in the left half of the page and are short labels.
                if x0 < page_w * 0.35 and len(norm) <= 45:
                    for prefix, value in field_rules:
                        if norm == prefix or norm.startswith((prefix + " ", prefix + "(")):
                            table_label_spans.append((span, value))
                            break

            if table_label_spans:
                max_label_x1 = max(float(sp["bbox"][2]) for sp, _ in table_label_spans)
                value_x = min(max(max_label_x1 + 14.0, page_w * 0.41), page_w * 0.50)
                right_margin = page_w - 46.0

                for idx, (span, value) in enumerate(table_label_spans):
                    _, y0, _, y1 = [float(c) for c in span["bbox"]]
                    # Compute available vertical space until the next label row (or default 24pt)
                    next_y0 = None
                    for other_sp, _ in table_label_spans:
                        oy0 = float(other_sp["bbox"][1])
                        if oy0 > y1 + 2.0 and (next_y0 is None or oy0 < next_y0):
                            next_y0 = oy0
                    row_h = min(max((next_y0 - y0 - 4.0) if next_y0 else 28.0, 16.0), 48.0)
                    rect = pymupdf.Rect(value_x, y0 - 2.0, right_margin, y0 + row_h)
                    page.insert_textbox(
                        rect,
                        value,
                        fontsize=9.0,
                        fontname=reg_name,
                        color=(0.11, 0.14, 0.22),
                        align=pymupdf.TEXT_ALIGN_LEFT,
                    )
                    filled_count += 1

            # Fill signature box: 'Coordonator:' and 'VOLUNTAR' name
            for span in spans:
                raw_txt = str(span.get("text") or "")
                norm = _normalize_label(raw_txt)
                x0, y0, x1, y1 = [float(c) for c in span["bbox"]]

                if norm == "coordonator" and raw_txt.strip().endswith(":"):
                    page.insert_text(
                        pymupdf.Point(x1 + 4.0, y1 - 1.5),
                        coordinator,
                        fontsize=float(span.get("size") or 8.5),
                        fontname=reg_name,
                        color=(0.25, 0.30, 0.38),
                    )
                    filled_count += 1

                elif norm == "voluntar" and x0 > page_w * 0.45:
                    # Cover any leftover placeholder name (e.g. 'Ana Popescu') between VOLUNTAR and Semnătură
                    cover = pymupdf.Rect(x0 - 2.0, y1 + 1.0, page_w - 50.0, y1 + 22.0)
                    page.draw_rect(cover, color=None, fill=(1.0, 1.0, 1.0))
                    page.insert_text(
                        pymupdf.Point(x0, y1 + 14.0),
                        str(v["name"]),
                        fontsize=11.0,
                        fontname=bold_name,
                        color=(0.07, 0.13, 0.25),
                    )
                    filled_count += 1

                elif "nr. registru" in norm and raw_txt.strip().lower().endswith("registru"):
                    page.insert_text(
                        pymupdf.Point(x1 + 3.0, y1 - 1.0),
                        reg_no,
                        fontsize=float(span.get("size") or 7.5),
                        fontname=reg_name,
                        color=(0.45, 0.48, 0.55),
                    )
                    filled_count += 1

            # Stamp crisp NR. REGISTRU / DATA inside the top-right header badge if it's blank
            has_reg_in_header = any(
                float(sp["bbox"][1]) < 95.0 and float(sp["bbox"][0]) > page_w * 0.55
                for sp in spans
            )
            if filled_count >= 3 and not has_reg_in_header:
                # Place in the dark-blue top-right badge area
                badge_x = page_w - 186.0
                page.insert_text(
                    pymupdf.Point(badge_x + 12.0, 49.0),
                    "NR. REGISTRU",
                    fontsize=7.0,
                    fontname=reg_name,
                    color=(0.68, 0.76, 0.88),
                )
                page.insert_text(
                    pymupdf.Point(badge_x + 76.0, 49.0),
                    reg_no,
                    fontsize=10.0,
                    fontname=bold_name,
                    color=(1.0, 1.0, 1.0),
                )
                page.insert_text(
                    pymupdf.Point(badge_x + 12.0, 68.0),
                    "DATA",
                    fontsize=7.0,
                    fontname=reg_name,
                    color=(0.68, 0.76, 0.88),
                )
                page.insert_text(
                    pymupdf.Point(badge_x + 76.0, 68.0),
                    issue_date,
                    fontsize=10.0,
                    fontname=bold_name,
                    color=(1.0, 1.0, 1.0),
                )

        return doc.tobytes(deflate=True), filled_count
    finally:
        doc.close()


def render_custom_template_pdf(
    template_pdf_path: Path,
    doc_type: DocumentType,
    ctx: dict[str, Any],
) -> bytes:
    """Fill an admin-uploaded custom PDF layout with user data and registry metadata.

    When the uploaded template contains recognizable form labels, fills every
    field directly in-place on the crisp vector PDF pages. For arbitrary custom
    artwork/scanned layouts without recognizable labels, stamps registry metadata
    on page 1 and appends a clean filled-data summary page.
    """
    try:
        in_place_bytes, filled_count = _fill_custom_template_in_place(
            template_pdf_path, doc_type, ctx
        )
        if filled_count >= 3:
            return in_place_bytes
    except (OSError, RuntimeError, ValueError):
        pass

    import pypdfium2 as pdfium

    regular, bold = _ensure_fonts()
    pdf_doc = pdfium.PdfDocument(str(template_pdf_path))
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

            # Stamp official registry & volunteer header on page 1
            if index == 0:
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
                c.drawString(box_x + 4 * mm, box_y + 12.5 * mm, f"Nr. registru: {reg_no}  |  Data: {issue_date}")
                c.setFont(regular, 7.5)
                c.drawString(box_x + 4 * mm, box_y + 7.5 * mm, f"Voluntar: {v['name'][:36]}")
                c.drawString(box_x + 4 * mm, box_y + 3 * mm, f"ROSPIN {doc_type.value} · Șablon personalizat v{version}")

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
    ctx["issue_date"] = date.today().isoformat()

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
