"""Phase 36: the corrected exam flow: components (incl. continuous assessment), weights only in the scheme, exam events that
generate the papers, mark sheets that are submitted, closing that waits for them, and grading rules per class level."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.academics_structure.models import ClassLevel, ClassSubject, Subject
from apps.assessments import flow, schemes
from apps.assessments.models import Assessment, ExamSession, ExamSetType, TermResult
from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores
from apps.pupils.services import admit_pupil
from apps.tenancy.models import GradingScale
from tests import test_phase4_assessments_timetable as P4
from tests.test_phase8_parent_portal import _login

D = Decimal
TEACHER_PW = "TeacherPass123!"


class ExamFlowTests(P4.AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako",
                                academic_year=self.year, class_level=self.p5)
        self.english = Subject.objects.create(school=self.school, name="English")
        self.p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        for subject in (self.math, self.english):
            ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=subject, academic_year=self.year)
        # The school's components: continuous assessment plus two exam sets.
        self.ca = ExamSetType.objects.create(school=self.school, name="Continuous assessment", kind="continuous", sequence=1)
        self.mid = ExamSetType.objects.create(school=self.school, name="Midterm", sequence=2)
        self.end = ExamSetType.objects.create(school=self.school, name="End of term", sequence=3)

    def make_scheme(self, with_ca=True):
        comps = [{"set_type": str(self.mid.id), "weight_percent": 30 if with_ca else 40, "included": True},
                 {"set_type": str(self.end.id), "weight_percent": 50 if with_ca else 60, "included": True}]
        if with_ca:
            comps.insert(0, {"set_type": str(self.ca.id), "weight_percent": 20, "included": True})
        return schemes.save_scheme(actor=self.admin, scheme=None, name="Standard", class_level=None, effective_from=None, method="weighted",
                                   best_n=None, missing_rule="rescale", is_active=True, components=comps)

    def event(self, name="Midterm exam", set_type=None):
        return ExamSession.objects.create(school=self.school, term=self.term, name=name, set_type=set_type or self.mid)

    def teacher_client(self):
        return _login(APIClient(), "kjs", "teacher_a", TEACHER_PW)

    def admin_client(self):
        return _login(APIClient(), "kjs", "admin", "x")

    # ---------- exam event: papers are generated ----------

    def test_generating_papers_makes_one_per_subject_for_each_level_and_is_safe_to_repeat(self):
        session = self.event()
        out = flow.generate_papers(session=session, class_levels=[self.p5, self.p6], max_score=50, actor=self.admin)
        self.assertEqual((out["created"], out["skipped"], out["levels_without_subjects"]), (2, 0, ["P6"]))
        self.assertEqual(sorted(session.assessments.values_list("subject__name", flat=True)), ["English", "Mathematics"])
        paper = session.assessments.get(subject=self.math)
        self.assertEqual((paper.max_score, paper.assessment_type, paper.class_level_id), (50, "exam", self.p5.id))
        again = flow.generate_papers(session=session, class_levels=[self.p5], actor=self.admin)
        self.assertEqual((again["created"], again["skipped"]), (0, 2))

    def test_an_event_without_an_exam_set_cannot_generate_papers(self):
        session = ExamSession.objects.create(school=self.school, term=self.term, name="Loose")
        with self.assertRaisesMessage(ValidationError, "exam set"):
            flow.generate_papers(session=session, class_levels=[self.p5], actor=self.admin)

    def test_the_generate_endpoint_is_for_the_head_not_for_teachers(self):
        session = self.event()
        body = {"class_levels": [str(self.p5.id)]}
        self.assertEqual(self.teacher_client().post(f"/api/v1/assessments/sessions/{session.id}/generate-papers/", body, format="json").status_code, 403)
        r = self.admin_client().post(f"/api/v1/assessments/sessions/{session.id}/generate-papers/", body, format="json")
        self.assertEqual((r.status_code, r.data["created"]), (201, 2))

    # ---------- weights live in the scheme only ----------

    def test_a_teacher_adds_continuous_assessments_without_a_weight_or_session(self):
        self.make_scheme()
        r = self.teacher_client().post("/api/v1/assessments/", {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                                                                "name": "Quiz 1", "assessment_type": "continuous", "max_score": 20}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        P4._set_tenant(str(self.school.id))  # a request clears the tenant; set it again to read through the ORM
        a = Assessment.objects.get(id=r.data["id"])
        self.assertEqual(a.weight_percent, 100)  # relative inside the set; the 20% is the scheme's decision
        self.assertEqual((a.session.set_type_id, a.session.status), (self.ca.id, "marks_open"))
        # a second one lands in the same continuous assessment session
        r2 = self.teacher_client().post("/api/v1/assessments/", {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                                                                 "name": "Quiz 2", "assessment_type": "continuous", "max_score": 10}, format="json")
        P4._set_tenant(str(self.school.id))
        self.assertEqual(Assessment.objects.get(id=r2.data["id"]).session_id, a.session_id)

    def test_a_teacher_cannot_create_an_exam_paper(self):
        self.make_scheme()
        session = self.event()
        r = self.teacher_client().post("/api/v1/assessments/", {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                                                                "name": "My own paper", "assessment_type": "exam", "max_score": 100, "session": str(session.id)}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Director of Studies", str(r.data))

    def test_continuous_assessment_is_refused_when_the_scheme_does_not_count_it(self):
        self.make_scheme(with_ca=False)
        r = self.teacher_client().post("/api/v1/assessments/", {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                                                                "name": "Quiz", "assessment_type": "continuous", "max_score": 20}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("does not count continuous assessment", str(r.data))

    def test_an_exam_paper_must_belong_to_an_event_that_is_an_exam_set(self):
        self.make_scheme()
        base = {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id), "name": "Paper", "assessment_type": "exam", "max_score": 100}
        loose = ExamSession.objects.create(school=self.school, term=self.term, name="Loose")
        tied = self.event()
        c = self.admin_client()
        self.assertEqual(c.post("/api/v1/assessments/", base, format="json").status_code, 400)  # no event
        self.assertEqual(c.post("/api/v1/assessments/", {**base, "session": str(loose.id)}, format="json").status_code, 400)  # event not tied to a set
        self.assertEqual(c.post("/api/v1/assessments/", {**base, "session": str(tied.id)}, format="json").status_code, 201)

    def test_without_a_scheme_the_old_rules_still_apply(self):
        c = self.admin_client()
        body = {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id), "name": "T", "assessment_type": "continuous", "max_score": 20}
        self.assertEqual(c.post("/api/v1/assessments/", body, format="json").status_code, 400)  # a weight is still required
        self.assertEqual(c.post("/api/v1/assessments/", {**body, "weight_percent": 60}, format="json").status_code, 201)
        self.assertEqual(c.post("/api/v1/assessments/", {**body, "name": "T2", "weight_percent": 60}, format="json").status_code, 400)  # over 100%

    # ---------- the term mark is built from the scheme ----------

    def test_the_term_result_counts_continuous_assessment_and_both_exams_by_the_scheme(self):
        self.make_scheme()
        ca_session = flow.ensure_continuous_session(term=self.term, school_id=self.school.id)
        quiz = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="Quiz", assessment_type="continuous",
                                         max_score=20, weight_percent=100, session=ca_session)
        mid, end = self.event(), self.event("End exam", self.end)
        for s in (mid, end):
            flow.generate_papers(session=s, class_levels=[self.p5], actor=self.admin)
        mid_paper, end_paper = mid.assessments.get(subject=self.math), end.assessments.get(subject=self.math)
        for s in (mid, end):
            advance_session(session=s, to="marks_open", actor=self.admin)
        enter_scores(assessment=quiz, pupil=self.pupil, score=D(16), actor=self.admin)        # 80%
        enter_scores(assessment=mid_paper, pupil=self.pupil, score=D(60), actor=self.admin)
        enter_scores(assessment=end_paper, pupil=self.pupil, score=D(70), actor=self.admin)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        result = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        self.assertEqual(result.final_score, D("69.00"))   # 0.2*80 + 0.3*60 + 0.5*70
        self.assertEqual(result.set_scores, {"Continuous assessment": "80.00", "Midterm": "60.00", "End of term": "70.00"})

    # ---------- mark sheets are submitted ----------

    def paper(self):
        session = self.event()
        flow.generate_papers(session=session, class_levels=[self.p5], actor=self.admin)
        advance_session(session=session, to="marks_open", actor=self.admin)
        return session, session.assessments.get(subject=self.math)

    def test_a_sheet_needs_every_pupil_marked_absent_counts(self):
        self.make_scheme()
        _, paper = self.paper()
        enter_scores(assessment=paper, pupil=self.pupil, score=D(50), actor=self.teacher_user)
        with self.assertRaisesMessage(ValidationError, "1 pupil(s) have no mark"):
            flow.submit_sheet(assessment=paper, actor=self.teacher_user)
        enter_scores(assessment=paper, pupil=self.hana, status="absent", actor=self.teacher_user)
        paper = flow.submit_sheet(assessment=paper, actor=self.teacher_user)
        self.assertIsNotNone(paper.submitted_at)

    def test_changing_a_mark_takes_the_sheet_back(self):
        self.make_scheme()
        _, paper = self.paper()
        for p in (self.pupil, self.hana):
            enter_scores(assessment=paper, pupil=p, score=D(50), actor=self.teacher_user)
        flow.submit_sheet(assessment=paper, actor=self.teacher_user)
        enter_scores(assessment=paper, pupil=self.hana, score=D(55), actor=self.teacher_user)
        paper.refresh_from_db()
        self.assertIsNone(paper.submitted_at)

    def test_another_teacher_cannot_submit_the_sheet(self):
        self.make_scheme()
        _, paper = self.paper()
        other = self.other_teacher_staff.user_account
        with self.assertRaises(Exception):
            flow.submit_sheet(assessment=paper, actor=other)

    # ---------- closing waits for the sheets ----------

    def test_closing_is_blocked_until_the_sheets_are_in_unless_the_head_says_why(self):
        self.make_scheme()
        session, paper = self.paper()
        with self.assertRaisesMessage(ValidationError, "not submitted"):
            advance_session(session=session, to="closed", actor=self.admin)
        with self.assertRaisesMessage(ValidationError, "reason"):
            advance_session(session=session, to="closed", actor=self.admin, allow_incomplete=True)
        ready = flow.session_readiness(session)
        self.assertEqual((ready["papers"], ready["submitted"], ready["all_submitted"]), (2, 0, False))
        # hand in the maths sheet; only English is left
        for p in (self.pupil, self.hana):
            enter_scores(assessment=paper, pupil=p, score=D(50), actor=self.admin)
        flow.submit_sheet(assessment=paper, actor=self.admin)
        eng = session.assessments.get(subject=self.english)
        for p in (self.pupil, self.hana):
            enter_scores(assessment=eng, pupil=p, score=D(60), actor=self.admin)
        flow.submit_sheet(assessment=eng, actor=self.admin)
        self.assertTrue(flow.session_readiness(session)["all_submitted"])
        self.assertEqual(advance_session(session=session, to="closed", actor=self.admin).status, "closed")

    def test_closing_can_be_forced_with_a_reason(self):
        self.make_scheme()
        session, _ = self.paper()
        self.assertEqual(advance_session(session=session, to="closed", actor=self.admin, allow_incomplete=True, reason="Class on a trip").status, "closed")

    # ---------- grading rules per class level ----------

    def test_setup_status_shows_each_level_and_what_is_missing(self):
        status = flow.setup_status(school_id=self.school.id)
        self.assertTrue(status["components"]["done"])
        self.assertTrue(status["components"]["has_continuous"])
        self.assertFalse(status["scheme"]["done"])
        self.assertTrue(status["scheme"]["legacy_weights"])
        self.assertEqual({r["name"]: r["scope"] for r in status["grading"]["levels"]}, {"P5": "default", "P6": "default"})
        self.make_scheme()
        status = flow.setup_status(school_id=self.school.id)
        self.assertTrue(status["scheme"]["done"])
        self.assertFalse(status["scheme"]["legacy_weights"])
        self.assertTrue(all(r["counts_continuous"] for r in status["scheme"]["levels"]))

    def test_a_preset_gives_a_level_its_own_scale_and_keeps_existing_ones_unless_told(self):
        out = flow.apply_grading_preset(preset="ple", class_levels=[self.p6], replace=False, actor=self.admin)
        self.assertEqual(out, {"applied_to": ["P6"], "kept_existing": []})
        scale = GradingScale.objects.get(class_level=self.p6)
        self.assertEqual(scale.bands.count(), 9)
        self.assertEqual(scale.bands.get(grade_label="D1").points, 1)
        again = flow.apply_grading_preset(preset="letters", class_levels=[self.p6], replace=False, actor=self.admin)
        self.assertEqual((again["applied_to"], again["kept_existing"]), ([], ["P6"]))
        self.assertEqual(GradingScale.objects.get(class_level=self.p6).bands.count(), 9)
        flow.apply_grading_preset(preset="letters", class_levels=[self.p6], replace=True, actor=self.admin)
        self.assertEqual(GradingScale.objects.get(class_level=self.p6).bands.count(), 5)
        levels = {r["name"]: r["scope"] for r in flow.setup_status(school_id=self.school.id)["grading"]["levels"]}
        self.assertEqual(levels, {"P5": "default", "P6": "level"})

    def test_a_pupil_is_graded_by_the_scale_of_their_own_level(self):
        flow.apply_grading_preset(preset="descriptors", class_levels=[self.p5], replace=False, actor=self.admin)
        a = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="T", assessment_type="continuous",
                                      max_score=100, weight_percent=100)
        enter_scores(assessment=a, pupil=self.pupil, score=D(85), actor=self.admin)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        self.assertEqual(TermResult.objects.get(pupil=self.pupil, subject=self.math).grade_label, "Exceeding")

    def test_only_the_head_can_apply_a_preset_and_unknown_ones_are_refused(self):
        body = {"preset": "letters", "class_levels": [str(self.p6.id)]}
        self.assertEqual(self.teacher_client().post("/api/v1/assessments/grading-presets/", body, format="json").status_code, 403)
        c = self.admin_client()
        self.assertEqual(c.post("/api/v1/assessments/grading-presets/", {**body, "preset": "nope"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/assessments/grading-presets/", body, format="json").status_code, 201)
        self.assertEqual(c.get("/api/v1/assessments/setup-status/").status_code, 200)


# This class borrows the base class's set-up only; its own tests are run by their own module.
for _name in dir(P4.AssessmentAndResultsTestCase):
    if _name.startswith("test"):
        setattr(ExamFlowTests, _name, None)
