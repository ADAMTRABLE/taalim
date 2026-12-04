"""
Exercises the full Phase 1 Definition of Done end-to-end: provision a
school, log an admin in via JWT (resolving tenant context from the
school code), and confirm the API only ever returns that school's data
— using the real DRF test client, not direct ORM/context manipulation.
"""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.tenancy.models import Campus, School


class EndToEndTenantFlowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

        sync_db_session_tenant(str(cls.school_a.id))
        cls.admin_a = UserAccount.objects.create_user(
            username_or_phone="admin_a",
            password="StrongPass123!",
            school=cls.school_a,
            role=UserAccount.Role.SCHOOL_ADMIN,
        )
        sync_db_session_tenant(str(cls.school_b.id))
        cls.admin_b = UserAccount.objects.create_user(
            username_or_phone="admin_b",
            password="StrongPass123!",
            school=cls.school_b,
            role=UserAccount.Role.SCHOOL_ADMIN,
        )

        sync_db_session_tenant(str(cls.school_a.id))
        Campus.objects.create(school=cls.school_a, name="Main Campus")
        sync_db_session_tenant(str(cls.school_b.id))
        Campus.objects.create(school=cls.school_b, name="Entebbe Campus")
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username, password, school_code):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"username_or_phone": username, "password": password, "school": school_code},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        access_token = response.data["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        return client

    def test_wrong_school_code_rejects_login_even_with_correct_password(self):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"username_or_phone": "admin_a", "password": "StrongPass123!", "school": "eps"},
            format="json",
        )
        # admin_a doesn't exist under school "eps" — RLS hides that row
        # from this session entirely, so it's a plain auth failure.
        self.assertEqual(response.status_code, 401)

    def test_admin_can_login_and_see_only_own_school_via_me_endpoint(self):
        client = self._login("admin_a", "StrongPass123!", "kjs")
        response = client.get("/api/v1/schools/me/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["short_code"], "kjs")

    def test_admin_only_sees_own_school_campuses_via_api(self):
        client = self._login("admin_a", "StrongPass123!", "kjs")
        response = client.get("/api/v1/schools/campuses/")
        self.assertEqual(response.status_code, 200, response.content)
        names = [c["name"] for c in response.data["results"]]
        self.assertEqual(names, ["Main Campus"])

    def test_two_different_schools_get_two_completely_isolated_sessions(self):
        client_a = self._login("admin_a", "StrongPass123!", "kjs")
        client_b = self._login("admin_b", "StrongPass123!", "eps")

        resp_a = client_a.get("/api/v1/schools/campuses/")
        resp_b = client_b.get("/api/v1/schools/campuses/")

        names_a = [c["name"] for c in resp_a.data["results"]]
        names_b = [c["name"] for c in resp_b.data["results"]]

        self.assertEqual(names_a, ["Main Campus"])
        self.assertEqual(names_b, ["Entebbe Campus"])

    def test_non_platform_admin_cannot_create_school(self):
        client = self._login("admin_a", "StrongPass123!", "kjs")
        response = client.post(
            "/api/v1/schools/",
            {"name": "Rogue School", "short_code": "rogue"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
