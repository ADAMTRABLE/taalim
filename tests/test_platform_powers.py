"""
Platform Super Administrator powers added on top of "see, create, open": suspend / reactivate / archive a
school (enforced immediately), change its subscription tier, and the platform overview dashboard numbers.
"""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.models import AuditLog
from apps.core.tenant_context import clear_tenant_context
from apps.tenancy.models import School

PASSWORD = "StrongPass123!"


def _reset():
    clear_tenant_context()
    sync_db_session_tenant(None)


class PlatformPowersTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        _reset()
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs", subscription_tier="premium")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")
        cls.platform_admin = UserAccount.objects.create_superuser(username_or_phone="root", password=PASSWORD)
        sync_db_session_tenant(str(cls.school_a.id))
        cls.admin_a = UserAccount.objects.create_user(
            username_or_phone="admin_a", password=PASSWORD, school=cls.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        UserAccount.objects.create_user(
            username_or_phone="parent_a", password=PASSWORD, school=cls.school_a, role=UserAccount.Role.PARENT
        )
        sync_db_session_tenant(str(cls.school_b.id))
        UserAccount.objects.create_user(
            username_or_phone="admin_b", password=PASSWORD, school=cls.school_b, role=UserAccount.Role.SCHOOL_ADMIN
        )
        _reset()

    def setUp(self):
        _reset()

    def _login_response(self, username, school_code=""):
        return APIClient().post(
            "/api/v1/auth/login/",
            {"username_or_phone": username, "password": PASSWORD, "school": school_code},
            format="json",
        )

    def _login(self, username, school_code=""):
        response = self._login_response(username, school_code)
        self.assertEqual(response.status_code, 200, response.content)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    # --- overview ----------------------------------------------------------------------------------

    def test_overview_counts_every_school(self):
        client = self._login("root")
        response = client.get("/api/v1/schools/platform-overview/")
        self.assertEqual(response.status_code, 200, response.content)
        totals = response.data["totals"]
        self.assertEqual(totals["schools"], 2)
        self.assertEqual(totals["active"], 2)
        self.assertEqual(totals["suspended"], 0)
        rows = {row["short_code"]: row for row in response.data["schools"]}
        self.assertEqual(rows["kjs"]["parent_accounts"], 1)
        self.assertEqual(rows["kjs"]["staff_accounts"], 1)
        self.assertEqual(rows["eps"]["parent_accounts"], 0)
        self.assertEqual({t["tier"]: t["count"] for t in response.data["tiers"]}, {"premium": 1, "standard": 1})

    def test_overview_leaves_no_school_context_behind(self):
        client = self._login("root")
        client.get("/api/v1/schools/platform-overview/")
        # The platform token alone must still reach no school's data afterwards.
        response = client.get("/api/v1/schools/campuses/")
        self.assertEqual(response.data["results"], [])

    def test_overview_is_platform_admin_only(self):
        client = self._login("admin_a", "kjs")
        self.assertEqual(client.get("/api/v1/schools/platform-overview/").status_code, 403)

    # --- suspend / reactivate / archive ------------------------------------------------------------

    def test_suspended_school_cannot_sign_in_and_reactivated_school_can(self):
        platform = self._login("root")
        response = platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "suspended"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["status"], "suspended")

        refused = self._login_response("admin_a", "kjs")
        self.assertEqual(refused.status_code, 400, refused.content)
        self.assertIn("school", refused.data)

        platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "active"}, format="json")
        self.assertEqual(self._login_response("admin_a", "kjs").status_code, 200)

    def test_suspension_drops_a_token_that_is_already_signed_in(self):
        in_a = self._login("admin_a", "kjs")
        self.assertEqual(in_a.get("/api/v1/schools/me/").status_code, 200)
        platform = self._login("root")
        platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "suspended"}, format="json")
        self.assertEqual(in_a.get("/api/v1/schools/me/").status_code, 401)

    def test_suspending_one_school_does_not_touch_another(self):
        platform = self._login("root")
        platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "suspended"}, format="json")
        self.assertEqual(self._login_response("admin_b", "eps").status_code, 200)

    def test_platform_admin_can_still_open_a_suspended_school_to_fix_it(self):
        platform = self._login("root")
        platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "suspended"}, format="json")
        self.assertEqual(platform.post(f"/api/v1/schools/{self.school_a.id}/enter/").status_code, 200)

    def test_school_admin_cannot_change_status(self):
        client = self._login("admin_a", "kjs")
        response = client.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "suspended"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(School.objects.get(id=self.school_a.id).status, School.Status.ACTIVE)

    def test_unknown_status_is_rejected(self):
        platform = self._login("root")
        response = platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "deleted"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_status_change_is_audited_as_cross_tenant(self):
        platform = self._login("root")
        platform.post(f"/api/v1/schools/{self.school_a.id}/set-status/", {"status": "archived"}, format="json")
        sync_db_session_tenant(str(self.school_a.id))
        entries = AuditLog.objects.filter(table_name="school", record_id=str(self.school_a.id))
        self.assertTrue(entries.exists())
        self.assertTrue(all(e.is_cross_tenant for e in entries))

    # --- subscription tier ---------------------------------------------------------------------------

    def test_platform_admin_can_change_a_schools_subscription_tier(self):
        platform = self._login("root")
        response = platform.patch(f"/api/v1/schools/{self.school_b.id}/", {"subscription_tier": "premium"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(School.objects.get(id=self.school_b.id).subscription_tier, "premium")

    def test_school_admin_cannot_change_own_subscription_tier(self):
        client = self._login("admin_a", "kjs")
        response = client.patch(f"/api/v1/schools/{self.school_a.id}/", {"subscription_tier": "free"}, format="json")
        self.assertEqual(response.status_code, 403)
