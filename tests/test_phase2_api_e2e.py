"""
Exercises Phase 2 through the real DRF test client, the same way
tests/test_auth_and_api_isolation.py did for Phase 1 — proving the
permission system and business rules hold at the HTTP layer, not just
when called directly in Python.
"""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.tenancy.models import School


class Phase2APITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

        sync_db_session_tenant(str(cls.school.id))
        cls.admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="StrongPass123!", school=cls.school,
            role=UserAccount.Role.SCHOOL_ADMIN,
        )
        cls.teacher = UserAccount.objects.create_user(
            username_or_phone="teacher_a", password="StrongPass123!", school=cls.school,
            role=UserAccount.Role.TEACHER,
        )
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username, password="StrongPass123!"):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"username_or_phone": username, "password": password, "school": "kjs"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def test_school_admin_can_create_academic_year_via_api(self):
        client = self._login("admin_a")
        response = client.post(
            "/api/v1/academics/academic-years/",
            {"name": "2026", "start_date": "2026-01-01", "end_date": "2026-12-15"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["name"], "2026")

    def test_teacher_cannot_create_academic_year_via_api(self):
        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/academics/academic-years/",
            {"name": "2026", "start_date": "2026-01-01", "end_date": "2026-12-15"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_teacher_can_view_academic_years_via_api(self):
        admin_client = self._login("admin_a")
        admin_client.post(
            "/api/v1/academics/academic-years/",
            {"name": "2026", "start_date": "2026-01-01", "end_date": "2026-12-15"},
            format="json",
        )
        teacher_client = self._login("teacher_a")
        response = teacher_client.get("/api/v1/academics/academic-years/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.data["results"]), 1)

    def test_school_admin_can_provision_a_teacher_via_api(self):
        client = self._login("admin_a")
        response = client.post(
            "/api/v1/staff/",
            {
                "username_or_phone": "jnakato",
                "password": "TeacherPass123!",
                "role": "teacher",
                "staff_number": "T-002",
                "first_name": "Joyce",
                "last_name": "Nakato",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["staff_number"], "T-002")

        # The newly created account should be able to log in immediately.
        new_teacher_client = self._login("jnakato", "TeacherPass123!")
        me = new_teacher_client.get("/api/v1/academics/academic-years/")
        self.assertEqual(me.status_code, 200)

    def test_teacher_cannot_provision_staff_via_api(self):
        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/staff/",
            {
                "username_or_phone": "sneaky",
                "password": "TeacherPass123!",
                "role": "school_admin",
                "staff_number": "T-999",
                "first_name": "Sneaky",
                "last_name": "Person",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_term_overlap_is_rejected_via_api(self):
        client = self._login("admin_a")
        year_response = client.post(
            "/api/v1/academics/academic-years/",
            {"name": "2026", "start_date": "2026-01-01", "end_date": "2026-12-15"},
            format="json",
        )
        year_id = year_response.data["id"]

        client.post(
            "/api/v1/academics/terms/",
            {
                "academic_year": year_id, "name": "Term 1", "sequence": 1,
                "start_date": "2026-02-01", "end_date": "2026-05-01",
            },
            format="json",
        )
        overlapping_response = client.post(
            "/api/v1/academics/terms/",
            {
                "academic_year": year_id, "name": "Term 2", "sequence": 2,
                "start_date": "2026-04-15", "end_date": "2026-08-01",
            },
            format="json",
        )
        self.assertEqual(overlapping_response.status_code, 400)
