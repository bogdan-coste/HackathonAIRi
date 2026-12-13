"""End-to-end automated tests for ROSPIN Platform – Module 1 (Tema 1)."""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from reportlab.pdfgen import canvas as rl_canvas


def _make_custom_pdf() -> bytes:
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 720, "CUSTOM ADMIN CONTRACT LAYOUT V2")
    c.showPage()
    c.save()
    return buf.getvalue()


class Tema1AcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="rospin-tema1-test-"))
        self.db_path = self.tmp_dir / "test.db"
        os.environ["DATABASE_PATH"] = str(self.db_path)

        from hackathon.api.core import config

        config.settings = config.load_settings()

        from fastapi.testclient import TestClient

        from hackathon.api.core.database import connect, init_db
        from hackathon.api.main import app
        from hackathon.api.services.pdf_templates import ensure_default_templates
        from hackathon.api.services.seed import seed_demo_data

        init_db()
        db = connect()
        try:
            ensure_default_templates(db)
            seed_demo_data(db)
        finally:
            db.close()

        self._client_cm = TestClient(app)
        self.client = self._client_cm.__enter__()

    def tearDown(self) -> None:
        self._client_cm.__exit__(None, None, None)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _login_demo(self, username: str) -> tuple[dict, dict[str, str]]:
        resp = self.client.post("/auth/demo-login", json={"username": username})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        return body["user"], {"Authorization": f"Bearer {body['access_token']}"}

    def test_full_acceptance_flow_and_rbac(self) -> None:
        from hackathon.api.services.pdf_templates import extract_pdf_text

        _, admin_h = self._login_demo("admin")
        _, resp_h = self._login_demo("responsabil.voluntari")
        _, coord_h = self._login_demo("coordonator.cluj")
        vol_u, vol_h = self._login_demo("voluntar")
        _, part_h = self._login_demo("participant")
        minor17_u, _ = self._login_demo("minor17")

        # 1. Acceptance Test #1: Responsabil adds Ana Popescu and generates contract (#1)
        r_ana = self.client.post(
            "/documents/volunteers",
            headers=resp_h,
            json={
                "full_name": "Ana Popescu",
                "cnp": "2990101123457",
                "id_document_series": "CJ",
                "id_document_number": "654321",
                "address": "Str. Florilor 12, Cluj-Napoca, Cluj",
                "date_of_birth": "1999-01-01",
                "branch": "CLUJ_NAPOCA",
                "email": "ana.popescu@example.com",
                "phone": "+40723000111",
            },
        )
        self.assertEqual(r_ana.status_code, 201, r_ana.text)
        ana = r_ana.json()

        r_gen = self.client.post(
            "/documents/generate",
            headers=resp_h,
            json={
                "docType": "CONTRACT",
                "userId": ana["id"],
                "includeAnnexes": True,
                "activitiesSummary": "Atelier de rachetomodelism spațial",
            },
        )
        self.assertEqual(r_gen.status_code, 201, r_gen.text)
        docs = r_gen.json()
        # 1 bundled multi-page PDF (Contract + Annex 1 + Annex 2) with 1 registry number
        self.assertEqual(len(docs), 1)
        contract = docs[0]
        self.assertEqual(contract["registrySequence"], 1)
        self.assertTrue(contract["registryNumber"].endswith("/001"))

        contract_pdf = self.client.get(contract["downloadUrl"], headers=resp_h).content
        contract_text = extract_pdf_text(contract_pdf)
        self.assertIn("Ana Popescu", contract_text)
        self.assertIn("2990101123457", contract_text)
        self.assertIn("FIȘA DE VOLUNTARIAT", contract_text)
        self.assertIn("FIȘA DE PROTECȚIE", contract_text)
        self.assertIn(contract["registryNumber"], contract_text)

        # Duplicate active contract is blocked (409) unless allowDuplicate=True
        self.assertEqual(
            self.client.post(
                "/documents/generate",
                headers=resp_h,
                json={"docType": "CONTRACT", "userId": ana["id"]},
            ).status_code,
            409,
        )

        # Certificate with 0 hours is blocked (400)
        self.assertEqual(
            self.client.post(
                "/documents/generate",
                headers=coord_h,
                json={"docType": "CERTIFICAT", "userId": ana["id"]},
            ).status_code,
            400,
        )

        # 2. Acceptance Test #2: Coordonator logs 10 hours; certificate shows 10 hours & contract number
        r_hrs = self.client.post(
            f"/documents/users/{ana['id']}/hours",
            headers=coord_h,
            json={
                "activityDate": "2026-12-10",
                "hours": 10,
                "activityDescription": "Mentorat educație spațială",
                "responsibilities": "Coordonare echipă",
                "competenciesAcquired": "Leadership STEM",
            },
        )
        self.assertEqual(r_hrs.status_code, 201, r_hrs.text)

        r_cert = self.client.post(
            "/documents/generate",
            headers=coord_h,
            json={"docType": "CERTIFICAT", "userId": ana["id"], "includeAnnexes": True},
        )
        self.assertEqual(r_cert.status_code, 201, r_cert.text)
        self.assertEqual(len(r_cert.json()), 1)
        self.assertEqual(r_cert.json()[0]["registrySequence"], 2)
        cert_pdf = self.client.get(r_cert.json()[0]["downloadUrl"], headers=coord_h).content
        cert_text = extract_pdf_text(cert_pdf)
        self.assertIn("10 ore", cert_text)
        self.assertIn("RAPORT DE ACTIVITATE", cert_text)
        self.assertIn(contract["registryNumber"], cert_text)

        # 3. Acceptance Test #3: 17-year-old minor blocked until parental consent
        r_blocked = self.client.post(
            "/documents/generate",
            headers=resp_h,
            json={"docType": "CONTRACT", "userId": minor17_u["id"], "includeAnnexes": False},
        )
        self.assertEqual(r_blocked.status_code, 400, r_blocked.text)

        r_consent = self.client.put(
            f"/documents/users/{minor17_u['id']}/parental-consent",
            headers=resp_h,
            json={
                "parentName": "Ion Parinte",
                "parentContact": "+40722000111",
                "consentGiven": True,
            },
        )
        self.assertEqual(r_consent.status_code, 200, r_consent.text)

        r_minor_ok = self.client.post(
            "/documents/generate",
            headers=resp_h,
            json={"docType": "CONTRACT", "userId": minor17_u["id"], "includeAnnexes": False},
        )
        self.assertEqual(r_minor_ok.status_code, 201, r_minor_ok.text)

        # 4. Acceptance Test #4: VOLUNTAR requesting another volunteer's doc gets 403
        #    and VOLUNTAR cannot self-generate official documents (403)
        self.assertEqual(
            self.client.get(contract["downloadUrl"], headers=vol_h).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/documents/generate",
                headers=vol_h,
                json={"docType": "CONTRACT", "userId": vol_u["id"]},
            ).status_code,
            403,
        )

        # 5. Contract lifecycle transition: GENERATED -> SIGNED -> ACTIVE
        r_st = self.client.patch(
            f"/documents/{contract['id']}/status",
            headers=resp_h,
            json={"status": "SIGNED"},
        )
        self.assertEqual(r_st.status_code, 200, r_st.text)
        self.assertEqual(r_st.json()["status"], "SIGNED")

        # 6. Branch-scoped RBAC: Coordonator Cluj cannot access a BUCURESTI volunteer
        r_buc = self.client.post(
            "/documents/volunteers",
            headers=resp_h,
            json={
                "full_name": "Mihai Bucuresti",
                "cnp": "1950505123458",
                "id_document_series": "B1",
                "id_document_number": "777888",
                "address": "Bd. Unirii 1, București",
                "date_of_birth": "1995-05-05",
                "branch": "BUCURESTI",
                "email": "mihai.bucuresti@example.com",
                "phone": "+40724000999",
            },
        )
        self.assertEqual(r_buc.status_code, 201, r_buc.text)
        buc_id = r_buc.json()["id"]

        self.assertEqual(
            self.client.post(
                "/documents/generate",
                headers=coord_h,
                json={"docType": "CONTRACT", "userId": buc_id, "includeAnnexes": False},
            ).status_code,
            403,
        )

        # 7. PII masking: unauthorized role sees masked CNP & address
        r_masked = self.client.get(f"/documents/volunteers/{ana['id']}", headers=part_h)
        self.assertEqual(r_masked.status_code, 200, r_masked.text)
        self.assertIn("******", r_masked.json()["cnp"])
        self.assertEqual(r_masked.json()["id_document_series"], "**")

        # 8. Admin custom PDF layout upload (v2) + FTS5 search + visual highlight
        r_up = self.client.post(
            "/documents/templates/CONTRACT/upload",
            headers=admin_h,
            files={"file": ("custom.pdf", _make_custom_pdf(), "application/pdf")},
        )
        self.assertEqual(r_up.status_code, 201, r_up.text)
        self.assertEqual(r_up.json()["version"], 2)

        r_search = self.client.get(
            "/documents/search",
            params={"q": "rachetomodelism spatial"},
            headers=coord_h,
        )
        self.assertEqual(r_search.status_code, 200, r_search.text)
        self.assertEqual(len(r_search.json()), 1)
        self.assertIn("<mark>", r_search.json()[0]["snippet"])

        # Custom uploaded PDF body text is also indexed in FTS5
        r_v2_gen = self.client.post(
            "/documents/generate",
            headers=admin_h,
            json={
                "docType": "CONTRACT",
                "userId": ana["id"],
                "includeAnnexes": False,
                "allowDuplicate": True,
            },
        )
        self.assertEqual(r_v2_gen.status_code, 201, r_v2_gen.text)
        r_custom_search = self.client.get(
            "/documents/search",
            params={"q": "CUSTOM ADMIN CONTRACT"},
            headers=admin_h,
        )
        self.assertEqual(r_custom_search.status_code, 200, r_custom_search.text)
        self.assertEqual(len(r_custom_search.json()), 1)

        r_hl = self.client.get(
            f"/documents/{contract['id']}/highlight-preview",
            params={"q": "rachetomodelism spatial"},
            headers=coord_h,
        )
        self.assertEqual(r_hl.status_code, 200, r_hl.text)
        self.assertGreaterEqual(int(r_hl.headers["X-Highlight-Count"]), 2)

        # 9. Acceptance Test #5: AuditLog contains every important action
        logs = [e["action"] for e in self.client.get("/admin/audit-logs", headers=admin_h).json()]
        for expected in (
            "volunteer.created",
            "document.generated",
            "volunteer.hours_logged",
            "volunteer.parental_consent_updated",
            "document.status_updated",
            "template.uploaded",
        ):
            self.assertIn(expected, logs)

    def test_gdpr_under_16_signup_and_onboarding_link(self) -> None:
        _, resp_h = self._login_demo("responsabil.voluntari")

        # 15-year-old signup blocked without parental consent
        dob_15 = date.today().replace(year=date.today().year - 15).isoformat()
        base_payload = {
            "full_name": "Elev Minor",
            "cnp": "5110101123459",
            "id_document_series": "CJ",
            "id_document_number": "998877",
            "address": "Str. Scolii 5, Cluj-Napoca, Cluj",
            "date_of_birth": dob_15,
            "branch": "CLUJ_NAPOCA",
            "email": "elev15@example.com",
            "phone": "+40725111222",
            "username": "elev15",
            "password": "Parola12345",
        }
        self.assertEqual(
            self.client.post("/auth/signup", json=base_payload).status_code,
            400,
        )

        # Succeeds with parental consent (GDPR art. 8)
        with_parent = {
            **base_payload,
            "parent_name": "Parinte Elev",
            "parent_contact": "+40725000000",
            "parent_consent_given": True,
        }
        self.assertEqual(
            self.client.post("/auth/signup", json=with_parent).status_code,
            201,
        )

        # Unique onboarding link works once, then rejects reuse
        r_link = self.client.post(
            "/documents/onboarding-links",
            headers=resp_h,
            json={"branch": "CLUJ_NAPOCA"},
        )
        self.assertEqual(r_link.status_code, 201, r_link.text)
        tok = r_link.json()["token"]

        onboard_payload = {
            "full_name": "Elena Link",
            "cnp": "2980202123456",
            "id_document_series": "CJ",
            "id_document_number": "554433",
            "address": "Str. Memo 3, Cluj-Napoca, Cluj",
            "date_of_birth": "1998-02-02",
            "branch": "CLUJ_NAPOCA",
            "email": "elena.link@example.com",
            "phone": "+40726333444",
        }
        self.assertEqual(
            self.client.post(f"/documents/onboarding/{tok}", json=onboard_payload).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(f"/documents/onboarding/{tok}", json=onboard_payload).status_code,
            404,
        )

    def test_coordinators_and_events(self) -> None:
        _, admin_h = self._login_demo("admin")
        _, coord_h = self._login_demo("coordonator.cluj")
        _, staff_ev_h = self._login_demo("staff.eveniment")
        part_u, part_h = self._login_demo("participant")

        # 1. Searchable paginated coordinators list (only coordinator/staff roles)
        r_coords = self.client.get(
            "/documents/coordinators",
            params={"q": "cluj", "limit": 10, "offset": 0},
            headers=admin_h,
        )
        self.assertEqual(r_coords.status_code, 200, r_coords.text)
        coord_names = [c["name"] for c in r_coords.json()]
        self.assertIn("Coordonator Cluj", coord_names)
        self.assertNotIn("Voluntar Example", coord_names)

        # 2. COORDONATOR creates event; STAFF_EVENIMENT scans QR -> +15 pts idempotently
        r_ev = self.client.post(
            "/platform/events",
            headers=coord_h,
            json={"title": "Space Meetup", "eventDate": "2026-12-15", "branch": "CLUJ_NAPOCA"},
        )
        self.assertEqual(r_ev.status_code, 201)
        qr = r_ev.json()["qrCode"]
        r_chk = self.client.post(
            "/platform/events/checkin",
            headers=staff_ev_h,
            json={"qrCode": qr, "userId": part_u["id"]},
        )
        self.assertEqual(r_chk.status_code, 200)
        self.assertTrue(r_chk.json()["pointsAwarded"])

        # 3. Total balance: 15 (event)
        bal = self.client.get("/points/me/balance", headers=part_h).json()["balance"]
        self.assertEqual(bal, 15)

        # 4. Removed endpoints return 404
        self.assertEqual(self.client.get("/platform/expenses", headers=admin_h).status_code, 404)
        self.assertEqual(self.client.get("/platform/news", headers=admin_h).status_code, 404)
        self.assertEqual(self.client.get("/platform/games/space-quiz", headers=admin_h).status_code, 404)
        self.assertEqual(self.client.get("/platform/courses", headers=admin_h).status_code, 404)


if __name__ == "__main__":
    unittest.main()
