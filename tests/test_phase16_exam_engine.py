"""Phase 16: exam sessions, absent/excused, mark history, bulk upload and moderation."""
import io
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from apps.assessments import marks_import, moderation
from apps.assessments.models import Assessment, AssessmentScore, AssessmentType, ExamSession, ScoreHistory, TermResult
from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores, publish_report_cards
from apps.pupils.services import admit_pupil
from tests import test_phase8_parent_portal as P8
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase, _set_tenant as _tenant


def xlsx(rows):
    wb = Workbook(); ws = wb.active
    for r in rows: ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


class ExamEngineTests(AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.ptype = AssessmentType.objects.create(school=self.school, name="Test", category="continuous")
        self.session = ExamSession.objects.create(school=self.school, term=self.term, name="Mid term")
        self.test = self.mk("Test 1", "continuous", 40)
        self.exam = self.mk("End exam", "exam", 60)
        self.hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako", academic_year=self.year, class_level=self.p5)

    def mk(self, name, typ, w, mx=100):
        return Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name=name, assessment_type=typ, max_score=mx, weight_percent=w, session=self.session)

    def open(self):
        advance_session(session=self.session, to="marks_open", actor=self.admin)

    # ---------- sessions ----------
    def test_marks_cannot_be_entered_until_the_session_is_open(self):
        with self.assertRaisesMessage(ValidationError, "not open yet"):
            enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(50), actor=self.teacher_user)
        self.open()
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(50), actor=self.teacher_user)

    def test_after_closing_only_the_head_or_admin_can_change_a_mark_and_must_give_a_reason(self):
        self.open()
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(50), actor=self.teacher_user)
        advance_session(session=self.session, to="closed", actor=self.admin)
        with self.assertRaises(PermissionDenied):
            enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(60), actor=self.teacher_user)
        with self.assertRaisesMessage(ValidationError, "reason"):
            enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(60), actor=self.admin)
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(60), actor=self.admin, reason="Marking slip found")
        h = ScoreHistory.objects.filter(assessment=self.test, pupil=self.pupil).order_by("changed_at")
        self.assertEqual([(x.old_score, x.new_score, x.reason) for x in h], [(None, Decimal(50), ""), (Decimal(50), Decimal(60), "Marking slip found")])

    def test_session_transitions_are_enforced(self):
        with self.assertRaises(ValidationError): advance_session(session=self.session, to="closed", actor=self.admin)
        self.open()
        advance_session(session=self.session, to="closed", actor=self.admin)
        with self.assertRaisesMessage(ValidationError, "reason"): advance_session(session=self.session, to="marks_open", actor=self.admin)
        advance_session(session=self.session, to="marks_open", actor=self.admin, reason="One class missed")

    def test_empty_session_cannot_open(self):
        empty = ExamSession.objects.create(school=self.school, term=self.term, name="Empty")
        with self.assertRaisesMessage(ValidationError, "at least one assessment"):
            advance_session(session=empty, to="marks_open", actor=self.admin)

    def test_report_cards_wait_for_moderation(self):
        self.open()
        for p in (self.pupil, self.hana):
            enter_scores(assessment=self.test, pupil=p, score=Decimal(70), actor=self.admin)
            enter_scores(assessment=self.exam, pupil=p, score=Decimal(70), actor=self.admin)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        with self.assertRaisesMessage(ValidationError, "not moderated yet"):
            publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)
        advance_session(session=self.session, to="closed", actor=self.admin)
        advance_session(session=self.session, to="moderated", actor=self.admin)
        cards = publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)
        self.assertEqual(len(cards), 2)

    # ---------- absent / excused ----------
    def test_absent_counts_as_zero_and_excused_is_left_out(self):
        self.open()
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(100), actor=self.admin)
        enter_scores(assessment=self.exam, pupil=self.pupil, status="absent", actor=self.admin)
        enter_scores(assessment=self.test, pupil=self.hana, score=Decimal(80), actor=self.admin)
        enter_scores(assessment=self.exam, pupil=self.hana, status="excused", actor=self.admin)
        res = {r.pupil_id: r for r in compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)}
        self.assertEqual(res[self.pupil.id].final_score, Decimal("40"))   # 40 + 0 (absent)
        self.assertEqual(res[self.hana.id].final_score, Decimal("80"))    # exam left out, test scaled up to 100%
        self.assertEqual((res[self.pupil.id].missing_marks, res[self.hana.id].missing_marks), (0, 0))

    def test_absent_and_excused_need_no_score_and_a_present_mark_needs_one(self):
        self.open()
        enter_scores(assessment=self.test, pupil=self.pupil, status="absent", actor=self.admin)
        with self.assertRaises(ValidationError): enter_scores(assessment=self.test, pupil=self.hana, actor=self.admin)
        with self.assertRaises(ValidationError): enter_scores(assessment=self.test, pupil=self.hana, score=Decimal(-1), actor=self.admin)

    def test_saving_the_same_mark_again_adds_no_history(self):
        self.open()
        for _ in range(3): enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(50), actor=self.admin)
        self.assertEqual(ScoreHistory.objects.filter(assessment=self.test).count(), 1)

    # ---------- bulk upload ----------
    def test_template_lists_the_class_and_existing_marks(self):
        self.open(); enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(55), actor=self.admin)
        ws = load_workbook(io.BytesIO(marks_import.build_template(self.test))).worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        self.assertEqual(rows[0][0], "Admission number")
        self.assertEqual({r[0]: r[4] for r in rows[1:]}, {"A-001": 55, "A-002": None})
        self.assertEqual(rows[0][2:4], ["Class", "Stream"])

    def test_preview_reports_every_row_and_saves_nothing(self):
        self.open()
        f = xlsx([["Admission number", "Pupil", "Mark (out of 100)"], ["A-001", "Grace", 80], ["A-002", "Hana", "AB"], ["ZZZ", "Nobody", 50], ["A-001", "Grace", 70]])
        r = marks_import.preview(assessment=self.test, filename="m.xlsx", data=f, actor=self.admin)
        self.assertEqual(r["summary"], {"new": 2, "change": 0, "unchanged": 0, "skip": 0, "error": 2})
        self.assertIn("not in this class", [x for x in r["rows"] if x["admission_number"] == "ZZZ"][0]["error"])
        self.assertIn("twice", r["rows"][3]["error"])
        self.assertEqual(AssessmentScore.objects.count(), 0)

    def test_a_file_with_any_error_saves_nothing_and_a_clean_one_saves_all(self):
        self.open()
        bad = xlsx([["Admission number", "Mark"], ["A-001", 80], ["A-002", 150]])
        r = marks_import.apply(assessment=self.test, filename="m.xlsx", data=bad, actor=self.admin)
        self.assertFalse(r["applied"]); self.assertEqual(AssessmentScore.objects.count(), 0)
        good = xlsx([["Admission number", "Mark"], ["A-001", 80], ["A-002", "EX"]])
        r = marks_import.apply(assessment=self.test, filename="m.xlsx", data=good, actor=self.admin)
        self.assertTrue(r["applied"]); self.assertEqual(AssessmentScore.objects.count(), 2)
        again = marks_import.apply(assessment=self.test, filename="m.xlsx", data=good, actor=self.admin)
        self.assertEqual(again["summary"]["unchanged"], 2)      # re-uploading is harmless
        self.assertEqual(ScoreHistory.objects.count(), 2)

    def test_csv_with_text_marks_and_blank_rows(self):
        self.open()
        csv_data = "Admission number,Pupil,Mark\nA-001,Grace,72.5\nA-002,Hana,\n\n".encode()
        r = marks_import.apply(assessment=self.test, filename="m.csv", data=csv_data, actor=self.admin)
        self.assertEqual((r["applied"], r["summary"]["skip"], r["summary"]["new"]), (True, 1, 1))
        self.assertEqual(AssessmentScore.objects.get(pupil=self.pupil).score, Decimal("72.50"))
        bad = marks_import.preview(assessment=self.test, filename="m.csv", data=b"Admission number,Mark\nA-001,abc\n", actor=self.admin)
        self.assertIn("not a number", bad["rows"][0]["error"])

    def test_wrong_file_type_and_missing_columns_are_explained(self):
        self.open()
        with self.assertRaisesMessage(ValidationError, "Excel"): marks_import.preview(assessment=self.test, filename="m.pdf", data=b"x", actor=self.admin)
        with self.assertRaisesMessage(ValidationError, "Admission number"): marks_import.preview(assessment=self.test, filename="m.csv", data=b"a,b\n1,2\n", actor=self.admin)

    def test_a_teacher_not_assigned_cannot_upload(self):
        self.open()
        other = self.other_teacher_staff.user_account
        with self.assertRaises(PermissionDenied):
            marks_import.preview(assessment=self.test, filename="m.csv", data=b"Admission number,Mark\nA-001,5\n", actor=other)

    def test_pupils_in_another_class_are_not_accepted(self):
        self.open()
        from apps.academics_structure.models import ClassLevel
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="B-001", first_name="Joy", last_name="Eze", academic_year=self.year, class_level=p6)
        r = marks_import.preview(assessment=self.test, filename="m.csv", data=b"Admission number,Mark\nB-001,5\n", actor=self.admin)
        self.assertEqual(r["summary"]["error"], 1)

    # ---------- moderation ----------
    def test_moderation_flags_zero_marks_missing_and_outliers(self):
        self.open()
        r = moderation.assessment_report(self.test)
        self.assertIn("No marks have been entered.", r["flags"])
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(0), actor=self.admin)
        r = moderation.assessment_report(self.test)
        self.assertIn("Every mark is zero.", r["flags"]); self.assertTrue(any("no mark yet" in f for f in r["flags"]))
        # outlier needs at least 8 marks
        pupils = [self.pupil, self.hana] + [admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number=f"C-{i}", first_name="P", last_name=f"N{i}", academic_year=self.year, class_level=self.p5) for i in range(9)]
        for p in pupils: enter_scores(assessment=self.test, pupil=p, score=Decimal(50), actor=self.admin)
        enter_scores(assessment=self.test, pupil=pupils[-1], score=Decimal(100), actor=self.admin)
        r = moderation.assessment_report(self.test)
        self.assertEqual(len(r["outliers"]), 1)
        self.assertEqual(r["outliers"][0]["percent"], 100.0)
        s = moderation.session_report(self.session)
        self.assertEqual(s["flagged"], 2)  # this one and the exam with no marks


for _name in [n for n in dir(AssessmentAndResultsTestCase) if n.startswith("test_")]:
    setattr(ExamEngineTests, _name, None)  # reuse only the fixture, not the base class's own tests


class ExamEngineApiTests(P8.ParentPortalTests.__mro__[1]):  # TestCase
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)
    setUp = P8.ParentPortalTests.setUp

    def test_api_types_sessions_import_and_permissions(self):
        c = P8._login(APIClient(), "kjs", "admin", "StrongPass123!")
        t = c.post("/api/v1/assessments/types/", {"name": "Activity", "category": "continuous"}, format="json")
        self.assertEqual(t.status_code, 201, t.content)
        dup = c.post("/api/v1/assessments/types/", {"name": "Activity", "category": "exam"}, format="json")
        self.assertEqual(dup.status_code, 400)
        s = c.post("/api/v1/assessments/sessions/", {"term": str(self.term.id), "name": "Mid term"}, format="json")
        self.assertEqual(s.status_code, 201, s.content)
        a = c.post("/api/v1/assessments/", {"term": str(self.term.id), "subject": str(self.math.id), "stream": str(self.blue.id), "name": "Act 1", "type_ref": t.data["id"], "session": s.data["id"], "max_score": 20, "weight_percent": 100}, format="json")
        self.assertEqual(a.status_code, 201, a.content)
        self.assertEqual(a.data["assessment_type"], "continuous")
        aid = a.data["id"]
        # not open yet
        f = io.BytesIO(xlsx([["Admission number", "Mark"], [self.amina.admission_number, 15]])); f.name = "m.xlsx"
        r = c.post(f"/api/v1/assessments/{aid}/import-marks/", {"file": f}, format="multipart")
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(c.post(f"/api/v1/assessments/sessions/{s.data['id']}/advance/", {"to": "marks_open"}, format="json").status_code, 200)
        f = io.BytesIO(xlsx([["Admission number", "Mark"], [self.amina.admission_number, 15]])); f.name = "m.xlsx"
        r = c.post(f"/api/v1/assessments/{aid}/import-marks/", {"file": f}, format="multipart")
        self.assertEqual((r.status_code, r.data["applied"], r.data["summary"]["new"]), (200, False, 1))
        f = io.BytesIO(xlsx([["Admission number", "Mark"], [self.amina.admission_number, 15]])); f.name = "m.xlsx"
        r = c.post(f"/api/v1/assessments/{aid}/import-marks/", {"file": f, "confirm": "true"}, format="multipart")
        self.assertTrue(r.data["applied"])
        tpl = c.get(f"/api/v1/assessments/{aid}/marks-template/")
        self.assertEqual(tpl.status_code, 200)
        self.assertEqual(c.get(f"/api/v1/assessments/{aid}/moderation/").status_code, 200)
        self.assertEqual(len(c.get(f"/api/v1/assessments/{aid}/history/").data), 1)
        # changing the assessment after a mark exists in a closed session is refused
        c.post(f"/api/v1/assessments/sessions/{s.data['id']}/advance/", {"to": "closed"}, format="json")
        self.assertEqual(c.patch(f"/api/v1/assessments/{aid}/", {"weight_percent": 50}, format="json").status_code, 400)
        # a type in use cannot change category or be deleted
        self.assertEqual(c.patch(f"/api/v1/assessments/types/{t.data['id']}/", {"category": "exam"}, format="json").status_code, 400)
        self.assertEqual(c.delete(f"/api/v1/assessments/types/{t.data['id']}/").status_code, 400)
        # a parent has no access
        p = APIClient(); p.credentials(HTTP_HOST="localhost")
        self.assertIn(p.get("/api/v1/assessments/sessions/").status_code, (401, 403))
