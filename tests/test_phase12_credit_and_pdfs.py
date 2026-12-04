"""
Overpayment credit end-to-end through the API, plus the PDF receipts and report cards
(staff and parent). The PDFs are read back as text so we assert on what is actually printed.
"""
import io

from django.test import TestCase
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.assessments.models import ReportCard, TermResult
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.payments.models import Payment
from apps.payments.services import record_payment, reverse_payment
from apps.tenancy.models import GradingBand, GradingScale
from tests import test_phase8_parent_portal as _p8

_login, _set_tenant, ParentPortalTests = _p8._login, _p8._set_tenant, _p8.ParentPortalTests


def pdf_text(response) -> str:
    assert response["Content-Type"] == "application/pdf", response["Content-Type"]
    assert response.content.startswith(b"%PDF")
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)


class CreditAndPdfTests(TestCase):
    # reuse the parent-portal fixture (school, two families, fees of UGX 500,000 for Amina, parent login)
    setUpTestData = classmethod(ParentPortalTests.setUpTestData.__func__)
    setUp = ParentPortalTests.setUp

    def staff(self):
        return _login(APIClient(), "kjs", "admin", "StrongPass123!")

    # ---------- credit ----------
    def test_overpayment_through_the_api_is_accepted_and_kept_as_credit_then_applied(self):
        s = self.staff()
        r = s.post("/api/v1/payments/record/", {"pupil": str(self.amina.id), "amount_minor_units": 650000, "method": "cash"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["unallocated_minor_units"], 150000)
        bal = s.get(f"/api/v1/fees/invoices/balance/?pupil={self.amina.id}").data
        self.assertEqual((bal["outstanding_minor_units"], bal["credit_minor_units"]), (0, 150000))
        # a later bill appears; the credit pays it down on request
        _set_tenant(str(self.school.id))
        from apps.fees.models import FeeItem, FeeStructure
        from apps.fees.services import generate_invoices_for_term
        from apps.academics_structure.models import Term
        t2 = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-09-01")
        fs = FeeStructure.objects.create(school=self.school, academic_year=self.year, term=t2, class_level=self.p5, name="P5 T2", status="published")
        FeeItem.objects.create(school=self.school, fee_structure=fs, name="Tuition", amount_minor_units=400000)
        generate_invoices_for_term(fee_structure=fs, actor=self.admin)
        s = self.staff()
        r = s.post("/api/v1/payments/apply-credit/", {"pupil": str(self.amina.id)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["applied_minor_units"], r.data["credit_minor_units"], r.data["outstanding_minor_units"]), (150000, 0, 250000))

    def test_parent_sees_credit_on_account(self):
        _set_tenant(str(self.school.id))
        record_payment(pupil=self.amina, amount_minor_units=620000, method="cash", actor=self.admin)
        d = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data
        self.assertEqual((d["fees"]["balance"], d["fees"]["credit"]), (0, 120000))

    # ---------- receipts ----------
    def test_staff_receipt_pdf_shows_school_pupil_amount_allocation_and_credit(self):
        _set_tenant(str(self.school.id))
        pay = record_payment(pupil=self.amina, amount_minor_units=650000, method="cash", actor=self.admin)
        text = pdf_text(self.staff().get(f"/api/v1/payments/{pay.id}/receipt-pdf/"))
        for expected in ["Kampala Junior School", "OFFICIAL RECEIPT", pay.receipt.receipt_number, "Amina Namuli", "A-1", "UGX 650,000", "Tuition", "UGX 500,000", "UGX 150,000", "held as credit"]:
            self.assertIn(expected, text)
        self.assertNotIn("REVERSED", text)

    def test_reversed_receipt_is_stamped_and_pending_has_none(self):
        _set_tenant(str(self.school.id))
        pay = record_payment(pupil=self.amina, amount_minor_units=100000, method="cash", actor=self.admin)
        reverse_payment(payment=pay, actor=self.admin, reason="entered twice")
        text = pdf_text(self.staff().get(f"/api/v1/payments/{pay.id}/receipt-pdf/"))
        self.assertIn("REVERSED", text)
        self.assertIn("no longer counted", text)
        pending = self.parent.post(f"/api/v1/parent/children/{self.amina.id}/pay/", {"amount": 50000}, format="json")
        self.assertEqual(pending.status_code, 201)
        self.assertEqual(self.staff().get(f"/api/v1/payments/{pending.data['payment_id']}/receipt-pdf/").status_code, 400)

    def test_user_text_is_escaped_not_interpreted_as_markup(self):
        _set_tenant(str(self.school.id))
        self.school.name = "Kampala <b>Junior</b> & Sons"; self.school.save()
        pay = record_payment(pupil=self.amina, amount_minor_units=10000, method="cash", actor=self.admin)
        self.assertIn("Kampala <b>Junior</b> & Sons", pdf_text(self.staff().get(f"/api/v1/payments/{pay.id}/receipt-pdf/")))

    def test_parent_can_print_own_childs_receipt_only(self):
        _set_tenant(str(self.school.id))
        mine = record_payment(pupil=self.amina, amount_minor_units=100000, method="cash", actor=self.admin)
        theirs = record_payment(pupil=self.brian, amount_minor_units=100000, method="cash", actor=self.admin)
        self.assertIn("Amina Namuli", pdf_text(self.parent.get(f"/api/v1/parent/children/{self.amina.id}/receipts/{mine.id}/pdf/")))
        self.assertEqual(self.parent.get(f"/api/v1/parent/children/{self.brian.id}/receipts/{theirs.id}/pdf/").status_code, 404)
        # another family's payment id under my own child's url is also a 404, not a leak
        self.assertEqual(self.parent.get(f"/api/v1/parent/children/{self.amina.id}/receipts/{theirs.id}/pdf/").status_code, 404)

    # ---------- report cards ----------
    def _publish(self):
        _set_tenant(str(self.school.id))
        scale = GradingScale.objects.create(school=self.school, name="Default", is_default=True)
        GradingBand.objects.create(school=self.school, grading_scale=scale, min_score=80, max_score=100, grade_label="A")
        TermResult.objects.create(school=self.school, pupil=self.amina, subject=self.math, term=self.term, continuous_score=85, exam_score=90, final_score=88, grade_label="A", class_position=1)
        return ReportCard.objects.create(school=self.school, pupil=self.amina, term=self.term, attendance_percent_snapshot=92, fee_balance_snapshot=500000)

    def test_staff_report_card_pdf_has_marks_attendance_and_grading_key(self):
        card = self._publish()
        text = pdf_text(self.staff().get(f"/api/v1/assessments/report-cards/{card.id}/pdf/"))
        for expected in ["PUPIL REPORT CARD", "Amina Namuli", "P5 - Blue", "2026", "Term 1", "Mathematics", "88", "92%", "Grading key", "A: 80", "Class teacher"]:
            self.assertIn(expected, text)

    def test_parent_report_card_requires_publication_and_ownership(self):
        _set_tenant(str(self.school.id))
        url = f"/api/v1/parent/children/{self.amina.id}/report-cards/{self.term.id}/pdf/"
        self.assertEqual(self.parent.get(url).status_code, 404)  # nothing published yet
        self._publish()
        self.assertIn("Mathematics", pdf_text(self.parent.get(url)))
        self.assertEqual(self.parent.get(f"/api/v1/parent/children/{self.brian.id}/report-cards/{self.term.id}/pdf/").status_code, 404)

    def test_staff_without_assessment_access_cannot_print_report_cards(self):
        card = self._publish()
        self.assertIn(self.parent.get(f"/api/v1/assessments/report-cards/{card.id}/pdf/").status_code, (403, 404))

    # ---------- publish snapshots + class-name regression ----------
    def test_publishing_snapshots_attendance_and_fee_balance_and_the_pdf_prints_them(self):
        from apps.attendance.models import PupilAttendance
        from apps.pupils.models import Enrollment
        _set_tenant(str(self.school.id))
        enrollment = Enrollment.objects.get(pupil=self.amina)
        for day, status in [("2026-02-02", "present"), ("2026-02-03", "present"), ("2026-02-04", "late"), ("2026-02-05", "absent")]:
            PupilAttendance.objects.create(school=self.school, pupil=self.amina, date=day, status=status, enrollment=enrollment)
        r = self.staff().post("/api/v1/assessments/report-cards/publish/", {"term": str(self.term.id), "stream": str(self.blue.id)}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        card = next(c for c in r.data if str(c["pupil"]) == str(self.amina.id))
        self.assertEqual(float(card["attendance_percent_snapshot"]), 50.0)  # 2 present of 4 marked; late is not present
        self.assertEqual(card["fee_balance_snapshot"], 500000)
        text = pdf_text(self.staff().get(f"/api/v1/assessments/report-cards/{card['id']}/pdf/"))
        self.assertIn("50%", text)
        self.assertIn("UGX 500,000", text)

    def test_class_name_is_not_repeated_when_the_stream_name_already_includes_it(self):
        _set_tenant(str(self.school.id))
        self.blue.name = "P5 Blue"; self.blue.save()
        pay = record_payment(pupil=self.amina, amount_minor_units=10000, method="cash", actor=self.admin)
        text = pdf_text(self.staff().get(f"/api/v1/payments/{pay.id}/receipt-pdf/"))
        self.assertIn("P5 - Blue", text)
        self.assertNotIn("P5 P5", text)

    def test_a_failure_part_way_through_publishing_leaves_nothing_published(self):
        """Publishing must be all-or-nothing (regression: the atomic decorator had slipped onto a helper)."""
        from unittest import mock
        _set_tenant(str(self.school.id))
        TermResult.objects.create(school=self.school, pupil=self.amina, subject=self.math, term=self.term, continuous_score=80, exam_score=80, final_score=80, grade_label="A")
        calls = {"n": 0}
        real = __import__("apps.assessments.services", fromlist=["x"]).get_outstanding_balance

        def flaky(pupil):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("boom on the second pupil")
            return real(pupil)

        client = self.staff(); client.raise_request_exception = False
        with mock.patch("apps.assessments.services.get_outstanding_balance", flaky):
            r = client.post("/api/v1/assessments/report-cards/publish/", {"term": str(self.term.id), "stream": str(self.blue.id)}, format="json")
        self.assertEqual(r.status_code, 500)
        _set_tenant(str(self.school.id))
        self.assertEqual(ReportCard.objects.count(), 0)
        self.assertFalse(TermResult.objects.filter(is_locked=True).exists())
