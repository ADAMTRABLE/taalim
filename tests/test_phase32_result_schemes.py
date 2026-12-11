"""Phase 32: exam sets and result schemes: term result from Beginning / Midterm / End by the school's own rule."""
import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.assessments import flow, schemes
from apps.assessments.models import Assessment, ExamSession, ExamSetType, ReportCard, ResultScheme, SetResult, TermResult
from apps.assessments.pdf import report_context
from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores, publish_report_cards, refresh_pupil_result
from tests import test_phase16_exam_engine as E16
from tests.test_phase8_parent_portal import _login, _set_tenant

D = Decimal
PW = "StrongPass123!"


class ResultSchemeTests(E16.ExamEngineTests):
    def setUp(self):
        super().setUp()
        self.types = {}
        self.sessions = {}
        self.papers = {}
        # Three exam sets in the term, one paper each, marked out of 100.
        marks = {"Beginning": (60, 50), "Midterm": (70, 40), "End": (90, 80)}
        for seq, (name, (m_pupil, m_hana)) in enumerate(marks.items(), start=1):
            t = ExamSetType.objects.create(school=self.school, name=name, sequence=seq)
            s = ExamSession.objects.create(school=self.school, term=self.term, name=f"{name} exam", set_type=t)
            a = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name=f"{name} paper",
                                          assessment_type="exam", max_score=100, weight_percent=100, session=s)
            advance_session(session=s, to="marks_open", actor=self.admin)
            enter_scores(assessment=a, pupil=self.pupil, score=D(m_pupil), actor=self.admin)
            enter_scores(assessment=a, pupil=self.hana, score=D(m_hana), actor=self.admin)
            self.types[name], self.sessions[name], self.papers[name] = t, s, a

    def scheme(self, method="weighted", weights=(30, 40, 30), included=(True, True, True), best_n=None, rule="rescale", level=None, effective_from=None, name="Scheme"):
        comps = [{"set_type": str(self.types[n].id), "weight_percent": w, "included": inc} for n, w, inc in zip(self.types, weights, included)]
        return schemes.save_scheme(actor=self.admin, scheme=None, name=name, class_level=level, effective_from=effective_from, method=method,
                                   best_n=best_n, missing_rule=rule, is_active=True, components=comps)

    def result(self, pupil=None):
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        return TermResult.objects.get(pupil=pupil or self.pupil, subject=self.math, term=self.term)

    # ---------- the combinations a school might choose ----------
    def test_weighted_30_40_30(self):
        self.scheme()
        r = self.result()
        self.assertEqual(r.final_score, D("73.00"))                       # 0.3*60 + 0.4*70 + 0.3*90
        self.assertEqual(self.result(self.hana).final_score, D("55.00"))  # 0.3*50 + 0.4*40 + 0.3*80
        self.assertEqual(r.set_scores, {"Beginning": "60.00", "Midterm": "70.00", "End": "90.00"})
        self.assertEqual(r.scheme.name, "Scheme")

    def test_end_of_term_only(self):
        self.scheme(weights=(0, 0, 100), included=(False, False, True))
        self.assertEqual(self.result().final_score, D("90.00"))

    def test_average_of_all_sets(self):
        self.scheme(method="average", weights=(0, 0, 0))
        self.assertEqual(self.result().final_score, D("73.33"))

    def test_best_two_sets(self):
        self.scheme(method="best_n", best_n=2, weights=(0, 0, 0))
        self.assertEqual(self.result().final_score, D("80.00"))  # (90 + 70) / 2

    def test_combine_two_sets_and_ignore_the_other_by_percentage(self):
        self.scheme(weights=(0, 50, 50), included=(False, True, True))
        self.assertEqual(self.result().final_score, D("80.00"))
        self.assertNotIn("Beginning", self.result().set_scores)

    def test_a_set_not_held_is_rescaled_or_counted_as_zero(self):
        Assessment.objects.filter(session=self.sessions["Midterm"]).delete()
        s = self.scheme(weights=(30, 40, 30))
        self.assertEqual(self.result().final_score, D("75.00"))  # (0.3*60 + 0.3*90) / 0.6
        s.missing_rule = "zero"
        s.save()
        self.assertEqual(self.result().final_score, D("45.00"))  # (0.3*60 + 0.3*90) / 1.0

    def test_missing_mark_inside_a_set_counts_zero_and_is_flagged(self):
        extra = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="Midterm paper 2",
                                          assessment_type="exam", max_score=100, weight_percent=100, session=self.sessions["Midterm"])
        self.scheme()
        r = self.result()
        self.assertEqual(r.missing_marks, 1)  # the pupil's second midterm paper is not entered
        self.assertEqual(SetResult.objects.get(pupil=self.pupil, session=self.sessions["Midterm"]).score, D("35.00"))  # (70 + 0) / 2

    def test_absent_is_zero_and_excused_is_left_out_within_a_set(self):
        extra = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="Midterm paper 2",
                                          assessment_type="exam", max_score=100, weight_percent=100, session=self.sessions["Midterm"])
        enter_scores(assessment=extra, pupil=self.pupil, status="absent", actor=self.admin)
        enter_scores(assessment=extra, pupil=self.hana, status="excused", actor=self.admin)
        self.scheme()
        self.result()
        self.assertEqual(SetResult.objects.get(pupil=self.pupil, session=self.sessions["Midterm"]).score, D("35.00"))
        self.assertEqual(SetResult.objects.get(pupil=self.hana, session=self.sessions["Midterm"]).score, D("40.00"))

    # ---------- which scheme applies ----------
    def test_class_level_scheme_beats_default_and_dates_pick_the_one_in_force(self):
        self.scheme(name="Default")                                                                    # 30/40/30 -> 73
        self.scheme(name="P5 end only", weights=(0, 0, 100), included=(False, False, True), level=self.p5)
        self.assertEqual(self.result().scheme.name, "P5 end only")
        newer = self.scheme(name="P5 from 2099", method="average", weights=(0, 0, 0), level=self.p5, effective_from=datetime.date(2099, 1, 1))
        self.assertEqual(self.result().scheme.name, "P5 end only")  # not in force yet
        newer.effective_from = datetime.date(2000, 1, 1)
        newer.save()
        self.assertEqual(self.result().scheme.name, "P5 from 2099")  # now in force, and a dated scheme beats an undated one

    def test_without_a_scheme_the_old_per_assessment_weights_still_apply(self):
        Assessment.objects.filter(session__in=list(self.sessions.values())).delete()  # leaves the fixture's 40% test + 60% exam
        self.open()  # the fixture's own session ("Mid term") has to be open before marks go in
        enter_scores(assessment=self.test, pupil=self.pupil, score=D(50), actor=self.admin)
        enter_scores(assessment=self.exam, pupil=self.pupil, score=D(70), actor=self.admin)
        r = self.result()
        self.assertIsNone(r.scheme)
        self.assertEqual(r.final_score, D("62.00"))  # 0.4*50 + 0.6*70, as before

    # ---------- results stay current ----------
    def test_changing_a_mark_updates_the_result_without_recalculating_the_class(self):
        self.scheme()
        self.result()
        enter_scores(assessment=self.papers["End"], pupil=self.pupil, score=D(100), actor=self.admin, reason="Marking error")
        self.assertEqual(TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term).final_score, D("76.00"))

    def test_publishing_recalculates_first_so_nothing_stale_is_locked(self):
        self.scheme()
        self.result()
        TermResult.objects.filter(subject=self.math).update(final_score=D("1.00"))  # simulate stale numbers
        for name, s in self.sessions.items():
            flow.submit_sheet(assessment=self.papers[name], actor=self.admin)  # closing an event waits for its mark sheets
            advance_session(session=s, to="closed", actor=self.admin)
            advance_session(session=s, to="moderated", actor=self.admin)
        fixture = ExamSession.objects.get(id=self.session.id)
        if fixture.status != "moderated":
            if fixture.status == "draft":
                advance_session(session=fixture, to="marks_open", actor=self.admin)
            advance_session(session=fixture, to="closed", actor=self.admin)
            advance_session(session=fixture, to="moderated", actor=self.admin)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, allow_incomplete=True)
        locked = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        self.assertEqual((locked.final_score, locked.is_locked, locked.class_position), (D("73.00"), True, 1))
        card = ReportCard.objects.get(pupil=self.pupil, term=self.term)
        ctx = report_context(card)
        # the card shows the sets in the school's order, each as its weighted contribution (percentage x weight), then their total
        self.assertEqual(ctx["headers"][:5], ["Subject", "Beginning (30)", "Midterm (40)", "End (30)", "Final (100)"])
        self.assertEqual(ctx["rows"][0][:5], ["Mathematics", "18", "28", "27", "73"])      # 60% x 30, 70% x 40, 90% x 30; total 73

    # ---------- setup validation and permissions ----------
    def test_scheme_rules(self):
        bad = lambda **kw: self.assertRaises(ValidationError, lambda: self.scheme(**kw))
        bad(weights=(30, 40, 20))                                            # not 100
        bad(weights=(0, 0, 0), included=(False, False, False))               # nothing counted
        bad(method="best_n", best_n=4, weights=(0, 0, 0))                    # more than there are
        bad(method="best_n", best_n=None, weights=(0, 0, 0))
        self.scheme(level=self.p5)
        bad(level=self.p5)                                                   # a second active one for the same class from the same date

    def test_setup_api_who_may_change_it(self):
        dos = UserAccount.objects.create_user(username_or_phone="dos", password=PW, school=self.school, role="director_of_studies")
        body = {"name": "Standard", "method": "weighted",
                "components": [{"set_type": str(self.types[n].id), "weight_percent": w} for n, w in (("Beginning", 30), ("Midterm", 40), ("End", 30))]}
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="tch2", password=PW, school=self.school, role="teacher")
        _set_tenant(str(self.school.id))
        teacher = _login(APIClient(), "kjs", "tch2", PW)
        self.assertEqual(teacher.post("/api/v1/assessments/schemes/", body, format="json").status_code, 403)
        _set_tenant(str(self.school.id))
        c = _login(APIClient(), "kjs", "dos", PW)
        r = c.post("/api/v1/assessments/schemes/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        _set_tenant(str(self.school.id))
        self.assertEqual([x["name"] for x in c.get("/api/v1/assessments/schemes/").data], ["Standard"])
        _set_tenant(str(self.school.id))
        r = c.post("/api/v1/assessments/schemes/", {**body, "name": "Wrong", "components": [{"set_type": str(self.types["End"].id), "weight_percent": 50}]}, format="json")
        self.assertEqual(r.status_code, 400)
        _set_tenant(str(self.school.id))
        r = c.post("/api/v1/assessments/set-types/", {"name": "Mock", "sequence": 4}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        # a scheme that built results cannot be deleted, only switched off
        _set_tenant(str(self.school.id))
        self.result()
        _set_tenant(str(self.school.id))
        sid = c.get("/api/v1/assessments/schemes/").data[0]["id"]
        _set_tenant(str(self.school.id))
        self.assertEqual(c.delete(f"/api/v1/assessments/schemes/{sid}/").status_code, 400)


# This class reuses the fixture of its base but not the base's own tests (they run in their own module).
for _name in dir(E16.ExamEngineTests):
    if _name.startswith("test_") and _name not in ResultSchemeTests.__dict__:
        setattr(ResultSchemeTests, _name, None)
