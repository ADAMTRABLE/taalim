from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.pupils.services import admit_pupil
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


class Phase7APITests(APITestCase):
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
        create_staff_member(
            school_id=str(cls.school.id), actor=cls.admin, username_or_phone="bursar_a",
            password="StrongPass123!", role=UserAccount.Role.BURSAR, staff_number="B-001",
            first_name="Ruth", last_name="Achieng",
        )
        create_staff_member(
            school_id=str(cls.school.id), actor=cls.admin, username_or_phone="teacher_a",
            password="StrongPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        cls.year = AcademicYear.objects.create(school=cls.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        cls.term = Term.objects.create(
            school=cls.school, academic_year=cls.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        admit_pupil(
            school_id=str(cls.school.id), actor=cls.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=cls.year, class_level=cls.p5,
        )
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username, password="StrongPass123!"):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/", {"username_or_phone": username, "password": password, "school": "kjs"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def test_bursar_can_access_finance_reports(self):
        client = self._login("bursar_a")
        response = client.get(f"/api/v1/reports/finance/collection-summary/?term={self.term.id}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("total_invoiced_minor_units", response.data)

    def test_bursar_cannot_access_admin_reports(self):
        client = self._login("bursar_a")
        response = client.get("/api/v1/reports/admin/staff-register/")
        self.assertEqual(response.status_code, 403)

    def test_teacher_can_access_academic_reports_but_not_finance(self):
        client = self._login("teacher_a")

        academic_response = client.get(f"/api/v1/reports/academic/class-results/?term={self.term.id}&class_level={self.p5.id}")
        self.assertEqual(academic_response.status_code, 200, academic_response.content)

        finance_response = client.get(f"/api/v1/reports/finance/collection-summary/?term={self.term.id}")
        self.assertEqual(finance_response.status_code, 403)

    def test_school_admin_can_access_every_report_category(self):
        client = self._login("admin_a")
        endpoints = [
            f"/api/v1/reports/academic/class-results/?term={self.term.id}&class_level={self.p5.id}",
            f"/api/v1/reports/finance/collection-summary/?term={self.term.id}",
            "/api/v1/reports/admin/staff-register/",
            f"/api/v1/reports/attendance/daily/?date=2026-02-10&class_level={self.p5.id}",
        ]
        for url in endpoints:
            response = client.get(url)
            self.assertEqual(response.status_code, 200, f"{url} -> {response.content}")

    def test_pupil_register_report_via_api(self):
        client = self._login("admin_a")
        response = client.get(f"/api/v1/reports/admin/pupil-register/?class_level={self.p5.id}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["admission_number"], "A-001")
