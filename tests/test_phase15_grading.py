"""Phase 15: scoped, versioned grading schemes."""
import datetime
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.assessments.models import Assessment, TermResult
from apps.assessments.services import compute_term_results_for_group, enter_scores, publish_report_cards, resolve_scale
from apps.tenancy.models import GradingBand, GradingScale
from tests import test_phase8_parent_portal as P8

_login, _set_tenant = P8._login, P8._set_tenant


class GradingSchemeTests(TestCase):
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)
    setUp = P8.ParentPortalTests.setUp

    def admin_client(self): return _login(APIClient(), "kjs", "admin", "StrongPass123!")

    def scale(self, name, bands, **kw):
        _set_tenant(str(self.school.id))
        sc = GradingScale.objects.create(school=self.school, name=name, **kw)
        for lo, hi, label in bands:
            GradingBand.objects.create(school=self.school, grading_scale=sc, min_score=lo, max_score=hi, grade_label=label)
        return sc

    def level(self):
        return self.blue.class_level

    # ---- resolution ----
    def test_the_most_specific_scale_wins(self):
        default = self.scale("Default", [(0, 100, "D")], is_default=True)
        by_class = self.scale("P-class", [(0, 100, "C")], class_level=self.level())
        by_both = self.scale("Math-class", [(0, 100, "B")], class_level=self.level(), subject=self.math)
        r = lambda **k: resolve_scale(school_id=self.school.id, **k)
        self.assertEqual(r(subject_id=self.math.id, class_level_id=self.level().id), by_both)
        self.assertEqual(r(class_level_id=self.level().id), by_class)
        self.assertEqual(r(), default)

    def test_the_latest_scale_in_force_for_the_term_date_is_used(self):
        old = self.scale("Old", [(0, 100, "O")], is_default=True, effective_from=datetime.date(2020, 1, 1))
        new = self.scale("New", [(0, 100, "N")], is_default=True, effective_from=datetime.date(2026, 6, 1))
        r = lambda d: resolve_scale(school_id=self.school.id, on_date=d)
        self.assertEqual(r(datetime.date(2026, 2, 1)), old)
        self.assertEqual(r(datetime.date(2026, 7, 1)), new)

    # ---- results record the scale and are frozen once published ----
    def test_results_record_the_scale_and_a_used_scale_is_frozen(self):
        sc = self.scale("Letters", [(0, 49, "E"), (50, 100, "A")], class_level=self.level())
        a = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, stream=self.blue, name="Exam", assessment_type="exam", max_score=100, weight_percent=100)
        enter_scores(assessment=a, pupil=self.amina, score=Decimal(80), actor=self.admin)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), stream=self.blue)
        res = TermResult.objects.get(pupil=self.amina, subject=self.math, term=self.term)
        self.assertEqual((res.grade_label, res.grading_scale_id), ("A", sc.id))
        publish_report_cards(term=self.term, actor=self.admin, stream=self.blue, allow_incomplete=True)
        c = self.admin_client()
        _set_tenant(str(self.school.id))
        band = sc.bands.first()
        self.assertEqual(c.patch(f"/api/v1/schools/grading-bands/{band.id}/", {"grade_label": "Z"}, format="json").status_code, 400)
        self.assertEqual(c.delete(f"/api/v1/schools/grading-scales/{sc.id}/").status_code, 400)
        # a new version is allowed and editable
        v = c.post(f"/api/v1/schools/grading-scales/{sc.id}/new-version/")
        self.assertEqual(v.status_code, 201)
        self.assertEqual(len(v.data["bands"]), 2)
        _set_tenant(str(self.school.id))
        nb = GradingBand.objects.get(grading_scale_id=v.data["id"], grade_label="A")
        self.assertEqual(c.patch(f"/api/v1/schools/grading-bands/{nb.id}/", {"grade_label": "A+"}, format="json").status_code, 200)

    # ---- validation and permissions ----
    def test_bands_cannot_overlap_or_exceed_100(self):
        sc = self.scale("S", [(0, 49, "E")])
        c = self.admin_client()
        post = lambda lo, hi, l: c.post("/api/v1/schools/grading-bands/", {"grading_scale": str(sc.id), "min_score": lo, "max_score": hi, "grade_label": l}, format="json")
        self.assertEqual(post(40, 60, "X").status_code, 400)
        self.assertEqual(post(50, 101, "X").status_code, 400)
        self.assertEqual(post(60, 50, "X").status_code, 400)
        self.assertEqual(post(50, 100, "A").status_code, 201)

    def test_gaps_are_reported(self):
        sc = self.scale("S", [(0, 39, "E"), (60, 100, "A")])
        r = self.admin_client().get(f"/api/v1/schools/grading-scales/{sc.id}/")
        self.assertEqual(r.data["gaps"], ["40-59"])

    def test_only_the_school_admin_can_change_grading(self):
        sc = self.scale("S", [(0, 100, "A")], is_default=True)
        parent = APIClient()
        self.assertIn(parent.post("/api/v1/schools/grading-scales/", {"name": "x"}, format="json").status_code, (401, 403))
