"""
Phase 3 Definition of Done (roadmap): "A pupil can be admitted,
enrolled, and linked to guardians end-to-end." Covers the enrollment
integrity rules (Stage 1 §10 — promotion creates a new row, never
edits the old one) and the guardian same-tenant invariant.
"""

import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.guardians.models import Guardian, PupilGuardian
from apps.guardians.services import link_guardian_to_pupil
from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer
from apps.pupils.services import admit_pupil, promote_enrollment, transfer_pupil_out
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class PupilLifecycleTests(TestCase):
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
        self.year_2026 = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        self.year_2027 = AcademicYear.objects.create(
            school=self.school, name="2027", start_date="2027-01-01", end_date="2027-12-15"
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_admit_pupil_creates_pupil_and_active_enrollment_atomically(self):
        pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
        )
        self.assertEqual(Pupil.objects.count(), 1)
        enrollment = Enrollment.objects.get(pupil=pupil)
        self.assertEqual(enrollment.status, Enrollment.Status.ACTIVE)
        self.assertEqual(enrollment.class_level, self.p5)
        self.assertEqual(enrollment.enrollment_type, Enrollment.EnrollmentType.NEW)

    def test_admit_pupil_without_class_or_stream_is_rejected(self):
        with self.assertRaises(ValidationError):
            admit_pupil(
                school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
                first_name="X", last_name="Y", academic_year=self.year_2026,
            )

    def test_duplicate_admission_number_within_school_is_rejected(self):
        admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
        )
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                admit_pupil(
                    school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
                    first_name="Someone", last_name="Else", academic_year=self.year_2026, class_level=self.p5,
                )

    def test_promotion_closes_old_enrollment_and_creates_new_one(self):
        pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
        )
        old_enrollment_id = Enrollment.objects.get(pupil=pupil).id

        new_enrollment = promote_enrollment(
            pupil=pupil, actor=self.admin, academic_year=self.year_2027, class_level=self.p6,
        )

        old_enrollment = Enrollment.objects.get(id=old_enrollment_id)
        self.assertEqual(old_enrollment.status, Enrollment.Status.CLOSED)
        self.assertIsNotNone(old_enrollment.end_date)

        # History is preserved — both rows still exist and are queryable.
        self.assertEqual(Enrollment.objects.filter(pupil=pupil).count(), 2)
        self.assertEqual(new_enrollment.status, Enrollment.Status.ACTIVE)
        self.assertEqual(new_enrollment.class_level, self.p6)
        self.assertNotEqual(new_enrollment.id, old_enrollment_id)

    def test_cannot_have_two_active_enrollments_in_same_year(self):
        pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
        )
        with self.assertRaises(ValidationError):
            promote_enrollment(pupil=pupil, actor=self.admin, academic_year=self.year_2026, class_level=self.p6)

    def test_transfer_out_closes_enrollment_and_marks_pupil_transferred(self):
        pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
        )
        transfer = transfer_pupil_out(
            pupil=pupil, actor=self.admin, destination_school_name="St. Mary's Primary", reason="Relocation"
        )

        pupil.refresh_from_db()
        self.assertEqual(pupil.status, Pupil.Status.TRANSFERRED)
        self.assertEqual(Enrollment.objects.get(pupil=pupil).status, Enrollment.Status.CLOSED)
        self.assertEqual(transfer.transfer_type, Transfer.TransferType.OUT)
        self.assertEqual(transfer.destination_school_name, "St. Mary's Primary")

    def test_admission_via_application_marks_it_accepted_and_links_pupil(self):
        application = AdmissionApplication.objects.create(
            school=self.school, prospective_pupil_name="Grace Auma", desired_class_level=self.p5,
        )
        pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year_2026, class_level=self.p5,
            application=application,
        )
        application.refresh_from_db()
        self.assertEqual(application.status, AdmissionApplication.Status.ACCEPTED)
        self.assertEqual(application.resulting_pupil, pupil)


class GuardianLinkingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

    def setUp(self):
        _set_tenant(str(self.school_a.id))
        self.admin_a = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(
            school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        self.p5 = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        self.pupil = admit_pupil(
            school_id=str(self.school_a.id), actor=self.admin_a, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_link_guardian_to_pupil_same_school_succeeds(self):
        guardian = Guardian.objects.create(school=self.school_a, first_name="Peter", last_name="Auma", phone="+256700000001")
        link = link_guardian_to_pupil(
            pupil=self.pupil, guardian=guardian, actor=self.admin_a,
            relationship_type=PupilGuardian.RelationshipType.FATHER, is_primary_contact=True,
        )
        self.assertEqual(link.pupil, self.pupil)
        self.assertEqual(link.guardian, guardian)

    def test_cannot_link_guardian_from_a_different_school(self):
        """
        The confirmed decision made concrete: even if code somehow got
        hold of a cross-tenant guardian object, the service layer
        refuses to link it — defense in depth alongside RLS.
        """
        _set_tenant(str(self.school_b.id))
        guardian_b = Guardian.objects.create(school=self.school_b, first_name="Cross", last_name="Tenant", phone="+256700000002")

        _set_tenant(str(self.school_a.id))
        with self.assertRaises(ValidationError):
            link_guardian_to_pupil(
                pupil=self.pupil, guardian=guardian_b, actor=self.admin_a,
                relationship_type=PupilGuardian.RelationshipType.GUARDIAN,
            )

    def test_same_phone_number_can_exist_as_separate_guardians_in_different_schools(self):
        """Direct proof of the confirmed decision: no cross-tenant identity resolution, ever."""
        shared_phone = "+256700000099"
        _set_tenant(str(self.school_a.id))
        guardian_a = Guardian.objects.create(school=self.school_a, first_name="Same", last_name="Phone", phone=shared_phone)

        _set_tenant(str(self.school_b.id))
        guardian_b = Guardian.objects.create(school=self.school_b, first_name="Same", last_name="Phone", phone=shared_phone)

        self.assertNotEqual(guardian_a.id, guardian_b.id)
        self.assertEqual(guardian_a.phone, guardian_b.phone)


class Phase3RLSIsolationTests(TestCase):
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

    def test_pupils_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        year = AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        p5 = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        admit_pupil(
            school_id=str(self.school_a.id), actor=admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=year, class_level=p5,
        )

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Pupil.all_objects.all()), [])
        self.assertEqual(list(Enrollment.all_objects.all()), [])

    def test_guardians_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        Guardian.objects.create(school=self.school_a, first_name="Peter", last_name="Auma", phone="+256700000001")

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Guardian.all_objects.all()), [])
