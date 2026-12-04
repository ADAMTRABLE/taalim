"""
Platform Super Administrator: see every school, create one, open one and set it up.

Every school stays an independent tenant throughout — these tests check both that the platform
administrator can do the job and that opening school A never exposes school B.
"""

from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.models import AuditLog
from apps.core.tenant_context import clear_tenant_context, tenant_context
from apps.tenancy.models import Campus, School, SchoolConfig

PASSWORD = "StrongPass123!"


def _reset():
    clear_tenant_context()
    sync_db_session_tenant(None)


class PlatformSchoolsTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        _reset()
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")
        cls.platform_admin = UserAccount.objects.create_superuser(username_or_phone="root", password=PASSWORD)
        sync_db_session_tenant(str(cls.school_a.id))
        cls.admin_a = UserAccount.objects.create_user(
            username_or_phone="admin_a", password=PASSWORD, school=cls.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        sync_db_session_tenant(str(cls.school_b.id))
        cls.admin_b = UserAccount.objects.create_user(
            username_or_phone="admin_b", password=PASSWORD, school=cls.school_b, role=UserAccount.Role.SCHOOL_ADMIN
        )
        Campus.objects.create(school=cls.school_b, name="Entebbe Campus")
        _reset()

    def setUp(self):
        _reset()

    def _login(self, username, school_code=""):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"username_or_phone": username, "password": PASSWORD, "school": school_code},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def _open_school(self, platform_client, school):
        response = platform_client.post(f"/api/v1/schools/{school.id}/enter/")
        self.assertEqual(response.status_code, 200, response.content)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client, response.data

    # --- the list -----------------------------------------------------------------------------

    def test_platform_admin_sees_every_school(self):
        client = self._login("root")
        response = client.get("/api/v1/schools/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual({s["short_code"] for s in response.data["results"]}, {"kjs", "eps"})

    def test_school_admin_still_sees_only_own_school(self):
        client = self._login("admin_a", "kjs")
        response = client.get("/api/v1/schools/")
        self.assertEqual([s["short_code"] for s in response.data["results"]], ["kjs"])

    def test_list_can_be_searched(self):
        client = self._login("root")
        response = client.get("/api/v1/schools/", {"search": "entebbe"})
        self.assertEqual([s["short_code"] for s in response.data["results"]], ["eps"])

    # --- creating a school ----------------------------------------------------------------------

    def test_platform_admin_creates_school_with_first_admin_who_can_sign_in(self):
        client = self._login("root")
        response = client.post(
            "/api/v1/schools/",
            {
                "name": "Jinja Hill School",
                "short_code": "jhs",
                "admin_username": "jhs_admin",
                "admin_password": PASSWORD,
                "admin_email": "head@jhs.example",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertNotIn("admin_password", response.data)
        school = School.objects.get(short_code="jhs")
        self.assertTrue(SchoolConfig.objects.filter(school=school).exists())

        new_admin = self._login("jhs_admin", "jhs")
        self.assertEqual(new_admin.get("/api/v1/schools/me/").data["short_code"], "jhs")

    def test_school_can_be_created_without_an_admin_account(self):
        client = self._login("root")
        response = client.post("/api/v1/schools/", {"name": "Gulu Primary", "short_code": "gps"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)

    def test_duplicate_code_is_rejected_whatever_the_case(self):
        client = self._login("root")
        response = client.post("/api/v1/schools/", {"name": "Copy", "short_code": "KJS"}, format="json")
        self.assertEqual(response.status_code, 400, response.content)

    def test_admin_username_without_password_is_rejected(self):
        client = self._login("root")
        response = client.post(
            "/api/v1/schools/", {"name": "Half", "short_code": "half", "admin_username": "x"}, format="json"
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(School.objects.filter(short_code="half").exists())

    def test_school_admin_cannot_open_or_edit_schools(self):
        client = self._login("admin_a", "kjs")
        self.assertEqual(client.post(f"/api/v1/schools/{self.school_b.id}/enter/").status_code, 403)
        self.assertEqual(client.patch(f"/api/v1/schools/{self.school_a.id}/", {"name": "Mine"}, format="json").status_code, 403)

    def test_platform_admin_can_edit_details_but_not_the_code(self):
        client = self._login("root")
        ok = client.patch(f"/api/v1/schools/{self.school_a.id}/", {"motto": "Excellence"}, format="json")
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(ok.data["motto"], "Excellence")
        bad = client.patch(f"/api/v1/schools/{self.school_a.id}/", {"short_code": "other"}, format="json")
        self.assertEqual(bad.status_code, 400, bad.content)

    # --- opening a school and setting it up -------------------------------------------------------

    def test_platform_token_alone_reaches_no_school_data(self):
        client = self._login("root")
        response = client.get("/api/v1/schools/campuses/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])

    def test_opened_school_is_the_only_school_in_view(self):
        platform = self._login("root")
        in_b, tokens = self._open_school(platform, self.school_b)
        self.assertEqual(in_b.get("/api/v1/schools/me/").data["short_code"], "eps")
        names = [c["name"] for c in in_b.get("/api/v1/schools/campuses/").data["results"]]
        self.assertEqual(names, ["Entebbe Campus"])
        self.assertTrue(tokens["refresh"])

    def test_setup_done_inside_a_school_lands_in_that_school_only(self):
        platform = self._login("root")
        in_a, _ = self._open_school(platform, self.school_a)
        created = in_a.post("/api/v1/schools/campuses/", {"name": "North Campus"}, format="json")
        self.assertEqual(created.status_code, 201, created.content)

        # The request has finished and cleared its tenant, so say which school to read from.
        sync_db_session_tenant(str(self.school_a.id))
        with tenant_context(self.school_a.id):
            self.assertEqual(list(Campus.objects.values_list("name", flat=True)), ["North Campus"])
        sync_db_session_tenant(str(self.school_b.id))
        self.assertEqual(list(Campus.all_objects.values_list("name", flat=True)), ["Entebbe Campus"])

    def test_staff_can_be_created_inside_an_opened_school(self):
        platform = self._login("root")
        in_a, _ = self._open_school(platform, self.school_a)
        response = in_a.post(
            "/api/v1/staff/",
            {
                "username_or_phone": "teacher_a",
                "password": PASSWORD,
                "role": "teacher",
                "staff_number": "T001",
                "first_name": "Grace",
                "last_name": "Nakato",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self._login("teacher_a", "kjs").get("/api/v1/schools/me/").data["short_code"], "kjs")

    def test_platform_account_keeps_no_school_after_acting(self):
        platform = self._login("root")
        self._open_school(platform, self.school_a)
        _reset()
        self.assertIsNone(UserAccount.objects.get(username_or_phone="root").school_id)

    def test_actions_inside_a_school_are_audited_as_cross_tenant(self):
        platform = self._login("root")
        in_a, _ = self._open_school(platform, self.school_a)
        in_a.post("/api/v1/schools/campuses/", {"name": "North Campus"}, format="json")
        sync_db_session_tenant(str(self.school_a.id))
        entries = AuditLog.objects.filter(table_name="school", record_id=str(self.school_a.id))
        self.assertTrue(entries.exists())
        self.assertTrue(all(e.is_cross_tenant for e in entries))
        self.assertTrue(all(str(e.actor_id) == str(self.platform_admin.id) for e in entries))

    def test_archived_school_cannot_be_opened(self):
        School.objects.filter(id=self.school_b.id).update(status=School.Status.ARCHIVED)
        platform = self._login("root")
        response = platform.post(f"/api/v1/schools/{self.school_b.id}/enter/")
        self.assertEqual(response.status_code, 400)

    # --- the tenant boundary holds -----------------------------------------------------------------

    def test_school_users_cannot_forge_their_way_into_another_school(self):
        refresh = RefreshToken.for_user(self.admin_a)
        refresh["school_id"] = str(self.school_a.id)
        refresh["acting_school_id"] = str(self.school_b.id)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
        self.assertEqual(client.get("/api/v1/schools/campuses/").status_code, 401)

    def test_opened_school_token_is_dropped_when_school_is_archived(self):
        platform = self._login("root")
        in_a, _ = self._open_school(platform, self.school_a)
        School.objects.filter(id=self.school_a.id).update(status=School.Status.ARCHIVED)
        self.assertEqual(in_a.get("/api/v1/schools/me/").status_code, 401)
