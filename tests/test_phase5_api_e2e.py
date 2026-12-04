import datetime

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


class Phase5APITests(APITestCase):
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
        cls.term = Term.objects.create(
            school=cls.school, academic_year=cls.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        homeroom = Subject.objects.create(school=cls.school, name="Homeroom")

        cls.class_teacher_staff = create_staff_member(
            school_id=str(cls.school.id), actor=cls.admin, username_or_phone="teacher_a",
            password="StrongPass123!", role=UserAccount.Role.CLASS_TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        TeacherAssignment.objects.create(
            school=cls.school, staff=cls.class_teacher_staff, subject=homeroom,
            class_level=cls.p5, term=cls.term, is_class_teacher=True,
        )
        cls.pupil = admit_pupil(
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

    def test_bulk_mark_attendance_via_api(self):
        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/attendance/bulk-mark/",
            {
                "date": "2026-02-10", "term": str(self.term.id), "class_level": str(self.p5.id),
                "entries": [{"pupil": str(self.pupil.id), "status": "present"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data[0]["status"], "present")

    def test_attendance_list_filters_by_date(self):
        client = self._login("teacher_a")
        for day in ("2026-02-10", "2026-02-11"):
            client.post(
                "/api/v1/attendance/bulk-mark/",
                {"date": day, "term": str(self.term.id), "class_level": str(self.p5.id),
                 "entries": [{"pupil": str(self.pupil.id), "status": "present"}]},
                format="json",
            )
        one_day = client.get("/api/v1/attendance/?date=2026-02-10")
        self.assertEqual(one_day.status_code, 200)
        self.assertEqual([r["date"] for r in one_day.data["results"]], ["2026-02-10"])

    def test_offline_sync_via_api_reports_conflicts(self):
        admin_client = self._login("admin_a")
        # Server-side change first.
        admin_client.post(
            "/api/v1/attendance/bulk-mark/",
            {
                "date": "2026-02-10", "term": str(self.term.id), "class_level": str(self.p5.id),
                "entries": [{"pupil": str(self.pupil.id), "status": "absent", "reason_code": "sick"}],
            },
            format="json",
        )

        teacher_client = self._login("teacher_a")
        stale_timestamp = (timezone.now() - datetime.timedelta(hours=5)).isoformat()
        response = teacher_client.post(
            "/api/v1/attendance/sync-offline/",
            {
                "term": str(self.term.id), "class_level": str(self.p5.id),
                "entries": [
                    {
                        "pupil": str(self.pupil.id), "date": "2026-02-10", "status": "present",
                        "client_timestamp": stale_timestamp, "idempotency_key": "device-1",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.data["applied"]), 0)
        self.assertEqual(len(response.data["conflicts"]), 1)
        self.assertEqual(response.data["conflicts"][0]["server_status"], "absent")

    def test_direct_attendance_create_endpoint_does_not_exist(self):
        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/attendance/",
            {"pupil": str(self.pupil.id), "date": "2026-02-10", "status": "present"},
            format="json",
        )
        self.assertIn(response.status_code, (403, 404, 405))
