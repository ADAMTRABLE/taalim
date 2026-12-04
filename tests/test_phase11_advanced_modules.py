"""
Phase 11 Definition of Done (roadmap): "Optional modules function
correctly and are cleanly toggle-able off for schools that don't need
them." Plus the roadmap's explicitly stated test focus: "Access-control
tests for welfare's need-to-know tier."
"""

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.documents.models import Document
from apps.inventory.models import InventoryTransaction
from apps.inventory.services import record_transaction
from apps.library.models import LibraryBook
from apps.library.services import borrow_book, return_book
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School, SchoolConfig
from apps.welfare.models import DisciplineRecord, MedicalRecord
from apps.welfare.services import create_or_update_medical_record, grant_medical_access, record_incident


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class WelfareAccessControlTestCase(TestCase):
    """The roadmap's own stated test focus for this phase."""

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
        self.head_teacher = UserAccount.objects.create_user(
            username_or_phone="head", password="x", school=self.school, role=UserAccount.Role.HEAD_TEACHER
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        from apps.academics_structure.models import Subject

        homeroom = Subject.objects.create(school=self.school, name="Homeroom")

        self.class_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_a",
            password="TeacherPass123!", role=UserAccount.Role.CLASS_TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        TeacherAssignment.objects.create(
            school=self.school, staff=self.class_teacher_staff, subject=homeroom, class_level=self.p5,
            term=self.term, is_class_teacher=True,
        )
        self.other_teacher_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="teacher_b",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-002",
            first_name="Sam", last_name="Okello",
        )
        self.nurse_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="nurse_a",
            password="NursePass123!", role=UserAccount.Role.OTHER_STAFF, staff_number="N-001",
            first_name="Ann", last_name="Nabirye",
        )

        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Discipline records
    # ------------------------------------------------------------------

    def test_school_admin_can_record_and_view_discipline_incident(self):
        record = record_incident(
            pupil=self.pupil, actor=self.admin, incident_date=datetime.date(2026, 2, 10),
            description="Late to class", action_taken="Verbal warning",
        )
        self.assertEqual(DisciplineRecord.objects.count(), 1)
        self.assertEqual(record.recorded_by, None)  # admin has no staff_profile in this fixture

    def test_current_class_teacher_can_record_and_view_discipline_incident(self):
        record = record_incident(
            pupil=self.pupil, actor=self.class_teacher_staff.user_account, incident_date=datetime.date(2026, 2, 10),
            description="Late to class",
        )
        from apps.welfare.permissions import can_view_discipline_record

        self.assertTrue(can_view_discipline_record(self.class_teacher_staff.user_account, self.pupil))

    def test_unrelated_teacher_cannot_record_discipline_incident(self):
        with self.assertRaises(PermissionDenied):
            record_incident(
                pupil=self.pupil, actor=self.other_teacher_staff.user_account, incident_date=datetime.date(2026, 2, 10),
                description="Should not be allowed",
            )

    def test_unrelated_teacher_cannot_view_discipline_record(self):
        record_incident(
            pupil=self.pupil, actor=self.admin, incident_date=datetime.date(2026, 2, 10), description="Incident",
        )
        from apps.welfare.permissions import can_view_discipline_record

        self.assertFalse(can_view_discipline_record(self.other_teacher_staff.user_account, self.pupil))

    def test_discipline_list_excludes_records_outside_class_teachers_own_class(self):
        """Need-to-know at the list level, not just the detail level."""
        other_pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )
        # Give other_teacher_staff a DIFFERENT class to be class teacher of.
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        from apps.academics_structure.models import Subject

        homeroom6 = Subject.objects.create(school=self.school, name="Homeroom P6")
        TeacherAssignment.objects.create(
            school=self.school, staff=self.other_teacher_staff, subject=homeroom6, class_level=p6,
            term=self.term, is_class_teacher=True,
        )
        record_incident(pupil=self.pupil, actor=self.admin, incident_date=datetime.date(2026, 2, 10), description="P5 incident")

        from apps.welfare.views import _visible_pupil_ids_for

        visible_to_p6_teacher = _visible_pupil_ids_for(self.other_teacher_staff.user_account)
        self.assertNotIn(self.pupil.id, visible_to_p6_teacher)

        visible_to_p5_teacher = _visible_pupil_ids_for(self.class_teacher_staff.user_account)
        self.assertIn(self.pupil.id, visible_to_p5_teacher)

    # ------------------------------------------------------------------
    # Medical records — the explicit-grant case
    # ------------------------------------------------------------------

    def test_class_teacher_can_view_medical_record_by_default(self):
        create_or_update_medical_record(pupil=self.pupil, actor=self.admin, allergies="Peanuts")
        from apps.welfare.permissions import can_view_medical_record

        self.assertTrue(can_view_medical_record(self.class_teacher_staff.user_account, self.pupil))

    def test_unrelated_staff_cannot_view_medical_record_without_explicit_grant(self):
        create_or_update_medical_record(pupil=self.pupil, actor=self.admin, allergies="Peanuts")
        from apps.welfare.permissions import can_view_medical_record

        self.assertFalse(can_view_medical_record(self.nurse_staff.user_account, self.pupil))

    def test_explicit_access_grant_allows_view_but_not_management(self):
        """Part 3: an ACL grant is view-only — it doesn't make the nurse able to EDIT the record."""
        medical_record = create_or_update_medical_record(pupil=self.pupil, actor=self.admin, allergies="Peanuts")
        grant_medical_access(medical_record=medical_record, staff=self.nurse_staff, actor=self.admin)

        from apps.welfare.permissions import can_manage_medical_record, can_view_medical_record

        self.assertTrue(can_view_medical_record(self.nurse_staff.user_account, self.pupil))
        self.assertFalse(can_manage_medical_record(self.nurse_staff.user_account, self.pupil))

    def test_unauthorized_staff_cannot_grant_medical_access(self):
        medical_record = create_or_update_medical_record(pupil=self.pupil, actor=self.admin, allergies="Peanuts")
        with self.assertRaises(PermissionDenied):
            grant_medical_access(
                medical_record=medical_record, staff=self.nurse_staff, actor=self.other_teacher_staff.user_account,
            )

    def test_head_teacher_has_default_visibility_of_every_medical_record(self):
        create_or_update_medical_record(pupil=self.pupil, actor=self.admin, allergies="Peanuts")
        from apps.welfare.permissions import can_view_medical_record

        self.assertTrue(can_view_medical_record(self.head_teacher, self.pupil))


class DocumentsTestCase(TestCase):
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
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_document_references_a_pupil_owner(self):
        doc = Document.objects.create(
            school=self.school, owner_type=Document.OwnerType.PUPIL, owner_id=self.pupil.id,
            document_type=Document.DocumentType.BIRTH_CERTIFICATE, file_url="https://storage.example.com/a.pdf",
        )
        self.assertEqual(Document.objects.filter(owner_type="pupil", owner_id=self.pupil.id).count(), 1)


class ToggleGatingTestCase(TestCase):
    """Phase 11's actual Definition of Done: optional modules cleanly toggle off."""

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

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_feature_disabled_by_default(self):
        from apps.core.permissions import RequiresFeatureEnabled

        config = SchoolConfig.objects.create(school=self.school)
        permission = RequiresFeatureEnabled("transport")

        class FakeRequest:
            user = self.admin

        self.assertFalse(permission.has_permission(FakeRequest(), None))

    def test_feature_enabled_when_explicitly_toggled_on(self):
        from apps.core.permissions import RequiresFeatureEnabled

        SchoolConfig.objects.create(school=self.school, features_enabled={"transport": True})
        permission = RequiresFeatureEnabled("transport")

        class FakeRequest:
            user = self.admin

        self.assertTrue(permission.has_permission(FakeRequest(), None))

    def test_disabling_one_feature_does_not_affect_another(self):
        from apps.core.permissions import RequiresFeatureEnabled

        SchoolConfig.objects.create(school=self.school, features_enabled={"library": True})
        self.assertTrue(RequiresFeatureEnabled("library").has_permission(type("R", (), {"user": self.admin})(), None))
        self.assertFalse(RequiresFeatureEnabled("transport").has_permission(type("R", (), {"user": self.admin})(), None))


class LibraryServiceTestCase(TestCase):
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
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, class_level=self.p5,
        )
        self.book = LibraryBook.objects.create(school=self.school, title="Things Fall Apart", total_copies=1, available_copies=1)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_borrowing_decrements_available_copies(self):
        borrow_book(book=self.book, pupil=self.pupil, borrowed_date=datetime.date(2026, 2, 1), due_date=datetime.date(2026, 2, 15), actor=self.admin)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 0)

    def test_cannot_borrow_when_no_copies_available(self):
        borrow_book(book=self.book, pupil=self.pupil, borrowed_date=datetime.date(2026, 2, 1), due_date=datetime.date(2026, 2, 15), actor=self.admin)
        pupil2 = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-002",
            first_name="Peter", last_name="Okumu", academic_year=self.year, class_level=self.p5,
        )
        with self.assertRaises(ValidationError):
            borrow_book(book=self.book, pupil=pupil2, borrowed_date=datetime.date(2026, 2, 1), due_date=datetime.date(2026, 2, 15), actor=self.admin)

    def test_returning_increments_available_copies_back(self):
        loan = borrow_book(book=self.book, pupil=self.pupil, borrowed_date=datetime.date(2026, 2, 1), due_date=datetime.date(2026, 2, 15), actor=self.admin)
        return_book(loan=loan, returned_date=datetime.date(2026, 2, 10), actor=self.admin)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)

    def test_cannot_return_already_returned_loan(self):
        loan = borrow_book(book=self.book, pupil=self.pupil, borrowed_date=datetime.date(2026, 2, 1), due_date=datetime.date(2026, 2, 15), actor=self.admin)
        return_book(loan=loan, returned_date=datetime.date(2026, 2, 10), actor=self.admin)
        with self.assertRaises(ValidationError):
            return_book(loan=loan, returned_date=datetime.date(2026, 2, 11), actor=self.admin)


class InventoryServiceTestCase(TestCase):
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
        from apps.inventory.models import InventoryItem

        self.item = InventoryItem.objects.create(school=self.school, name="Exercise Books", quantity=100, unit="units")

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_stock_in_increases_quantity(self):
        record_transaction(item=self.item, transaction_type=InventoryTransaction.TransactionType.IN, quantity=50, date=datetime.date(2026, 2, 1), actor=self.admin)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 150)

    def test_stock_out_decreases_quantity(self):
        record_transaction(item=self.item, transaction_type=InventoryTransaction.TransactionType.OUT, quantity=30, date=datetime.date(2026, 2, 1), actor=self.admin)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 70)

    def test_cannot_remove_more_than_available(self):
        with self.assertRaises(ValidationError):
            record_transaction(item=self.item, transaction_type=InventoryTransaction.TransactionType.OUT, quantity=500, date=datetime.date(2026, 2, 1), actor=self.admin)


class Phase11RLSIsolationTests(TestCase):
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

    def test_welfare_and_optional_module_records_are_isolated_per_school(self):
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
        record_incident(pupil=pupil, actor=admin, incident_date=datetime.date(2026, 2, 10), description="Incident")
        LibraryBook.objects.create(school=self.school_a, title="Book A")

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(DisciplineRecord.all_objects.all()), [])
        self.assertEqual(list(LibraryBook.all_objects.all()), [])
