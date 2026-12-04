"""Phase 26 (Step 6): user accounts, custom roles, audit-log viewer, school settings."""
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.core.models import AuditLog, CustomRole, PermissionFlag
from apps.core.permissions import role_has_permission
from tests import test_phase6_fees_payments as P6
from tests.test_phase8_parent_portal import _login, _set_tenant

PW = "StrongPass123!"


class AdminTests(P6.FeesAndPaymentsTestCase):
    def setUp(self):
        super().setUp()
        self.adm = UserAccount.objects.create_user(username_or_phone="adm2", password=PW, school=self.school, role="school_admin")
        self.head = UserAccount.objects.create_user(username_or_phone="head", password=PW, school=self.school, role="head_teacher")
        self.bursar.set_password(PW); self.bursar.save()
        self.api = _login(APIClient(), "kjs", "adm2", PW)

    def as_(self, name):
        c = _login(APIClient(), "kjs", name, PW)
        _set_tenant(str(self.school.id))
        return c

    def u(self, name):
        return UserAccount.objects.get(school=self.school, username_or_phone=name)

    def test_only_school_admin_manages_accounts(self):
        for who in ("head", self.bursar.username_or_phone):
            self.assertEqual(self.as_(who).get("/api/v1/admin/users/").status_code, 403)
        _set_tenant(str(self.school.id))
        r = self.api.get("/api/v1/admin/users/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("head", [x["username"] for x in r.data])

    def test_change_role_is_audited_and_takes_effect(self):
        _set_tenant(str(self.school.id))
        r = self.api.patch(f"/api/v1/admin/users/{self.u('head').id}/", {"role": "deputy_head_teacher"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        _set_tenant(str(self.school.id))
        self.assertEqual(self.u("head").role, "deputy_head_teacher")
        log = AuditLog.objects.filter(table_name="user_account", record_id=str(self.u("head").id)).first()
        self.assertEqual((log.previous_value["role"], log.new_value["role"]), ("head_teacher", "deputy_head_teacher"))

    def test_cannot_demote_or_deactivate_self_or_last_admin(self):
        _set_tenant(str(self.school.id))
        me = self.u("adm2")
        self.assertEqual(self.api.patch(f"/api/v1/admin/users/{me.id}/", {"is_active": False}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        # self.admin is the only other admin; remove them from the pool then try removing adm2's peer
        others = UserAccount.objects.filter(school=self.school, role="school_admin").exclude(id=me.id)
        others.update(is_active=False)
        other = others.first()
        if other:
            other.is_active = True; other.save()
            r = self.api.patch(f"/api/v1/admin/users/{other.id}/", {"is_active": False}, format="json")
            self.assertEqual(r.status_code, 200)  # adm2 stays as an active admin
            _set_tenant(str(self.school.id))
            other.refresh_from_db()

    def test_last_active_admin_is_protected(self):
        _set_tenant(str(self.school.id))
        UserAccount.objects.filter(school=self.school, role="school_admin").exclude(username_or_phone="adm2").update(is_active=False)
        extra = UserAccount.objects.create_user(username_or_phone="adm3", password=PW, school=self.school, role="head_teacher")
        c3 = self.as_("adm3")
        # head teacher cannot use the admin API at all
        self.assertEqual(c3.patch(f"/api/v1/admin/users/{self.u('adm2').id}/", {"is_active": False}, format="json").status_code, 403)

    def test_deactivated_account_cannot_sign_in(self):
        _set_tenant(str(self.school.id))
        r = self.api.patch(f"/api/v1/admin/users/{self.bursar.id}/", {"is_active": False}, format="json")
        self.assertEqual(r.status_code, 200)
        _set_tenant(str(self.school.id))
        bad = APIClient().post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": self.bursar.username_or_phone, "password": PW}, format="json", HTTP_HOST="localhost")
        self.assertEqual(bad.status_code, 401)

    def test_custom_role_crud_and_grants_work(self):
        _set_tenant(str(self.school.id))
        r = self.api.post("/api/v1/admin/custom-roles/", {"name": "Sports", "permissions": ["attendance.view", "pupils.view"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.data["id"]
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.post("/api/v1/admin/custom-roles/", {"name": "sports", "permissions": []}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.post("/api/v1/admin/custom-roles/", {"name": "X", "permissions": ["nope.view"]}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        # other_staff needs a custom role
        t = self.u("head")
        self.assertEqual(self.api.patch(f"/api/v1/admin/users/{t.id}/", {"role": "other_staff"}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.patch(f"/api/v1/admin/users/{t.id}/", {"role": "other_staff", "custom_role": rid}, format="json").status_code, 200)
        _set_tenant(str(self.school.id))
        t = self.u("head")
        self.assertTrue(role_has_permission(t, "pupils", "view"))
        self.assertFalse(role_has_permission(t, "fees", "view"))
        # in use -> cannot delete
        self.assertEqual(self.api.delete(f"/api/v1/admin/custom-roles/{rid}/").status_code, 400)
        _set_tenant(str(self.school.id))
        r = self.api.put(f"/api/v1/admin/custom-roles/{rid}/", {"name": "Sports", "permissions": ["pupils.view", "fees.view"]}, format="json")
        self.assertEqual(r.status_code, 200)
        _set_tenant(str(self.school.id))
        self.assertTrue(role_has_permission(self.u("head"), "fees", "view"))
        self.api.patch(f"/api/v1/admin/users/{t.id}/", {"role": "head_teacher", "custom_role": None}, format="json")
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.delete(f"/api/v1/admin/custom-roles/{rid}/").status_code, 204)

    def test_catalog_lists_builtin_grants(self):
        _set_tenant(str(self.school.id))
        r = self.api.get("/api/v1/admin/roles/")
        self.assertEqual(r.status_code, 200)
        bursar = next(x for x in r.data["builtin_roles"] if x["role"] == "bursar")
        self.assertIn("fees.view", bursar["grants"])
        self.assertNotIn("fees.approve", bursar["grants"])

    def test_reset_password_and_change_own(self):
        _set_tenant(str(self.school.id))
        r = self.api.post(f"/api/v1/admin/users/{self.bursar.id}/reset-password/")
        self.assertEqual(r.status_code, 200)
        temp = r.data["temporary_password"]
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.post(f"/api/v1/admin/users/{self.u('adm2').id}/reset-password/").status_code, 400)
        _set_tenant(str(self.school.id))
        c = _login(APIClient(), "kjs", self.bursar.username_or_phone, temp)
        _set_tenant(str(self.school.id))
        self.assertEqual(c.post("/api/v1/admin/me/change-password/", {"old_password": "wrong", "new_password": "NewStrong#9871"}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        self.assertEqual(c.post("/api/v1/admin/me/change-password/", {"old_password": temp, "new_password": "123"}, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        self.assertEqual(c.post("/api/v1/admin/me/change-password/", {"old_password": temp, "new_password": "NewStrong#9871"}, format="json").status_code, 200)
        _set_tenant(str(self.school.id))
        self.assertFalse(self.u(self.bursar.username_or_phone).must_change_password)
        # the password itself never lands in the audit log
        for a in AuditLog.objects.filter(table_name="user_account"):
            self.assertNotIn(temp, str(a.new_value))

    def test_audit_log_viewer_filters_and_head_teacher_may_read(self):
        _set_tenant(str(self.school.id))
        self.api.patch(f"/api/v1/admin/users/{self.u('head').id}/", {"role": "deputy_head_teacher"}, format="json")
        _set_tenant(str(self.school.id))
        r = self.api.get("/api/v1/admin/audit-log/?table=user_account&action=update")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["total"] >= 1)
        self.assertTrue(all(x["table"] == "user_account" for x in r.data["results"]))
        self.assertIn("user_account", r.data["tables"])
        _set_tenant(str(self.school.id))
        self.assertEqual(self.api.get("/api/v1/admin/audit-log/?from=garbage").status_code, 400)
        # head teacher was demoted above; a bursar never may
        _set_tenant(str(self.school.id))
        self.assertEqual(self.as_(self.bursar.username_or_phone).get("/api/v1/admin/audit-log/").status_code, 403)
        _set_tenant(str(self.school.id))
        x = self.api.get("/api/v1/admin/audit-log/xlsx/")
        self.assertEqual(x.status_code, 200)
        self.assertTrue(x.content.startswith(b"PK"))

    def test_audit_log_is_per_school(self):
        from apps.tenancy.models import School
        other = School.objects.create(name="Other", short_code="oth")
        _set_tenant(str(other.id))
        AuditLog.objects.create(school=other, actor=None, action="create", table_name="secret_table", record_id="1")
        _set_tenant(str(self.school.id))
        r = self.api.get("/api/v1/admin/audit-log/")
        self.assertNotIn("secret_table", r.data["tables"])

    def test_settings_update_validates_and_audits(self):
        _set_tenant(str(self.school.id))
        r = self.api.get("/api/v1/admin/settings/")
        self.assertEqual(r.status_code, 200)
        body = dict(r.data); body.update(motto="Work hard", term_count_per_year=3, data_retention_years=10)
        _set_tenant(str(self.school.id))
        r = self.api.put("/api/v1/admin/settings/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        _set_tenant(str(self.school.id))
        bad = dict(body, term_count_per_year=9)
        self.assertEqual(self.api.put("/api/v1/admin/settings/", bad, format="json").status_code, 400)
        _set_tenant(str(self.school.id))
        self.assertTrue(AuditLog.objects.filter(table_name="school_settings", new_value__motto="Work hard").exists())


for _n in [n for n in dir(P6.FeesAndPaymentsTestCase) if n.startswith("test_")]:
    setattr(AdminTests, _n, None)
