"""Phase 30: Director of Studies, platform-editable role grants, and platform-made roles."""
import uuid

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.assessments.services import is_academic_admin
from apps.core.models import AuditLog, PlatformAuditLog, PlatformRole, RolePermissionOverride
from apps.core.permissions import role_has_permission
from apps.core.tenant_context import clear_tenant_context, get_current_school_id
from apps.core.db import sync_db_session_tenant
from tests import test_phase6_fees_payments as P6
from tests.test_phase8_parent_portal import _login, _set_tenant

PW = "StrongPass123!"


class _PlatformClient(APIClient):
    """A platform administrator's requests carry no tenant, whatever an earlier step in the test bound."""

    def request(self, **kw):
        before = get_current_school_id()
        clear_tenant_context()
        sync_db_session_tenant(None)
        try:
            return super().request(**kw)
        finally:  # the test's own school binding comes back, so it can keep reading its rows
            if before:
                _set_tenant(before)


class RoleTests(P6.FeesAndPaymentsTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.dos = UserAccount.objects.create_user(username_or_phone="dos", password=PW, school=self.school, role="director_of_studies")
        self.head = UserAccount.objects.create_user(username_or_phone="head", password=PW, school=self.school, role="head_teacher")
        self.teacher_u = UserAccount.objects.create_user(username_or_phone="tch", password=PW, school=self.school, role="teacher")
        self.sadm = UserAccount.objects.create_user(username_or_phone="sadm", password=PW, school=self.school, role="school_admin")
        # Platform admin rows have no school, which RLS only allows while no tenant is set.
        clear_tenant_context()
        sync_db_session_tenant(None)
        self.platform = UserAccount.objects.create_user(username_or_phone="root", password=PW, role="platform_super_admin")
        _set_tenant(str(self.school.id))
        self.p = _PlatformClient()
        self.p.force_authenticate(self.platform)

    def tearDown(self):
        cache.clear()

    def reload(self, user):
        _set_tenant(str(self.school.id))  # a request ends by clearing the tenant binding
        user.refresh_from_db()

    def test_dos_runs_academics_but_not_money(self):
        self.assertTrue(is_academic_admin(self.dos))
        for module, action in [("assessments", "approve"), ("academics_structure", "edit"), ("approvals", "view")]:
            self.assertTrue(role_has_permission(self.dos, module, action), (module, action))
        for module, action in [("fees", "view"), ("payments", "create"), ("staff", "edit")]:
            self.assertFalse(role_has_permission(self.dos, module, action), (module, action))
        self.assertFalse(is_academic_admin(self.teacher_u))

    def test_only_platform_admin_edits_role_grants(self):
        _set_tenant(str(self.school.id))
        c = _login(APIClient(), "kjs", "sadm", PW)
        self.assertEqual(c.get("/api/v1/platform/permissions/").status_code, 403)
        self.assertEqual(c.put("/api/v1/platform/roles/builtin/teacher/", {"grants": ["fees.view"]}, format="json").status_code, 403)
        self.assertEqual(self.p.get("/api/v1/platform/permissions/").status_code, 200)

    def test_revoking_a_default_applies_at_once_and_is_audited(self):
        self.assertTrue(is_academic_admin(self.head))
        r = self.p.put("/api/v1/platform/roles/builtin/head_teacher/", {"revokes": ["assessments.approve"], "note": "school asked"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.reload(self.head)
        self.assertFalse(is_academic_admin(self.head))
        self.assertTrue(role_has_permission(self.head, "assessments", "view"))  # everything else untouched
        log = PlatformAuditLog.objects.filter(subject="role_permission_override").first()
        self.assertEqual((log.new_value["revokes"], log.note, log.actor_id), (["assessments.approve"], "school asked", self.platform.id))
        # putting it back (empty overrides) restores the default
        self.p.put("/api/v1/platform/roles/builtin/head_teacher/", {}, format="json")
        self.assertTrue(is_academic_admin(self.head))

    def test_granting_extra_permission_and_noop_filtering(self):
        self.assertFalse(role_has_permission(self.teacher_u, "fees", "view"))
        r = self.p.put("/api/v1/platform/roles/builtin/teacher/", {"grants": ["fees.view", "pupils.view"]}, format="json")
        self.assertEqual(r.data["grants"], ["fees.view"])  # pupils.view was already a default: dropped
        self.assertTrue(role_has_permission(self.teacher_u, "fees", "view"))
        self.assertFalse(role_has_permission(self.teacher_u, "fees", "approve"))

    def test_override_can_be_limited_to_one_school(self):
        other = uuid.uuid4()
        self.p.put("/api/v1/platform/roles/builtin/teacher/", {"school": str(self.school.id), "grants": ["fees.view"]}, format="json")
        self.assertTrue(role_has_permission(self.teacher_u, "fees", "view"))
        self.teacher_u.school_id = other  # same role, a different school: unaffected
        self.assertFalse(role_has_permission(self.teacher_u, "fees", "view"))
        self.assertEqual(RolePermissionOverride.objects.filter(school_id=self.school.id).count(), 1)
        # a change aimed at one school also shows in that school's own audit trail
        _set_tenant(str(self.school.id))
        mine = AuditLog.objects.filter(table_name="role_permission_override").first()
        self.assertTrue(mine.new_value["by_platform"])

    def test_school_override_beats_global(self):
        self.p.put("/api/v1/platform/roles/builtin/teacher/", {"grants": ["fees.view"]}, format="json")
        self.p.put("/api/v1/platform/roles/builtin/teacher/", {"school": str(self.school.id), "revokes": ["pupils.view"]}, format="json")
        self.assertTrue(role_has_permission(self.teacher_u, "fees", "view"))   # global grant still applies
        self.assertFalse(role_has_permission(self.teacher_u, "pupils", "view"))  # this school took it away

    def test_cannot_lock_a_school_out_of_managing_itself(self):
        r = self.p.put("/api/v1/platform/roles/builtin/school_admin/", {"revokes": ["staff.edit"]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.p.put("/api/v1/platform/roles/builtin/school_admin/", {"revokes": ["approvals.edit"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.p.put("/api/v1/platform/roles/builtin/parent/", {"grants": ["fees.view"]}, format="json").status_code, 400)
        self.assertEqual(self.p.put("/api/v1/platform/roles/builtin/teacher/", {"grants": ["nope.view"]}, format="json").status_code, 400)
        self.assertEqual(self.p.put("/api/v1/platform/roles/builtin/teacher/", {"grants": ["fees.view"], "revokes": ["fees.view"]}, format="json").status_code, 400)

    def test_platform_role_lifecycle_and_attachment(self):
        r = self.p.post("/api/v1/platform/roles/", {"name": "Exams Officer", "permissions": ["assessments.view", "assessments.approve"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.data["id"]
        self.assertEqual(self.p.post("/api/v1/platform/roles/", {"name": "exams officer"}, format="json").status_code, 400)
        self.assertEqual(self.p.post("/api/v1/platform/roles/", {"name": "Teacher"}, format="json").status_code, 400)  # clashes with a built-in
        # the school administrator attaches it to a teacher account
        _set_tenant(str(self.school.id))
        adm = _login(APIClient(), "kjs", "sadm", PW)
        _set_tenant(str(self.school.id))
        r2 = adm.patch(f"/api/v1/admin/users/{self.teacher_u.id}/", {"platform_role": rid}, format="json")
        self.assertEqual(r2.status_code, 200, r2.content)
        self.reload(self.teacher_u)
        self.assertTrue(is_academic_admin(self.teacher_u))
        self.assertFalse(role_has_permission(self.teacher_u, "fees", "view"))
        # the catalogue the school sees lists active platform roles
        _set_tenant(str(self.school.id))
        self.assertIn("Exams Officer", [x["name"] for x in adm.get("/api/v1/admin/roles/").data["platform_roles"]])
        # cannot delete while used; switching it off removes the access
        self.assertEqual(self.p.delete(f"/api/v1/platform/roles/{rid}/").status_code, 400)
        self.p.put(f"/api/v1/platform/roles/{rid}/", {"name": "Exams Officer", "permissions": ["assessments.approve"], "is_active": False}, format="json")
        self.reload(self.teacher_u)
        self.assertFalse(is_academic_admin(self.teacher_u))
        # detach, then delete
        _set_tenant(str(self.school.id))
        adm.patch(f"/api/v1/admin/users/{self.teacher_u.id}/", {"platform_role": None}, format="json")
        self.assertEqual(self.p.delete(f"/api/v1/platform/roles/{rid}/").status_code, 204)
        self.assertFalse(PlatformRole.objects.filter(id=rid).exists())

    def test_inactive_platform_role_cannot_be_attached(self):
        role = PlatformRole.objects.create(name="Dormant", is_active=False)
        _set_tenant(str(self.school.id))
        adm = _login(APIClient(), "kjs", "sadm", PW)
        _set_tenant(str(self.school.id))
        self.assertEqual(adm.patch(f"/api/v1/admin/users/{self.teacher_u.id}/", {"platform_role": str(role.id)}, format="json").status_code, 400)


# This class reuses the fixture of its base but not the base's own tests (they run in their own module).
for _name in dir(P6.FeesAndPaymentsTestCase):
    if _name.startswith("test_") and _name not in RoleTests.__dict__:
        setattr(RoleTests, _name, None)
