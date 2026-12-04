from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.tenancy.models import School


class Phase10APITests(APITestCase):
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
        cls.year = AcademicYear.objects.create(school=cls.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username="admin_a", password="StrongPass123!"):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/", {"username_or_phone": username, "password": password, "school": "kjs"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def test_download_csv_template_via_api(self):
        client = self._login()
        response = client.get("/api/v1/imports/templates/pupils/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("admission_number", response.content.decode())

    def test_upload_and_commit_flow_via_api(self):
        client = self._login()
        csv_content = (
            "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
            "A-001,Grace,Auma,,2016-03-14,female,P5,2026-01-15\n"
            ",Bad,Row,,2016-05-20,male,P5,2026-01-15\n"
        )
        upload_response = client.post(
            "/api/v1/imports/upload/",
            {"entity_type": "pupils", "csv_content": csv_content},
            format="json",
        )
        self.assertEqual(upload_response.status_code, 201, upload_response.content)
        self.assertEqual(upload_response.data["summary"]["valid_count"], 1)
        self.assertEqual(upload_response.data["summary"]["flagged_count"], 1)
        batch_id = upload_response.data["id"]

        commit_response = client.post(
            f"/api/v1/imports/{batch_id}/commit/",
            {"academic_year": str(self.year.id)},
            format="json",
        )
        self.assertEqual(commit_response.status_code, 200, commit_response.content)
        self.assertEqual(commit_response.data["status"], "committed")
        self.assertEqual(commit_response.data["summary"]["committed_count"], 1)

    def test_teacher_cannot_upload_import(self):
        sync_db_session_tenant(str(self.school.id))
        UserAccount.objects.create_user(
            username_or_phone="teacher_a", password="StrongPass123!", school=self.school, role=UserAccount.Role.TEACHER,
        )
        sync_db_session_tenant(None)

        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/imports/upload/",
            {"entity_type": "pupils", "csv_content": "admission_number,first_name,last_name\n"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
