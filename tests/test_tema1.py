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

    def test_coordinators_and_all_nine_roles(self) -> None:
        _, admin_h = self._login_demo("admin")
        _, coord_h = self._login_demo("coordonator.cluj")
        _, fin_h = self._login_demo("financiar")
        _, ed_curs_h = self._login_demo("editor.curs")
        _, ed_stiri_h = self._login_demo("editor.stiri")
        _, staff_ev_h = self._login_demo("staff.eveniment")
        _, vol_h = self._login_demo("voluntar")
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

        # 2. Expenses: VOLUNTAR submits -> COORDONATOR sees masked IBAN & approves -> FINANCIAR sees full IBAN & pays
        r_exp = self.client.post(
            "/platform/expenses",
            headers=vol_h,
            json={
                "amount": 120.5,
                "description": "Materiale atelier",
                "iban": "RO49AAAA1B31007593840000",
                "branch": "CLUJ_NAPOCA",
            },
        )
        self.assertEqual(r_exp.status_code, 201, r_exp.text)
        claim_id = r_exp.json()["id"]

        coord_list = self.client.get("/platform/expenses", headers=coord_h).json()
        self.assertEqual(coord_list[0]["iban"], "RO49 **** 0000")

        self.assertEqual(
            self.client.patch(f"/platform/expenses/{claim_id}/approve", headers=coord_h).status_code,
            200,
        )

        fin_list = self.client.get("/platform/expenses", headers=fin_h).json()
        self.assertEqual(fin_list[0]["iban"], "RO49AAAA1B31007593840000")
        self.assertEqual(
            self.client.patch(f"/platform/expenses/{claim_id}/pay", headers=fin_h).status_code,
            200,
        )

        # Self-approval is blocked (403)
        r_admin_exp = self.client.post(
            "/platform/expenses",
            headers=admin_h,
            json={"amount": 50, "description": "Test self", "iban": "RO49AAAA1B31007593841111"},
        )
        self.assertEqual(
            self.client.patch(
                f"/platform/expenses/{r_admin_exp.json()['id']}/approve", headers=admin_h
            ).status_code,
            403,
        )

        # 3. EDITOR_CURS creates course & assigns role; PARTICIPANT completes idempotently (+20 pts)
        r_crs = self.client.post(
            "/platform/courses",
            headers=ed_curs_h,
            json={"title": "CubeSat 101", "description": "Intro", "branch": "CLUJ_NAPOCA"},
        )
        self.assertEqual(r_crs.status_code, 201, r_crs.text)
        crs_id = r_crs.json()["id"]
        self.assertEqual(
            self.client.post(
                f"/platform/courses/{crs_id}/roles",
                headers=ed_curs_h,
                json={"userId": part_u["id"], "courseRole": "STUDENT"},
            ).status_code,
            201,
        )
        r_done1 = self.client.post(f"/platform/courses/{crs_id}/complete", headers=part_h)
        r_done2 = self.client.post(f"/platform/courses/{crs_id}/complete", headers=part_h)
        self.assertTrue(r_done1.json()["created"])
        self.assertFalse(r_done2.json()["created"])

        # 4. EDITOR_STIRI drafts -> reviews -> publishes news
        r_news = self.client.post(
            "/platform/news",
            headers=ed_stiri_h,
            json={"title": "ROSPIN-SAT-1 Update", "body": "Lansare programată."},
        )
        self.assertEqual(r_news.status_code, 201)
        art_id = r_news.json()["id"]
        self.assertEqual(len(self.client.get("/platform/news", headers=part_h).json()), 0)
        self.client.patch(f"/platform/news/{art_id}/status", headers=ed_stiri_h, json={"status": "PUBLISHED"})
        self.assertEqual(len(self.client.get("/platform/news", headers=part_h).json()), 1)

        # 5. COORDONATOR creates event; STAFF_EVENIMENT scans QR -> +15 pts idempotently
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

        # 6. PARTICIPANT solves space quiz (+10 pts) -> total balance 20 + 15 + 10 = 45
        r_q = self.client.post(
            "/platform/games/space-quiz",
            headers=part_h,
            json={"quizId": "legea-78", "answer": "78/2014"},
        )
        self.assertEqual(r_q.status_code, 200)
        self.assertTrue(r_q.json()["correct"] and r_q.json()["pointsAwarded"])

        bal = self.client.get("/points/me/balance", headers=part_h).json()["balance"]
        self.assertEqual(bal, 45)


if __name__ == "__main__":
    unittest.main()
