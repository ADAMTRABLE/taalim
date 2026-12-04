"""Phase 33: what promotion is decided on: the year's result, the last term, one exam set, or the best set."""
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.academics_structure.models import Term
from apps.assessments import annual
from apps.assessments.models import AnnualResult, Assessment, ExamSession, ExamSetType, SetResult, TermResult
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase

D = Decimal


class PromotionBasisTests(AssessmentAndResultsTestCase):
    """Term 1 scores 40 (sets 30 / 50), Term 2 scores 80 (sets 70 / 90): the year averages 60, the last term is 80."""

    def setUp(self):
        super().setUp()
        self.t2 = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-08-30")
        self.mid = ExamSetType.objects.create(school=self.school, name="Midterm", sequence=1)
        self.end = ExamSetType.objects.create(school=self.school, name="End of term", sequence=2)
        for term, final, (mid, end) in ((self.term, 40, (30, 50)), (self.t2, 80, (70, 90))):
            TermResult.objects.create(school=self.school, pupil=self.pupil, subject=self.math, term=term, final_score=D(final))
            for st, score in ((self.mid, mid), (self.end, end)):
                s = ExamSession.objects.create(school=self.school, term=term, name=f"{st.name} {term.name}", set_type=st)
                SetResult.objects.create(school=self.school, pupil=self.pupil, subject=self.math, session=s, term=term, score=D(score))
        self.policy = annual.get_policy(self.school.id)

    def promo(self, **data):
        annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_min_average": 0, **data})
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        return AnnualResult.objects.get(pupil=self.pupil, subject=self.math)

    def test_the_year_by_default(self):
        r = self.promo()
        self.assertEqual((r.average_score, r.promotion_score), (D("60.00"), D("60.00")))

    def test_last_term_only(self):
        r = self.promo(promotion_basis="last_term")
        self.assertEqual((r.average_score, r.promotion_score), (D("60.00"), D("80.00")))  # the year's report is unchanged

    def test_one_exam_set_in_the_last_term(self):
        self.assertEqual(self.promo(promotion_basis="last_term_set", promotion_set_type=self.end).promotion_score, D("90.00"))
        self.assertEqual(self.promo(promotion_basis="last_term_set", promotion_set_type=self.mid).promotion_score, D("70.00"))

    def test_best_exam_set_of_the_year(self):
        self.assertEqual(self.promo(promotion_basis="best_set").promotion_score, D("90.00"))

    def test_the_rules_are_judged_on_the_chosen_basis_and_the_reason_says_so(self):
        # 60 for the year passes 55; judged on Term 1's... the last term (80) also passes; set the bar at 85 to see the basis matter
        annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_min_average": 85})
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        row = annual.overview(academic_year=self.year, class_level=self.p5)["pupils"][0]
        self.assertEqual(row["suggestion"], "review")
        self.assertIn("the year's result", row["reasons"][0])
        self.promo(promotion_basis="best_set", promotion_min_average=85)
        out = annual.overview(academic_year=self.year, class_level=self.p5)
        self.assertEqual((out["pupils"][0]["suggestion"], out["pupils"][0]["overall_average"]), ("promote", 90.0))
        self.assertEqual(out["promotion_basis"], "best_set")
        self.promo(promotion_basis="last_term_set", promotion_set_type=self.end, promotion_min_average=95)
        out = annual.overview(academic_year=self.year, class_level=self.p5)
        self.assertEqual(out["pupils"][0]["suggestion"], "review")
        self.assertIn("End of term exam in the last term", out["pupils"][0]["reasons"][0])

    def test_no_marks_for_the_chosen_set_means_no_suggestion_rather_than_a_guess(self):
        SetResult.objects.filter(session__set_type=self.end).delete()
        self.promo(promotion_basis="last_term_set", promotion_set_type=self.end)
        row = annual.overview(academic_year=self.year, class_level=self.p5)["pupils"][0]
        self.assertEqual(row["suggestion"], "no_results")
        self.assertIn("no marks", row["reasons"][0])

    def test_policy_rules(self):
        with self.assertRaisesMessage(ValidationError, "which exam set"):
            annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_basis": "last_term_set"})
        with self.assertRaisesMessage(ValidationError, "Unknown promotion basis"):
            annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_basis": "vibes"})
        annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_basis": "last_term_set", "promotion_set_type": self.end})
        annual.update_policy(policy=self.policy, actor=self.admin, data={"promotion_basis": "last_term"})
        self.policy.refresh_from_db()
        self.assertIsNone(self.policy.promotion_set_type)  # a set only matters for that one basis

# This class reuses the fixture of its base but not the base's own tests.
for _name in dir(AssessmentAndResultsTestCase):
    if _name.startswith("test_") and _name not in PromotionBasisTests.__dict__:
        setattr(PromotionBasisTests, _name, None)
