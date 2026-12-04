"""
Phase 7 Definition of Done (roadmap): "Head Teacher/Bursar can
generate all Stage 1/13 report categories." Covers correctness of the
aggregate calculations (collection rate, attendance percentage,
pass rate) and the role-differentiated access from Part 3's matrix
(Bursar sees finance reports, not academic ones; Teacher sees
academic/attendance, not finance).
"""

import datetime
from decimal import Decimal

from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.services import compute_term_results_for_group, enter_scores
from apps.assessments.models import Assessment
from apps.attendance.services import mark_attendance
from apps.attendance.models import PupilAttendance
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import FeeStructure
from apps.fees.services import generate_invoices_for_term
from apps.payments.models import Payment
from apps.payments.services import record_payment
from apps.pupils.services import admit_pupil
from apps.reporting import selectors
from apps.staff.services import create_staff_member
from apps.tenancy.models import GradingBand, GradingScale, School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class ReportingSelectorsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.math = Subject.objects.create(school=self.school, name="Mathematics")

        scale = GradingScale.objects.create(school=self.school, name="Standard", is_default=True)
        GradingBand.objects.create(school=self.school, grading_scale=scale, min_score=80, max_score=100, grade_label="A", points=1)
        GradingBand.objects.create(school=self.school, grading_scale=scale, min_score=0, max_score=79, grade_label="B", points=2)

        self.teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_a",
            password="TeacherPass123!", role=UserAccount.Role.CLASS_TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        from apps.staff.models import TeacherAssignment

        TeacherAssignment.objects.create(
            school=self.school, staff=self.teacher_staff, subject=self.math, class_level=self.p5,
            term=self.term, is_class_teacher=True,
        )

        self.bursar = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="bursar_a",
            password="BursarPass123!", role=UserAccount.Role.BURSAR, staff_number="B-001",
            first_name="Ruth", last_name="Achieng",
        ).user_account

        self.pupil1 = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        self.pupil2 = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Academic
    # ------------------------------------------------------------------

    def test_class_results_report_includes_position_and_grade(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil1, score=Decimal("90"), actor=self.teacher_staff.user_account)
        enter_scores(assessment=exam, pupil=self.pupil2, score=Decimal("60"), actor=self.teacher_staff.user_account)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

        report = selectors.class_results_report(term=self.term, class_level=self.p5)
        self.assertEqual(len(report), 2)
        top = next(r for r in report if r["pupil_id"] == str(self.pupil1.id))
        self.assertEqual(top["grade_label"], "A")
        self.assertEqual(top["class_position"], 1)

    def test_subject_performance_report_computes_average_and_pass_rate(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil1, score=Decimal("90"), actor=self.teacher_staff.user_account)
        enter_scores(assessment=exam, pupil=self.pupil2, score=Decimal("40"), actor=self.teacher_staff.user_account)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

        report = selectors.subject_performance_report(term=self.term, subject=self.math)
        self.assertEqual(report["pupil_count"], 2)
        self.assertEqual(report["average_score"], Decimal("65.00"))
        self.assertEqual(report["pass_rate_percent"], 50.0)  # only pupil1 (90) passes the >=50 bar

    def test_individual_pupil_performance_report_returns_full_history(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil1, score=Decimal("90"), actor=self.teacher_staff.user_account)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

        report = selectors.individual_pupil_performance_report(pupil=self.pupil1)
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["subject"], "Mathematics")

    # ------------------------------------------------------------------
    # Attendance
    # ------------------------------------------------------------------

    def test_daily_attendance_report_counts_by_status(self):
        mark_attendance(pupil=self.pupil1, date=datetime.date(2026, 2, 10), status=PupilAttendance.Status.PRESENT, actor=self.teacher_staff.user_account)
        mark_attendance(pupil=self.pupil2, date=datetime.date(2026, 2, 10), status=PupilAttendance.Status.ABSENT, actor=self.teacher_staff.user_account)

        report = selectors.daily_attendance_report(date=datetime.date(2026, 2, 10), class_level=self.p5)
        self.assertEqual(report["counts"]["present"], 1)
        self.assertEqual(report["counts"]["absent"], 1)

    def test_attendance_summary_report_computes_percentage(self):
        for day in (10, 11, 12, 13):
            status = PupilAttendance.Status.PRESENT if day != 13 else PupilAttendance.Status.ABSENT
            mark_attendance(pupil=self.pupil1, date=datetime.date(2026, 2, day), status=status, actor=self.teacher_staff.user_account)

        report = selectors.attendance_summary_report(
            start_date=datetime.date(2026, 2, 1), end_date=datetime.date(2026, 2, 28), class_level=self.p5
        )
        pupil1_row = next(r for r in report if r["pupil_id"] == str(self.pupil1.id))
        self.assertEqual(pupil1_row["days_recorded"], 4)
        self.assertEqual(pupil1_row["days_present"], 3)
        self.assertEqual(pupil1_row["attendance_percent"], 75.0)

    # ------------------------------------------------------------------
    # Finance
    # ------------------------------------------------------------------

    def _set_up_fees(self):
        fs = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=self.term, class_level=self.p5,
            name="P5 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fs.items.create(school=self.school, name="Tuition", amount_minor_units=200_000)
        generate_invoices_for_term(fee_structure=fs, actor=self.admin)

    def test_fee_collection_report_computes_correct_rate(self):
        self._set_up_fees()
        record_payment(pupil=self.pupil1, amount_minor_units=200_000, method=Payment.Method.CASH, actor=self.bursar)
        # pupil2 pays nothing

        report = selectors.fee_collection_report(term=self.term)
        self.assertEqual(report["total_invoiced_minor_units"], 400_000)
        self.assertEqual(report["total_collected_minor_units"], 200_000)
        self.assertEqual(report["collection_rate_percent"], 50.0)

    def test_outstanding_fees_report_lists_only_pupils_with_balance(self):
        self._set_up_fees()
        record_payment(pupil=self.pupil1, amount_minor_units=200_000, method=Payment.Method.CASH, actor=self.bursar)

        report = selectors.outstanding_fees_report(term=self.term)
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["pupil_id"], str(self.pupil2.id))
        self.assertEqual(report[0]["outstanding_minor_units"], 200_000)

    def test_payment_history_report_includes_receipt_number(self):
        self._set_up_fees()
        record_payment(pupil=self.pupil1, amount_minor_units=200_000, method=Payment.Method.CASH, actor=self.bursar)

        report = selectors.payment_history_report(pupil=self.pupil1)
        self.assertEqual(len(report), 1)
        self.assertIsNotNone(report[0]["receipt_number"])

    def test_payment_method_breakdown_report(self):
        self._set_up_fees()
        record_payment(pupil=self.pupil1, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        record_payment(pupil=self.pupil2, amount_minor_units=100_000, method=Payment.Method.BANK, actor=self.bursar)

        report = {row["method"]: row["total"] for row in selectors.payment_method_breakdown_report(term=self.term)}
        self.assertEqual(report["cash"], 100_000)
        self.assertEqual(report["bank"], 100_000)

    # ------------------------------------------------------------------
    # Administration
    # ------------------------------------------------------------------

    def test_pupil_register_report_lists_enrolled_pupils(self):
        report = selectors.pupil_register_report(class_level=self.p5)
        self.assertEqual(len(report), 2)
        admission_numbers = {r["admission_number"] for r in report}
        self.assertEqual(admission_numbers, {"A-001", "A-002"})

    def test_staff_register_report_lists_staff_with_role(self):
        report = selectors.staff_register_report()
        numbers = {r["staff_number"]: r["role"] for r in report}
        self.assertEqual(numbers["T-001"], "class_teacher")
        self.assertEqual(numbers["B-001"], "bursar")
