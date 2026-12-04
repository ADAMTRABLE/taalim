"""Regression tests for defects found by the Phase 14 audit (each was reproduced before being fixed)."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import LoginFailure
from apps.assessments.models import Assessment, ReportCard, TermResult
from apps.assessments.services import compute_term_results_for_group, enter_scores, publish_report_cards
from apps.payments.models import Payment
from tests import test_phase8_parent_portal as P8

_login, _set_tenant = P8._login, P8._set_tenant


class AuditFixTests(TestCase):
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)
    setUp = P8.ParentPortalTests.setUp

    def staff(self): return _login(APIClient(), "kjs", "admin", "StrongPass123!")

    def assessment(self, name, typ, weight, mx=100):
        _set_tenant(str(self.school.id))
        return Assessment.objects.create(school=self.school, term=self.term, subject=self.math, stream=self.blue, name=name, assessment_type=typ, max_score=mx, weight_percent=weight)

    def compute(self):
        _set_tenant(str(self.school.id))
        return {r.pupil_id: r for r in compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), stream=self.blue)}

    # ---------- published results are history ----------
    def test_a_published_result_is_not_altered_by_a_later_weighting_change(self):
        ca, ex = self.assessment("CA", "continuous", 70), self.assessment("Exam", "exam", 30)
        enter_scores(assessment=ca, pupil=self.amina, score=Decimal(100), actor=self.admin)
        enter_scores(assessment=ex, pupil=self.amina, score=Decimal(50), actor=self.admin)
        self.compute(); publish_report_cards(term=self.term, actor=self.admin, stream=self.blue, allow_incomplete=True)
        before = TermResult.objects.get(pupil=self.amina, subject=self.math, term=self.term)
        self.assertEqual((before.final_score, before.is_locked), (Decimal("85.00"), True))
        # the school changes its weighting afterwards (now 10/90) and recalculates
        ca.weight_percent, ex.weight_percent = 10, 90; ca.save(); ex.save()
        self.compute()
        after = TermResult.objects.get(pupil=self.amina, subject=self.math, term=self.term)
        self.assertEqual((after.final_score, after.class_position), (Decimal("85.00"), before.class_position))

    # ---------- weights ----------
    def test_weights_over_100_are_refused_when_configuring(self):
        s = self.staff()
        base = {"term": str(self.term.id), "subject": str(self.math.id), "stream": str(self.blue.id), "max_score": 100}
        r1 = s.post("/api/v1/assessments/", {**base, "name": "CA", "assessment_type": "continuous", "weight_percent": 70}, format="json")
        self.assertEqual(r1.status_code, 201, r1.content)
        r2 = s.post("/api/v1/assessments/", {**base, "name": "Exam", "assessment_type": "exam", "weight_percent": 70}, format="json")
        self.assertEqual(r2.status_code, 400)
        self.assertIn("140%", str(r2.content))
        ok = s.post("/api/v1/assessments/", {**base, "name": "Exam", "assessment_type": "exam", "weight_percent": 30}, format="json")
        self.assertEqual(ok.status_code, 201)
        # raising it through an edit is refused too
        self.assertEqual(s.patch(f"/api/v1/assessments/{ok.data['id']}/", {"weight_percent": 40}, format="json").status_code, 400)

    def test_results_are_not_calculated_while_weights_do_not_add_to_100(self):
        self.assessment("CA", "continuous", 40); self.assessment("Exam", "exam", 40)
        with self.assertRaisesMessage(ValidationError, "add up to 80%"):
            self.compute()

    def test_different_schools_can_use_different_assessment_structures(self):
        # three-part (10/30/60) for one subject, two-part (40/60) for another: no code change, just configuration
        self.assessment("Beginning", "continuous", 10); self.assessment("Mid", "continuous", 30); self.assessment("End", "exam", 60)
        self.assertEqual(len(self.compute()), 2)
        english = P8.Subject.objects.create(school=self.school, name="English")
        for name, typ, w in [("Mid", "continuous", 40), ("End", "exam", 60)]:
            Assessment.objects.create(school=self.school, term=self.term, subject=english, stream=self.blue, name=name, assessment_type=typ, max_score=50, weight_percent=w)
        compute_term_results_for_group(term=self.term, subject_id=str(english.id), stream=self.blue)

    # ---------- missing marks ----------
    def test_missing_marks_are_flagged_and_publishing_needs_a_conscious_choice(self):
        ca, ex = self.assessment("CA", "continuous", 40), self.assessment("Exam", "exam", 60)
        enter_scores(assessment=ca, pupil=self.amina, score=Decimal(80), actor=self.admin)
        enter_scores(assessment=ca, pupil=self.brian, score=Decimal(70), actor=self.admin)
        enter_scores(assessment=ex, pupil=self.amina, score=Decimal(90), actor=self.admin)  # Brian has no exam mark
        r = self.compute()
        self.assertEqual((r[self.amina.id].missing_marks, r[self.brian.id].missing_marks), (0, 1))
        s = self.staff(); body = {"term": str(self.term.id), "stream": str(self.blue.id)}
        refused = s.post("/api/v1/assessments/report-cards/publish/", body, format="json")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("1 pupil have missing marks", str(refused.content).replace("pupils", "pupil"))
        self.assertIn("Ssemwogerere", str(refused.content))
        _set_tenant(str(self.school.id)); self.assertEqual(ReportCard.objects.count(), 0)
        ok = s.post("/api/v1/assessments/report-cards/publish/", {**body, "allow_incomplete": True}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)

    # ---------- sign-in lockout ----------
    def attempt(self, user, pw, school="kjs"):
        return APIClient().post("/api/v1/auth/login/", {"school": school, "username_or_phone": user, "password": pw}, format="json", HTTP_HOST="localhost")

    def test_account_locks_after_repeated_failures_then_recovers(self):
        for _ in range(5):
            self.assertEqual(self.attempt("admin", "wrong").status_code, 401)
        blocked = self.attempt("admin", "StrongPass123!")
        self.assertEqual(blocked.status_code, 429)  # even the right password waits
        self.assertIn("minute", str(blocked.content))
        self.assertEqual(self.attempt("0700111222", "x").status_code, 401)  # another account is unaffected
        LoginFailure.objects.update(failed_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.attempt("admin", "StrongPass123!").status_code, 200)
        self.assertEqual(LoginFailure.objects.filter(username="admin").count(), 0)  # a good sign-in clears the count

    def test_a_few_typos_do_not_lock_and_the_good_password_resets_the_count(self):
        for _ in range(4):
            self.attempt("admin", "oops")
        self.assertEqual(self.attempt("admin", "StrongPass123!").status_code, 200)
        for _ in range(4):
            self.attempt("admin", "oops")
        self.assertEqual(self.attempt("admin", "StrongPass123!").status_code, 200)

    def test_lockout_is_per_school(self):
        for _ in range(5):
            self.attempt("admin", "wrong")
        self.assertEqual(self.attempt("admin", "wrong", school="oth").status_code, 401)  # not 429: a different school's "admin"

    # ---------- duplicate submissions ----------
    def test_the_same_submission_is_recorded_once(self):
        s = self.staff(); body = {"pupil": str(self.amina.id), "amount_minor_units": 50000, "method": "cash", "client_reference": "form-abc-123"}
        a, b = s.post("/api/v1/payments/record/", body, format="json"), s.post("/api/v1/payments/record/", body, format="json")
        self.assertEqual((a.status_code, b.status_code), (201, 200))
        self.assertEqual(a.data["id"], b.data["id"])
        _set_tenant(str(self.school.id)); self.assertEqual(Payment.objects.filter(pupil=self.amina).count(), 1)

    def test_reusing_a_reference_for_a_different_payment_is_refused(self):
        s = self.staff(); body = {"pupil": str(self.amina.id), "amount_minor_units": 50000, "method": "cash", "client_reference": "ref-1"}
        s.post("/api/v1/payments/record/", body, format="json")
        r = s.post("/api/v1/payments/record/", {**body, "amount_minor_units": 60000}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_without_a_reference_behaviour_is_unchanged(self):
        s = self.staff(); body = {"pupil": str(self.amina.id), "amount_minor_units": 50000, "method": "cash"}
        self.assertEqual([s.post("/api/v1/payments/record/", body, format="json").status_code for _ in range(2)], [201, 201])
