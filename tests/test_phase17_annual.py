"""Phase 17: annual results, result policy and promotion decisions."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.academics_structure.models import Term
from apps.assessments import annual
from apps.assessments.models import AnnualResult, PromotionDecision, ResultPolicy, TermResult
from tests import test_phase8_parent_portal as P8
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase


class AnnualTests(AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.t2 = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-08-30")
        self.english = __import__("apps.academics_structure.models", fromlist=["Subject"]).Subject.objects.create(school=self.school, name="English")

    def tr(self, term, subject, score, pupil=None):
        TermResult.objects.create(school=self.school, pupil=pupil or self.pupil, subject=subject, term=term, final_score=Decimal(score))

    def test_average_weighted_total_and_none(self):
        self.tr(self.term, self.math, 60); self.tr(self.t2, self.math, 80)
        pol = annual.get_policy(self.school.id)
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        r = AnnualResult.objects.get(pupil=self.pupil, subject=self.math)
        self.assertEqual((r.final_score, r.grade_label), (Decimal("70.00"), "B"))
        annual.update_policy(policy=pol, actor=self.admin, data={"annual_method": "weighted", "term_weights": {"1": 25, "2": 75}})
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        self.assertEqual(AnnualResult.objects.get(pupil=self.pupil, subject=self.math).final_score, Decimal("75.00"))
        annual.update_policy(policy=pol, actor=self.admin, data={"annual_method": "total"})
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        r = AnnualResult.objects.get(pupil=self.pupil, subject=self.math)
        self.assertEqual((r.final_score, r.average_score, r.grade_label), (Decimal("140.00"), Decimal("70.00"), "B"))  # graded on the 0-100 average
        annual.update_policy(policy=pol, actor=self.admin, data={"annual_method": "none"})
        with self.assertRaisesMessage(ValidationError, "turned off"):
            annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)

    def test_weights_must_add_up_to_100(self):
        with self.assertRaisesMessage(ValidationError, "exactly 100"):
            annual.update_policy(policy=annual.get_policy(self.school.id), actor=self.admin, data={"annual_method": "weighted", "term_weights": {"1": 30, "2": 30}})

    def test_a_missing_term_uses_the_terms_that_exist_and_is_flagged(self):
        self.tr(self.term, self.math, 60)
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        o = annual.overview(academic_year=self.year, class_level=self.p5)["pupils"][0]
        self.assertEqual(o["subjects"][0]["terms"], 1)
        self.assertTrue(any("missing results" in r for r in o["reasons"]))

    def test_overview_ranks_and_suggests_promotion(self):
        from apps.pupils.services import admit_pupil
        hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako", academic_year=self.year, class_level=self.p5)
        for term in (self.term, self.t2):
            self.tr(term, self.math, 80); self.tr(term, self.english, 70)
            self.tr(term, self.math, 30, hana); self.tr(term, self.english, 40, hana)
        pol = annual.get_policy(self.school.id)
        annual.update_policy(policy=pol, actor=self.admin, data={"promotion_min_average": 50, "promotion_subject_min": 40, "promotion_required_subjects": [self.math.id]})
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        rows = {r["name"]: r for r in annual.overview(academic_year=self.year, class_level=self.p5)["pupils"]}
        self.assertEqual((rows["Grace Auma"]["position"], rows["Grace Auma"]["suggestion"]), (1, "promote"))
        self.assertEqual((rows["Hana Bako"]["position"], rows["Hana Bako"]["suggestion"]), (2, "review"))
        self.assertTrue(any("below the required 50" in x for x in rows["Hana Bako"]["reasons"]))
        self.assertTrue(any("Mathematics is 30" in x for x in rows["Hana Bako"]["reasons"]))

    def test_decision_needs_results_and_a_reason_when_not_promoting_and_freezes_the_year(self):
        with self.assertRaisesMessage(ValidationError, "Calculate"):
            annual.record_decision(pupil=self.pupil, academic_year=self.year, decision="promote", reason="", actor=self.admin)
        self.tr(self.term, self.math, 60)
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        with self.assertRaisesMessage(ValidationError, "reason"):
            annual.record_decision(pupil=self.pupil, academic_year=self.year, decision="repeat", reason="", actor=self.admin)
        annual.record_decision(pupil=self.pupil, academic_year=self.year, decision="promote", reason="", actor=self.admin)
        # a late change to the term result must not move a decided year
        TermResult.objects.filter(pupil=self.pupil).update(final_score=Decimal(10))
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        self.assertEqual(AnnualResult.objects.get(pupil=self.pupil, subject=self.math).final_score, Decimal("60.00"))
        self.assertEqual(PromotionDecision.objects.count(), 1)


for _n in [n for n in dir(AssessmentAndResultsTestCase) if n.startswith("test_")]:
    setattr(AnnualTests, _n, None)


class AnnualApiTests(P8.ParentPortalTests.__mro__[1]):
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)
    setUp = P8.ParentPortalTests.setUp

    def test_api(self):
        c = P8._login(APIClient(), "kjs", "admin", "StrongPass123!")
        self.assertEqual(c.get("/api/v1/assessments/policy/").data["annual_method"], "average")
        bad = c.patch("/api/v1/assessments/policy/", {"annual_method": "weighted", "term_weights": {"1": 50}}, format="json")
        self.assertEqual(bad.status_code, 400)
        ok = c.patch("/api/v1/assessments/policy/", {"annual_method": "average", "promotion_min_average": "55", "promotion_required_subjects": [str(self.math.id)]}, format="json")
        self.assertEqual(ok.data["promotion_required_subjects"], [self.math.id])
        self.assertEqual(ok.status_code, 200, ok.content)
        q = {"academic_year": str(self.term.academic_year_id), "class_level": str(self.blue.class_level_id)}
        r = c.post("/api/v1/assessments/annual/compute/", q, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertGreaterEqual(len(r.data["pupils"]), 1)
        self.assertEqual(c.get("/api/v1/assessments/annual/", q).status_code, 200)
        self.assertEqual(c.get("/api/v1/assessments/annual/").status_code, 400)
        self.assertIn(APIClient().get("/api/v1/assessments/policy/").status_code, (401, 403))
