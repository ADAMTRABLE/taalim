"""
Phase 5 Definition of Done (roadmap): "A teacher can mark attendance
online and offline with correct sync behavior." The offline sync tests
are the highest-value ones here — they prove the conflict-detection
and idempotency logic from Part 15 actually works, not just that
happy-path marking does.
"""

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.attendance.models import PupilAttendance
from apps.attendance.services import bulk_mark_class_attendance, mark_attendance, sync_offline_attendance
from apps.core.audit import AuditLog
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class AttendanceTestCase(TestCase):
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

        self.class_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_a",
            password="TeacherPass123!", role=UserAccount.Role.CLASS_TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        # Subject is required on TeacherAssignment in the schema — use
        # a real subject even though attendance itself isn't
        # subject-scoped, since is_class_teacher is what actually
        # grants attendance authority here.
        from apps.academics_structure.models import Subject

        self.homeroom_subject = Subject.objects.create(school=self.school, name="Homeroom", is_thematic_group=True)
        TeacherAssignment.objects.create(
            school=self.school, staff=self.class_teacher_staff, subject=self.homeroom_subject,
            class_level=self.p5, term=self.term, is_class_teacher=True,
        )

        self.other_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_b",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-002",
            first_name="Sam", last_name="Okello",
        )

        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        self.pupil2 = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Online marking + authorization
    # ------------------------------------------------------------------

    def test_class_teacher_can_mark_attendance(self):
        record = mark_attendance(
            pupil=self.pupil, date=datetime.date(2026, 2, 10),
            status=PupilAttendance.Status.PRESENT, actor=self.class_teacher_staff.user_account,
        )
        self.assertEqual(record.status, PupilAttendance.Status.PRESENT)
        self.assertEqual(record.marked_by, self.class_teacher_staff)

    def test_bulk_mark_requires_class_teacher_authorization(self):
        entries = [
            {"pupil": self.pupil, "status": PupilAttendance.Status.PRESENT},
            {"pupil": self.pupil2, "status": PupilAttendance.Status.ABSENT, "reason_code": "sick"},
        ]
        with self.assertRaises(PermissionDenied):
            bulk_mark_class_attendance(
                date=datetime.date(2026, 2, 10), entries=entries,
                actor=self.other_teacher_staff.user_account, term=self.term, class_level=self.p5,
            )

    def test_bulk_mark_by_authorized_class_teacher_succeeds(self):
        entries = [
            {"pupil": self.pupil, "status": PupilAttendance.Status.PRESENT},
            {"pupil": self.pupil2, "status": PupilAttendance.Status.ABSENT, "reason_code": "sick"},
        ]
        records = bulk_mark_class_attendance(
            date=datetime.date(2026, 2, 10), entries=entries,
            actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(PupilAttendance.objects.count(), 2)

    def test_school_admin_can_override_and_mark_any_class(self):
        entries = [{"pupil": self.pupil, "status": PupilAttendance.Status.PRESENT}]
        records = bulk_mark_class_attendance(
            date=datetime.date(2026, 2, 10), entries=entries,
            actor=self.admin, term=self.term, class_level=self.p5,
        )
        self.assertEqual(len(records), 1)

    def test_correcting_an_existing_mark_is_audited(self):
        mark_attendance(
            pupil=self.pupil, date=datetime.date(2026, 2, 10),
            status=PupilAttendance.Status.PRESENT, actor=self.class_teacher_staff.user_account,
        )
        record = mark_attendance(
            pupil=self.pupil, date=datetime.date(2026, 2, 10),
            status=PupilAttendance.Status.ABSENT, actor=self.class_teacher_staff.user_account, reason_code="sick",
        )
        self.assertEqual(record.status, PupilAttendance.Status.ABSENT)
        entry = AuditLog.objects.get(table_name="pupil_attendance", record_id=str(record.id))
        self.assertEqual(entry.previous_value, {"status": "present"})
        self.assertEqual(entry.new_value, {"status": "absent"})

    # ------------------------------------------------------------------
    # Offline sync — the core of Phase 5
    # ------------------------------------------------------------------

    def test_offline_sync_applies_entries_marked_offline(self):
        entries = [
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.PRESENT, "reason_code": "",
                "client_timestamp": timezone.now() - datetime.timedelta(hours=2),
                "idempotency_key": "device-abc-001",
            },
        ]
        result = sync_offline_attendance(
            entries=entries, actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )
        self.assertEqual(len(result["applied"]), 1)
        self.assertEqual(len(result["conflicts"]), 0)
        record = result["applied"][0]
        self.assertTrue(record.is_offline_captured)
        self.assertIsNotNone(record.synced_at)

    def test_offline_sync_conflict_when_server_record_changed_after_client_queued(self):
        """
        The core Part 15 scenario: a teacher marks a pupil present
        online (server-side), and only afterward does a stale offline
        queue entry (queued BEFORE that online change) try to sync.
        The offline entry must NOT clobber the newer server state.
        """
        queued_at = timezone.now() - datetime.timedelta(hours=3)

        # Server-side change happens AFTER the offline action was queued.
        mark_attendance(
            pupil=self.pupil, date=datetime.date(2026, 2, 10),
            status=PupilAttendance.Status.ABSENT, actor=self.class_teacher_staff.user_account, reason_code="sick",
        )

        entries = [
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.PRESENT, "reason_code": "",
                "client_timestamp": queued_at, "idempotency_key": "device-abc-002",
            },
        ]
        result = sync_offline_attendance(
            entries=entries, actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )

        self.assertEqual(len(result["applied"]), 0)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["reason"], "server_record_changed_after_client_queued_action")
        self.assertEqual(result["conflicts"][0]["server_status"], "absent")

        # Server state is untouched — the conflict was NOT silently applied.
        record = PupilAttendance.objects.get(pupil=self.pupil, date=datetime.date(2026, 2, 10))
        self.assertEqual(record.status, PupilAttendance.Status.ABSENT)

    def test_offline_sync_no_conflict_when_client_timestamp_is_newer(self):
        """The mirror case: the offline action was queued AFTER the last server change, so it applies cleanly."""
        mark_attendance(
            pupil=self.pupil, date=datetime.date(2026, 2, 10),
            status=PupilAttendance.Status.ABSENT, actor=self.class_teacher_staff.user_account,
        )
        queued_at = timezone.now() + datetime.timedelta(seconds=5)

        entries = [
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.PRESENT, "reason_code": "",
                "client_timestamp": queued_at, "idempotency_key": "device-abc-003",
            },
        ]
        result = sync_offline_attendance(
            entries=entries, actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )
        self.assertEqual(len(result["applied"]), 1)
        self.assertEqual(len(result["conflicts"]), 0)
        record = PupilAttendance.objects.get(pupil=self.pupil, date=datetime.date(2026, 2, 10))
        self.assertEqual(record.status, PupilAttendance.Status.PRESENT)

    def test_retried_sync_with_same_idempotency_key_is_a_safe_noop(self):
        """A flaky connection causing the same offline batch to be resubmitted must not double-process or error."""
        entries = [
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.PRESENT, "reason_code": "",
                "client_timestamp": timezone.now(), "idempotency_key": "device-abc-004",
            },
        ]
        first_result = sync_offline_attendance(
            entries=entries, actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )
        second_result = sync_offline_attendance(
            entries=entries, actor=self.class_teacher_staff.user_account, term=self.term, class_level=self.p5,
        )

        self.assertEqual(len(first_result["applied"]), 1)
        self.assertEqual(len(second_result["applied"]), 1)
        self.assertEqual(first_result["applied"][0].id, second_result["applied"][0].id)
        self.assertEqual(PupilAttendance.objects.filter(pupil=self.pupil, date=datetime.date(2026, 2, 10)).count(), 1)

    def test_offline_sync_processes_multiple_entries_in_timestamp_order(self):
        now = timezone.now()
        entries = [
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.ABSENT, "reason_code": "",
                "client_timestamp": now - datetime.timedelta(minutes=1), "idempotency_key": "k1",
            },
            {
                "pupil": self.pupil, "date": datetime.date(2026, 2, 10),
                "status": PupilAttendance.Status.PRESENT, "reason_code": "",
                "client_timestamp": now, "idempotency_key": "k2",
            },
        ]
        # Submitted out of order — service must sort by client_timestamp.
        result = sync_offline_attendance(
            entries=list(reversed(entries)), actor=self.class_teacher_staff.user_account,
            term=self.term, class_level=self.p5,
        )
        self.assertEqual(len(result["conflicts"]), 0)
        record = PupilAttendance.objects.get(pupil=self.pupil, date=datetime.date(2026, 2, 10))
        # The later (present) entry should win, since it was queued last.
        self.assertEqual(record.status, PupilAttendance.Status.PRESENT)


class Phase5RLSIsolationTests(TestCase):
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

    def test_attendance_records_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        year = AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        p5 = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        pupil = admit_pupil(
            school_id=str(self.school_a.id), actor=admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=year, class_level=p5,
        )
        mark_attendance(pupil=pupil, date=datetime.date(2026, 2, 10), status=PupilAttendance.Status.PRESENT, actor=admin)

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(PupilAttendance.all_objects.all()), [])
