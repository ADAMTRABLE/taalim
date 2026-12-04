import datetime

from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.pupils.services import admit_pupil
from apps.tenancy.models import School, SchoolConfig


class Phase11APITests(APITestCase):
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
        cls.pupil = admit_pupil(
            school_id=str(cls.school.id), actor=cls.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=cls.year, class_level=cls.p5,
        )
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

    def test_record_discipline_incident_via_api(self):
        client = self._login()
        response = client.post(
            "/api/v1/welfare/discipline/record-incident/",
            {"pupil": str(self.pupil.id), "incident_date": "2026-02-10", "description": "Late to class"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_transport_module_returns_403_when_feature_disabled(self):
        client = self._login()
        response = client.get("/api/v1/transport/routes/")
        self.assertEqual(response.status_code, 403)

    def test_transport_module_works_once_feature_enabled(self):
        sync_db_session_tenant(str(self.school.id))
        SchoolConfig.objects.update_or_create(school=self.school, defaults={"features_enabled": {"transport": True}})
        sync_db_session_tenant(None)

        client = self._login()
        response = client.get("/api/v1/transport/routes/")
        self.assertEqual(response.status_code, 200, response.content)

    def test_library_borrow_flow_via_api(self):
        sync_db_session_tenant(str(self.school.id))
        SchoolConfig.objects.update_or_create(school=self.school, defaults={"features_enabled": {"library": True}})
        sync_db_session_tenant(None)

        client = self._login()
        book_response = client.post(
            "/api/v1/library/books/", {"title": "Things Fall Apart", "total_copies": 1}, format="json",
        )
        self.assertEqual(book_response.status_code, 201, book_response.content)
        book_id = book_response.data["id"]

        borrow_response = client.post(
            f"/api/v1/library/books/{book_id}/borrow/",
            {"pupil": str(self.pupil.id), "borrowed_date": "2026-02-01", "due_date": "2026-02-15"},
            format="json",
        )
        self.assertEqual(borrow_response.status_code, 201, borrow_response.content)
