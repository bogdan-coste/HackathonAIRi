"""Reproduce render_custom_template_pdf on the model contract (not shipped)."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from hackathon.api.models.domain import DocumentType
from hackathon.api.services.pdf_decompose import decompose_pdf, render_decomposition
from hackathon.api.services.pdf_templates import blank_context, render_custom_template_pdf

source = Path("ROSPIN_Model_Contract_Colaborare_si_Parteneriat_Actualizat(1).pdf")
blank_path = Path("scripts/_model_template.pdf")
blank_path.write_bytes(render_decomposition(decompose_pdf(source, include_images=True), blank=True))

ctx = blank_context()
ctx.update(
    {
        "registry_number": "2026/007",
        "issue_date": "2026-12-13",
        "contract_number": "2026/007",
        "contract_date": "2026-12-13",
        "period_end": "2027-06-30",
        "coordinator_name": "Ana Popescu",
        "activities_summary": "Ateliere de robotică și observații astronomice pentru elevi.",
        "competencies": "Comunicare, lucru în echipă, management de proiect.",
        "template_version": 2,
    }
)
ctx["volunteer"].update(
    {
        "name": "Ion Popescu",
        "cnp": "2990101123457",
        "address": "Str. Exemplu nr. 10, Cluj-Napoca",
        "email": "ion.popescu@example.com",
        "phone": "+40740123456",
        "branch": "CLUJ_NAPOCA",
    }
)

pdf_bytes = render_custom_template_pdf(blank_path, DocumentType.CONTRACT, ctx)
doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
print("pages", len(doc))
for index, page in enumerate(doc):
    text = " ".join(page.get_text("text").split())
    print(f"--- page {index + 1} ({len(text)} chars)")
    print(text[:520])
doc[0].get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6)).save("scripts/_model_filled_p1.png")
doc[1].get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6)).save("scripts/_model_filled_p2.png")
doc.close()
