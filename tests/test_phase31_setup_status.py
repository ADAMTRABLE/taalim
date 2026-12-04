"""The setup checklist reports what is missing and clears as the school configures itself."""
from rest_framework.test import APIClient
from tests.test_phase8_parent_portal import _login
from apps.tenancy import setup_status
from apps.tenancy.models import School
from tests import test_phase8_parent_portal as P8
from tests.test_phase8_parent_portal import _set_tenant


class SetupStatusTests(P8.ParentPortalTests):
    def keys(self, st, done):
        return {c["key"] for c in st["checks"] if c["done"] is done}

    def test_checklist(self):
        _set_tenant(str(self.school.id))
        st = setup_status.build(self.school.id)
        todo = self.keys(st, False)
        self.assertIn("head", todo)       # fixture has only an administrator
        self.assertIn("bursar", todo)
        self.assertIn("kinds", todo)
        self.assertIn("grading", todo)
        self.assertIn("sessions", todo)
        self.assertFalse(st["ready"])
        self.assertGreater(st["required_open"], 0)
        self.assertTrue({"year", "classes", "fees"} <= self.keys(st, True))

    def test_endpoint_for_staff_not_parents(self):
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        r = staff.get("/api/v1/schools/me/setup-status/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("checks", r.json())
        self.assertIn(self.parent.get("/api/v1/schools/me/setup-status/").status_code, (401, 403))

    def test_clears_when_done(self):
        from apps.accounts.models import UserAccount
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="hm", password="StrongPass123!", school=self.school, role="head_teacher")
        self.assertIn("head", self.keys(setup_status.build(self.school.id), True))


for _n in [n for n in dir(P8.ParentPortalTests) if n.startswith("test_")]:
    setattr(SetupStatusTests, _n, None)
