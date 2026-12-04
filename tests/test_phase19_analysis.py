"""Phase 19: class mark sheet, subject analysis, highlights, exports and transcript."""
import io
from decimal import Decimal

from openpyxl import load_workbook
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.academics_structure.models import Subject, Term
from apps.assessments import analysis
from apps.assessments.models import TermResult
from apps.pupils.services import admit_pupil
from tests import test_phase8_parent_portal as P8
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase


class AnalysisTests(AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.eng = Subject.objects.create(school=self.school, name="English")
        self.hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako", academic_year=self.year, class_level=self.p5)
        self.prev = Term.objects.create(school=self.school, academic_year=self.year, name="Term 0", sequence=0, start_date="2025-01-01", end_date="2025-04-01")
        def tr(p, s, v, term=None, locked=False):
            TermResult.objects.create(school=self.school, pupil=p, subject=s, term=term or self.term, final_score=Decimal(v), grade_label="B", is_locked=locked)
        tr(self.pupil, self.math, 80); tr(self.pupil, self.eng, 60)
        tr(self.hana, self.math, 30); tr(self.hana, self.eng, 50)
        tr(self.pupil, self.math, 90, self.prev); tr(self.hana, self.math, 10, self.prev)

    def test_mark_sheet_averages_and_positions(self):
        sheet = analysis.class_sheet(term=self.term, class_level=self.p5)
        self.assertEqual(sheet["subjects"], ["English", "Mathematics"])
        self.assertEqual([(p["name"], p["average"], p["position"]) for p in sheet["pupils"]], [("Grace Auma", 70.0, 1), ("Hana Bako", 40.0, 2)])

    def test_subject_analysis(self):
        s = {x["subject"]: x for x in analysis.subject_analysis(term=self.term, class_level=self.p5)}
        m = s["Mathematics"]
        self.assertEqual((m["pupils"], m["mean"], m["highest"], m["lowest"]), (2, 55.0, 80.0, 30.0))
        self.assertEqual(m["pass_rate"], 50)  # default subject pass mark is 40

    def test_highlights_find_the_most_improved_against_the_previous_term(self):
        h = analysis.highlights(term=self.term, class_level=self.p5)
        self.assertEqual(h["top"][0]["name"], "Grace Auma")
        self.assertEqual(h["needs_support"][0]["name"], "Hana Bako")
        self.assertEqual(h["previous_term"], "Term 0")
        self.assertEqual(h["improved"][0]["name"], "Hana Bako")  # 10 -> 40 average... Grace went 90 -> 70, so only Hana improved
        self.assertEqual(len(h["improved"]), 1)

    def test_excel_export_has_three_sheets_with_the_numbers(self):
        wb = load_workbook(io.BytesIO(analysis.build_workbook(term=self.term, class_level=self.p5, title="P5")))
        self.assertEqual(wb.sheetnames, ["Mark sheet", "Subject analysis", "Top and improved"])
        rows = [r for r in wb["Mark sheet"].iter_rows(values_only=True)]
        self.assertEqual(rows[2][:3], ("Pos.", "Admission no.", "Pupil"))
        self.assertEqual(rows[3][2], "Grace Auma")

    def test_pdfs_contain_the_data(self):
        t = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(analysis.class_sheet_pdf(school=self.school, term=self.term, class_level=self.p5, title="P5"))).pages)
        self.assertIn("Grace Auma", t); self.assertIn("CLASS MARK SHEET", t)
        TermResult.objects.filter(pupil=self.pupil).update(is_locked=True)
        t = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(analysis.transcript_pdf(school=self.school, pupil=self.pupil))).pages)
        self.assertIn("ACADEMIC TRANSCRIPT", t); self.assertIn("Mathematics", t); self.assertIn("Term 0", t)

    def test_a_transcript_only_lists_published_results(self):
        t = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(analysis.transcript_pdf(school=self.school, pupil=self.pupil))).pages)
        self.assertIn("No published results yet", t)


for _n in [n for n in dir(AssessmentAndResultsTestCase) if n.startswith("test_")]:
    setattr(AnalysisTests, _n, None)


class AnalysisApiTests(P8.ParentPortalTests.__mro__[1]):
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)
    setUp = P8.ParentPortalTests.setUp

    def test_endpoints_and_permissions(self):
        c = P8._login(APIClient(), "kjs", "admin", "StrongPass123!")
        q = {"term": str(self.term.id), "stream": str(self.blue.id)}
        r = c.get("/api/v1/assessments/analysis/", q)
        self.assertEqual(r.status_code, 200, r.content); self.assertIn("sheet", r.data)
        self.assertEqual(c.get("/api/v1/assessments/analysis/", {"term": str(self.term.id)}).status_code, 400)
        x = c.get("/api/v1/assessments/analysis/export/", {**q, "fmt": "xlsx"}); self.assertEqual((x.status_code, x["Cache-Control"]), (200, "private, no-store"))
        p = c.get("/api/v1/assessments/analysis/export/", {**q, "fmt": "pdf"}); self.assertEqual(p["Content-Type"], "application/pdf")
        t = c.get(f"/api/v1/assessments/analysis/transcript/{self.amina.id}/"); self.assertEqual(t.status_code, 200)
        self.assertIn(APIClient().get("/api/v1/assessments/analysis/").status_code, (401, 403))
        # a parent signs in the same way but must not reach staff reports
        for url in ("/api/v1/assessments/analysis/", f"/api/v1/assessments/analysis/transcript/{self.amina.id}/", "/api/v1/assessments/policy/", "/api/v1/assessments/sessions/"):
            self.assertEqual(self.parent.get(url, q).status_code, 403, url)
