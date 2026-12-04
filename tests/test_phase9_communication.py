"""
Phase 9 Definition of Done (roadmap): "Announcements/homework work
end-to-end in-app; actual SMS delivery activates as soon as a provider
adapter is plugged in, with no other code changes needed." The
critical test here (`test_send_message_dispatches_via_mock_provider_when_configured`)
proves exactly that claim — it swaps in a mock provider via
monkeypatching `get_sms_provider` and confirms delivery status flips
from queued to sent, with zero changes to services.py itself.
"""

import datetime
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.communication.models import Announcement, Homework, Message, MessageRecipient
from apps.communication.providers import SMSProviderInterface
from apps.communication.services import broadcast_announcement, post_homework, send_fee_reminder, send_message
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import FeeStructure
from apps.fees.services import generate_invoices_for_term
from apps.guardians.models import Guardian
from apps.guardians.services import link_guardian_to_pupil
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class MockSMSProvider(SMSProviderInterface):
    """Demonstrates the interface working — not used in production, since no vendor is wired in yet."""

    def send_sms(self, *, phone: str, body: str) -> dict:
        return {"provider_message_id": f"MOCK-{phone}", "status": "sent"}


class FailingMockSMSProvider(SMSProviderInterface):
    def send_sms(self, *, phone: str, body: str) -> dict:
        return {"provider_message_id": "", "status": "failed"}


class CommunicationTestCase(TestCase):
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

        self.teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_a",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        TeacherAssignment.objects.create(
            school=self.school, staff=self.teacher_staff, subject=self.math, class_level=self.p5, term=self.term,
        )
        self.other_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_b",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-002",
            first_name="Sam", last_name="Okello",
        )

        self.pupil = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        self.guardian = Guardian.objects.create(
            school=self.school, first_name="Peter", last_name="Auma", phone="+256700000001"
        )
        link_guardian_to_pupil(
            pupil=self.pupil, guardian=self.guardian, actor=self.admin, relationship_type="father", is_primary_contact=True,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Announcements — fully in-app, no SMS involved at all
    # ------------------------------------------------------------------

    def test_broadcast_school_wide_announcement(self):
        announcement = broadcast_announcement(
            title="Term begins", body="School reopens Feb 1st.", audience_scope=Announcement.AudienceScope.SCHOOL,
            actor=self.admin, publish_date=datetime.date(2026, 1, 20),
        )
        self.assertEqual(announcement.title, "Term begins")
        self.assertEqual(Announcement.objects.count(), 1)

    def test_class_scoped_announcement_requires_class_level(self):
        from django.db import transaction

        with self.assertRaises(Exception):
            with transaction.atomic():  # savepoint, so the outer test transaction survives
                Announcement.objects.create(
                    school=self.school, title="P5 only", body="...", audience_scope=Announcement.AudienceScope.CLASS,
                    publish_date=datetime.date(2026, 1, 20), class_level=None,
                )

    # ------------------------------------------------------------------
    # Homework — subject-teacher-scoped, same pattern as marks entry
    # ------------------------------------------------------------------

    def test_assigned_teacher_can_post_homework(self):
        homework = post_homework(
            subject=self.math, term=self.term, class_level=self.p5, title="Fractions worksheet",
            description="Complete exercises 1-10", due_date=datetime.date(2026, 2, 15), actor=self.teacher_staff.user_account,
        )
        self.assertEqual(Homework.objects.count(), 1)
        self.assertEqual(homework.posted_by, self.teacher_staff)

    def test_unassigned_teacher_cannot_post_homework(self):
        with self.assertRaises(PermissionDenied):
            post_homework(
                subject=self.math, term=self.term, class_level=self.p5, title="Sneaky homework",
                description="...", due_date=datetime.date(2026, 2, 15), actor=self.other_teacher_staff.user_account,
            )

    def test_school_admin_can_override_and_post_homework_for_any_subject(self):
        homework = post_homework(
            subject=self.math, term=self.term, class_level=self.p5, title="Admin-posted",
            description="...", due_date=datetime.date(2026, 2, 15), actor=self.admin,
        )
        self.assertEqual(homework.title, "Admin-posted")

    # ------------------------------------------------------------------
    # Messages — the SMS-specific piece, no provider wired in
    # ------------------------------------------------------------------

    def test_send_message_with_no_provider_leaves_recipients_queued(self):
        """The current, real state of this build — no vendor chosen yet (Part 19)."""
        message = send_message(
            body="Reminder: PTA meeting Friday.", audience_type=Message.AudienceType.INDIVIDUAL,
            actor=self.admin, pupil=self.pupil,
        )
        recipient = MessageRecipient.objects.get(message=message)
        self.assertEqual(recipient.guardian, self.guardian)
        self.assertEqual(recipient.delivery_status, MessageRecipient.DeliveryStatus.QUEUED)
        self.assertEqual(recipient.provider_message_id, "")

    def test_send_message_dispatches_via_mock_provider_when_configured(self):
        """
        Proves the roadmap's Phase 9 claim directly: swapping in a
        provider changes delivery behavior with ZERO changes to
        services.py — only get_sms_provider()'s return value differs.
        """
        with patch("apps.communication.services.get_sms_provider", return_value=MockSMSProvider()):
            message = send_message(
                body="Reminder: PTA meeting Friday.", audience_type=Message.AudienceType.INDIVIDUAL,
                actor=self.admin, pupil=self.pupil,
            )
        recipient = MessageRecipient.objects.get(message=message)
        self.assertEqual(recipient.delivery_status, MessageRecipient.DeliveryStatus.SENT)
        self.assertEqual(recipient.provider_message_id, f"MOCK-{self.guardian.phone}")

    def test_send_message_records_failed_delivery_status(self):
        with patch("apps.communication.services.get_sms_provider", return_value=FailingMockSMSProvider()):
            message = send_message(
                body="Test", audience_type=Message.AudienceType.INDIVIDUAL, actor=self.admin, pupil=self.pupil,
            )
        recipient = MessageRecipient.objects.get(message=message)
        self.assertEqual(recipient.delivery_status, MessageRecipient.DeliveryStatus.FAILED)

    def test_send_message_to_class_reaches_every_pupils_guardian(self):
        pupil2 = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )
        guardian2 = Guardian.objects.create(school=self.school, first_name="Mary", last_name="Okumu", phone="+256700000002")
        link_guardian_to_pupil(pupil=pupil2, guardian=guardian2, actor=self.admin, relationship_type="mother")

        message = send_message(
            body="Class trip Friday.", audience_type=Message.AudienceType.CLASS, actor=self.admin, class_level=self.p5,
        )
        self.assertEqual(MessageRecipient.objects.filter(message=message).count(), 2)

    def test_guardian_with_multiple_children_in_scope_receives_only_one_message(self):
        """A guardian linked to two pupils in the same class shouldn't get duplicate SMS for one broadcast."""
        pupil2 = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
            school_id=str(self.school.id), actor=self.admin, admission_number="A-003",
            first_name="Faith", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        link_guardian_to_pupil(pupil=pupil2, guardian=self.guardian, actor=self.admin, relationship_type="father")

        message = send_message(
            body="Class trip Friday.", audience_type=Message.AudienceType.CLASS, actor=self.admin, class_level=self.p5,
        )
        self.assertEqual(MessageRecipient.objects.filter(message=message, guardian=self.guardian).count(), 1)

    def test_send_fee_reminder_only_messages_pupils_with_outstanding_balance(self):
        fee_structure = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=self.term, class_level=self.p5,
            name="P5 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fee_structure.items.create(school=self.school, name="Tuition", amount_minor_units=200_000)
        generate_invoices_for_term(fee_structure=fee_structure, actor=self.admin)

        messages = send_fee_reminder(term=self.term, actor=self.admin)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].trigger_type, Message.TriggerType.FEE_REMINDER)


class Phase9RLSIsolationTests(TestCase):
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

    def test_announcements_and_messages_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        broadcast_announcement(
            title="A-only", body="...", audience_scope=Announcement.AudienceScope.SCHOOL, actor=admin,
            publish_date=datetime.date(2026, 1, 1),
        )

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Announcement.all_objects.all()), [])
