from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.guardians.models import Guardian
from apps.guardians.services import link_guardian_to_pupil
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


class Phase9APITests(APITestCase):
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
        cls.math = Subject.objects.create(school=cls.school, name="Mathematics")

        cls.teacher_staff = create_staff_member(
            school_id=str(cls.school.id), actor=cls.admin, username_or_phone="teacher_a",
            password="StrongPass123!", role=UserAccount.Role.TEACHER, staff_number="T-001",
            first_name="Joyce", last_name="Nakato",
        )
        TeacherAssignment.objects.create(
            school=cls.school, staff=cls.teacher_staff, subject=cls.math, class_level=cls.p5, term=cls.term,
        )
        cls.pupil = admit_pupil(
            school_id=str(cls.school.id), actor=cls.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=cls.year, class_level=cls.p5,
        )
        guardian = Guardian.objects.create(school=cls.school, first_name="Peter", last_name="Auma", phone="+256700000001")
        link_guardian_to_pupil(pupil=cls.pupil, guardian=guardian, actor=cls.admin, relationship_type="father")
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

    def test_post_announcement_via_api(self):
        client = self._login("admin_a")
        response = client.post(
            "/api/v1/communication/announcements/",
            {"title": "Term begins", "body": "School reopens Feb 1st.", "audience_scope": "school", "publish_date": "2026-01-20"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_teacher_posts_homework_for_own_class_via_api(self):
        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/communication/homework/",
            {
                "subject": str(self.math.id), "term": str(self.term.id), "class_level": str(self.p5.id),
                "title": "Fractions", "description": "Exercises 1-10", "due_date": "2026-02-15",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_send_message_via_api_leaves_recipient_queued(self):
        client = self._login("admin_a")
        response = client.post(
            "/api/v1/communication/messages/send/",
            {"body": "PTA meeting Friday.", "audience_type": "individual", "pupil": str(self.pupil.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["recipients"][0]["delivery_status"], "queued")

    def test_direct_message_create_endpoint_does_not_exist(self):
        client = self._login("admin_a")
        response = client.post(
            "/api/v1/communication/messages/",
            {"body": "x", "audience_type": "individual"},
            format="json",
        )
        self.assertIn(response.status_code, (403, 404, 405))
