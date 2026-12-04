"""
Phase 2 Definition of Done (roadmap): "School Admin can fully
configure a school's structure and add staff." Covers:
  - RLS isolation on the new tables (same adversarial pattern as Phase 1)
  - the "only one current academic year" and "no overlapping terms"
    service-layer business rules
  - staff creation as an atomic, audited, multi-model write
  - the granular permission-flag system (default role grants + custom roles)
"""

import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream, Term
from apps.academics_structure.services import (
    set_current_academic_year,
    validate_term_dates_do_not_overlap,
)
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.models import AuditLog, CustomRole, PermissionFlag
from apps.core.permissions import role_has_permission
from apps.core.tenant_context import clear_tenant_context
from apps.staff.models import Staff
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


def _set_tenant(school_id):
    from apps.core.tenant_context import set_current_school_id

    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class AcademicStructureBusinessRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_only_one_current_academic_year_per_school(self):
        y1 = AcademicYear.objects.create(
            school=self.school, name="2025", start_date="2025-01-01", end_date="2025-12-15", is_current=True
        )
        y2 = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )

        set_current_academic_year(y2)

        y1.refresh_from_db()
        y2.refresh_from_db()
        self.assertFalse(y1.is_current)
        self.assertTrue(y2.is_current)

    def test_term_overlap_within_same_year_is_rejected(self):
        year = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        Term.objects.create(
            school=self.school, academic_year=year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        overlapping_term = Term(
            school=self.school, academic_year=year, name="Term 2", sequence=2,
            start_date="2026-04-15", end_date="2026-08-01",
        )
        with self.assertRaises(ValidationError):
            validate_term_dates_do_not_overlap(overlapping_term)

    def test_non_overlapping_terms_are_accepted(self):
        year = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        Term.objects.create(
            school=self.school, academic_year=year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        clean_term = Term(
            school=self.school, academic_year=year, name="Term 2", sequence=2,
            start_date="2026-05-15", end_date="2026-08-01",
        )
        validate_term_dates_do_not_overlap(clean_term)  # should not raise

    def test_stream_is_optional_and_scoped_to_class_and_year(self):
        year = AcademicYear.objects.create(
            school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        # No stream row at all is valid (Stage 1, Assumption 3) — just
        # confirming creating one works and is properly scoped.
        stream = Stream.objects.create(school=self.school, class_level=p5, academic_year=year, name="East")
        self.assertEqual(Stream.objects.count(), 1)
        self.assertEqual(stream.class_level, p5)


class StaffCreationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin_a",
            password="StrongPass123!",
            school=self.school,
            role=UserAccount.Role.SCHOOL_ADMIN,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_create_staff_member_creates_account_and_staff_row_atomically(self):
        staff = create_staff_member(
            school_id=str(self.school.id),
            actor=self.admin,
            username_or_phone="jnakato",
            password="TeacherPass123!",
            role=UserAccount.Role.TEACHER,
            staff_number="T-001",
            first_name="Joyce",
            last_name="Nakato",
        )
        self.assertEqual(Staff.objects.count(), 1)
        self.assertEqual(staff.user_account.role, UserAccount.Role.TEACHER)
        self.assertEqual(str(staff.user_account.school_id), str(self.school.id))

    def test_create_staff_member_writes_audit_log_entry(self):
        staff = create_staff_member(
            school_id=str(self.school.id),
            actor=self.admin,
            username_or_phone="jnakato",
            password="TeacherPass123!",
            role=UserAccount.Role.TEACHER,
            staff_number="T-001",
            first_name="Joyce",
            last_name="Nakato",
        )
        entry = AuditLog.objects.get(table_name="staff", record_id=str(staff.id))
        self.assertEqual(entry.action, "create")
        self.assertEqual(entry.actor_id, self.admin.id)

    def test_duplicate_staff_number_within_school_is_rejected(self):
        create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="jnakato",
            password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                create_staff_member(
                    school_id=str(self.school.id), actor=self.admin, username_or_phone="another",
                    password="TeacherPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
                    first_name="Someone", last_name="Else",
                )


class GranularPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_school_admin_has_full_academics_structure_access_by_default(self):
        admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        for action in ("view", "create", "edit", "delete"):
            self.assertTrue(role_has_permission(admin, "academics_structure", action))

    def test_teacher_has_view_only_academics_structure_access_by_default(self):
        teacher = UserAccount.objects.create_user(
            username_or_phone="teacher", password="x", school=self.school, role=UserAccount.Role.TEACHER
        )
        self.assertTrue(role_has_permission(teacher, "academics_structure", "view"))
        self.assertFalse(role_has_permission(teacher, "academics_structure", "edit"))
        self.assertFalse(role_has_permission(teacher, "staff", "view"))

    def test_other_staff_role_has_no_grants_without_a_custom_role(self):
        other = UserAccount.objects.create_user(
            username_or_phone="coordinator", password="x", school=self.school, role=UserAccount.Role.OTHER_STAFF
        )
        self.assertFalse(role_has_permission(other, "academics_structure", "view"))

    def test_custom_role_grants_exactly_its_assigned_flags(self):
        custom_role = CustomRole.objects.create(school=self.school, name="Sports Coordinator")
        view_flag = PermissionFlag.objects.get(module="academics_structure", action="view")
        custom_role.permissions.add(view_flag)

        coordinator = UserAccount.objects.create_user(
            username_or_phone="coordinator", password="x", school=self.school,
            role=UserAccount.Role.OTHER_STAFF, custom_role=custom_role,
        )
        self.assertTrue(role_has_permission(coordinator, "academics_structure", "view"))
        self.assertFalse(role_has_permission(coordinator, "academics_structure", "edit"))
        self.assertFalse(role_has_permission(coordinator, "staff", "view"))

    def test_custom_role_can_extend_a_named_roles_default_grants(self):
        """Part 3, design principle 1: base role + object-level overrides."""
        extra_role = CustomRole.objects.create(school=self.school, name="Covering Registrar")
        staff_view_flag = PermissionFlag.objects.get(module="staff", action="view")
        extra_role.permissions.add(staff_view_flag)

        teacher_with_extra = UserAccount.objects.create_user(
            username_or_phone="teacher2", password="x", school=self.school,
            role=UserAccount.Role.TEACHER, custom_role=extra_role,
        )
        # Gets the TEACHER default (view on academics_structure) ...
        self.assertTrue(role_has_permission(teacher_with_extra, "academics_structure", "view"))
        # ... PLUS the extra grant from their custom_role override.
        self.assertTrue(role_has_permission(teacher_with_extra, "staff", "view"))

    def test_platform_super_admin_bypasses_all_module_checks(self):
        # Platform admin rows have school_id=NULL, which the RLS policy
        # only allows when NO tenant is set in the session (Part 9's
        # dual-branch policy on accounts_useraccount) — so this specific
        # creation must happen with tenant context cleared, unlike every
        # other test in this class.
        clear_tenant_context()
        sync_db_session_tenant(None)
        platform_admin = UserAccount.objects.create_user(
            username_or_phone="platform", password="x", role=UserAccount.Role.PLATFORM_SUPER_ADMIN
        )
        self.assertTrue(role_has_permission(platform_admin, "anything", "delete"))


class Phase2RLSIsolationTests(TestCase):
    """Same adversarial pattern as Phase 1, applied to the new tables."""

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

    def test_academic_years_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")

        _set_tenant(str(self.school_b.id))
        rows = list(AcademicYear.all_objects.all())
        self.assertEqual(rows, [], "RLS should hide school A's academic year from school B's session")

    def test_staff_rows_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        create_staff_member(
            school_id=str(self.school_a.id), actor=admin, username_or_phone="teacher_a",
            password="x" * 8, role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="A", last_name="Teacher",
        )

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Staff.all_objects.all()), [])

    def test_custom_roles_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        CustomRole.objects.create(school=self.school_a, name="Sports Coordinator")

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(CustomRole.all_objects.all()), [])
