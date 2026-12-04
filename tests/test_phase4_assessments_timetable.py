"""
Phase 4 Definition of Done (roadmap): "A teacher can enter marks and
see computed term results." Covers teacher-assignment-scoped score
entry, weighted term-result computation against a grading scale,
class-position ranking, and the publish-locks-results workflow.
"""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import Assessment, AssessmentScore, ReportCard, TermResult
from apps.assessments.services import (
    compute_term_results_for_group,
    enter_scores,
    publish_report_cards,
    reopen_term_result,
)
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import GradingBand, GradingScale, School
from apps.timetable.models import TimetableSlot


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class AssessmentAndResultsTestCase(TestCase):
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
        self.year = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.math = Subject.objects.create(school=self.school, name="Mathematics")

        # Default grading scale: A (80-100, 1pt), B (60-79, 2pt), C (0-59, 3pt)
        self.grading_scale = GradingScale.objects.create(school=self.school, name="Standard", is_default=True)
        GradingBand.objects.create(school=self.school, grading_scale=self.grading_scale, min_score=80, max_score=100, grade_label="A", points=1)
        GradingBand.objects.create(school=self.school, grading_scale=self.grading_scale, min_score=60, max_score=79, grade_label="B", points=2)
        GradingBand.objects.create(school=self.school, grading_scale=self.grading_scale, min_score=0, max_score=59, grade_label="C", points=3)

        self.teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_a",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        self.teacher_user = self.teacher_staff.user_account

        self.other_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_b",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-002",
            first_name="Sam", last_name="Okello",
        )

        TeacherAssignment.objects.create(
            school=self.school, staff=self.teacher_staff, subject=self.math,
            class_level=self.p5, term=self.term,
        )

        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Teacher-assignment scoping for score entry
    # ------------------------------------------------------------------

    def test_assigned_teacher_can_enter_scores(self):
        assessment = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Midterm", assessment_type=Assessment.AssessmentType.CONTINUOUS,
            max_score=100, weight_percent=30,
        )
        score = enter_scores(assessment=assessment, pupil=self.pupil, score=Decimal("75"), actor=self.teacher_user)
        self.assertEqual(score.score, Decimal("75"))
        self.assertEqual(score.entered_by, self.teacher_staff)

    def test_unassigned_teacher_cannot_enter_scores(self):
        assessment = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Midterm", assessment_type=Assessment.AssessmentType.CONTINUOUS,
            max_score=100, weight_percent=30,
        )
        with self.assertRaises(PermissionDenied):
            enter_scores(
                assessment=assessment, pupil=self.pupil, score=Decimal("75"),
                actor=self.other_teacher_staff.user_account,
            )

    def test_school_admin_can_override_and_enter_scores_for_any_subject(self):
        assessment = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Midterm", assessment_type=Assessment.AssessmentType.CONTINUOUS,
            max_score=100, weight_percent=30,
        )
        score = enter_scores(assessment=assessment, pupil=self.pupil, score=Decimal("90"), actor=self.admin)
        self.assertEqual(score.score, Decimal("90"))

    def test_score_exceeding_max_score_is_rejected(self):
        assessment = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Midterm", assessment_type=Assessment.AssessmentType.CONTINUOUS,
            max_score=100, weight_percent=30,
        )
        with self.assertRaises(ValidationError):
            enter_scores(assessment=assessment, pupil=self.pupil, score=Decimal("150"), actor=self.teacher_user)

    # ------------------------------------------------------------------
    # Term result computation
    # ------------------------------------------------------------------

    def test_term_result_computed_correctly_from_weighted_assessments(self):
        continuous = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="CA1", assessment_type=Assessment.AssessmentType.CONTINUOUS, max_score=50, weight_percent=30,
        )
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="End of Term Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=70,
        )
        # CA1: 40/50 -> 80% * 30 weight = 24
        enter_scores(assessment=continuous, pupil=self.pupil, score=Decimal("40"), actor=self.teacher_user)
        # Exam: 70/100 -> 70% * 70 weight = 49
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("70"), actor=self.teacher_user)

        results = compute_term_results_for_group(
            term=self.term, subject_id=str(self.math.id), class_level=self.p5
        )
        result = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)

        self.assertEqual(result.continuous_score, Decimal("24.00"))
        self.assertEqual(result.exam_score, Decimal("49.00"))
        self.assertEqual(result.final_score, Decimal("73.00"))
        self.assertEqual(result.grade_label, "B")  # 60-79 band
        self.assertEqual(result.points, 2)
        self.assertEqual(len(results), 1)

    def test_class_position_ranks_pupils_by_final_score_with_ties(self):
        pupil2 = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )
        pupil3 = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-003",
            first_name="Mary", last_name="Nabirye", academic_year=self.year, class_level=self.p5,
        )
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("90"), actor=self.teacher_user)  # 1st
        enter_scores(assessment=exam, pupil=pupil2, score=Decimal("70"), actor=self.teacher_user)      # tied 2nd
        enter_scores(assessment=exam, pupil=pupil3, score=Decimal("70"), actor=self.teacher_user)      # tied 2nd

        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

        r1 = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        r2 = TermResult.objects.get(pupil=pupil2, subject=self.math, term=self.term)
        r3 = TermResult.objects.get(pupil=pupil3, subject=self.math, term=self.term)

        self.assertEqual(r1.class_position, 1)
        self.assertEqual(r2.class_position, 2)
        self.assertEqual(r3.class_position, 2)  # tied with r2, dense ranking

    # ------------------------------------------------------------------
    # Report card publishing and result locking
    # ------------------------------------------------------------------

    def test_publish_report_cards_locks_term_results(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("85"), actor=self.teacher_user)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

        report_cards = publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)

        self.assertEqual(len(report_cards), 1)
        self.assertEqual(report_cards[0].version, 1)
        result = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        self.assertTrue(result.is_locked)

    def test_cannot_enter_scores_after_locking_without_reopening(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("85"), actor=self.teacher_user)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)

        with self.assertRaises(ValidationError):
            enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("90"), actor=self.teacher_user)

    def test_reopen_term_result_allows_correction(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("85"), actor=self.teacher_user)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)

        result = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        reopen_term_result(term_result=result, actor=self.admin)

        # Now entry succeeds again.
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("90"), actor=self.teacher_user)
        self.assertEqual(AssessmentScore.objects.get(assessment=exam, pupil=self.pupil).score, Decimal("90"))

    def test_republishing_creates_a_new_version_not_an_overwrite(self):
        exam = Assessment.objects.create(
            school=self.school, term=self.term, subject=self.math, class_level=self.p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("85"), actor=self.teacher_user)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)

        result = TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term)
        reopen_term_result(term_result=result, actor=self.admin)
        enter_scores(assessment=exam, pupil=self.pupil, score=Decimal("95"), actor=self.teacher_user)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)

        cards = ReportCard.objects.filter(pupil=self.pupil, term=self.term).order_by("version")
        self.assertEqual([c.version for c in cards], [1, 2])


class TimetableClashDetectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.term = Term.objects.create(
            school=self.school, academic_year=year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        from apps.academics_structure.models import Stream

        self.stream_a = Stream.objects.create(school=self.school, class_level=p5, academic_year=year, name="East")
        self.stream_b = Stream.objects.create(school=self.school, class_level=p5, academic_year=year, name="West")
        self.math = Subject.objects.create(school=self.school, name="Mathematics")
        self.english = Subject.objects.create(school=self.school, name="English")
        self.teacher = create_staff_member(
            school_id=str(self.school.id), actor=admin, username_or_phone="teacher_a",
            password="x" * 8, role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_double_booking_same_teacher_same_period_is_rejected_at_db_level(self):
        TimetableSlot.objects.create(
            school=self.school, stream=self.stream_a, subject=self.math, staff=self.teacher,
            term=self.term, day_of_week=1, period_number=1, start_time="08:00", end_time="08:40",
        )
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TimetableSlot.objects.create(
                    school=self.school, stream=self.stream_b, subject=self.english, staff=self.teacher,
                    term=self.term, day_of_week=1, period_number=1, start_time="08:00", end_time="08:40",
                )

    def test_double_booking_same_stream_same_period_is_rejected_at_db_level(self):
        TimetableSlot.objects.create(
            school=self.school, stream=self.stream_a, subject=self.math, staff=self.teacher,
            term=self.term, day_of_week=1, period_number=1, start_time="08:00", end_time="08:40",
        )
        other_teacher = create_staff_member(
            school_id=str(self.school.id),
            actor=UserAccount.objects.filter(role=UserAccount.Role.SCHOOL_ADMIN).first(),
            username_or_phone="teacher_b", password="x" * 8, role=UserAccount.Role.TEACHER,
            staff_number="T-002", first_name="Sam", last_name="Okello",
        )
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TimetableSlot.objects.create(
                    school=self.school, stream=self.stream_a, subject=self.english, staff=other_teacher,
                    term=self.term, day_of_week=1, period_number=1, start_time="08:00", end_time="08:40",
                )

    def test_different_periods_are_not_a_clash(self):
        TimetableSlot.objects.create(
            school=self.school, stream=self.stream_a, subject=self.math, staff=self.teacher,
            term=self.term, day_of_week=1, period_number=1, start_time="08:00", end_time="08:40",
        )
        # Same teacher, same stream, different period — perfectly fine.
        TimetableSlot.objects.create(
            school=self.school, stream=self.stream_a, subject=self.math, staff=self.teacher,
            term=self.term, day_of_week=1, period_number=2, start_time="08:40", end_time="09:20",
        )
        self.assertEqual(TimetableSlot.objects.count(), 2)


class Phase4RLSIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_assessments_and_results_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        year = AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        term = Term.objects.create(
            school=self.school_a, academic_year=year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        p5 = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        math = Subject.objects.create(school=self.school_a, name="Mathematics")
        Assessment.objects.create(
            school=self.school_a, term=term, subject=math, class_level=p5,
            name="Exam", assessment_type=Assessment.AssessmentType.EXAM, max_score=100, weight_percent=100,
        )

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Assessment.all_objects.all()), [])
        self.assertEqual(list(TermResult.all_objects.all()), [])
        self.assertEqual(list(ReportCard.all_objects.all()), [])
