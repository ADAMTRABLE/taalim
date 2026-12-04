from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.guardians.models import Guardian
from apps.tenancy.models import School


class Phase3APITests(APITestCase):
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
        cls.year = AcademicYear.objects.create(
            school=cls.school, name="2026", start_date="2026-01-01", end_date="2026-12-15"
        )
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username="admin_a", password="StrongPass123!"):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"username_or_phone": username, "password": password, "school": "kjs"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def test_admit_pupil_via_api(self):
        client = self._login()
        response = client.post(
            "/api/v1/pupils/admit/",
            {
                "admission_number": "A-001", "first_name": "Grace", "last_name": "Auma",
                "academic_year": str(self.year.id), "class_level": str(self.p5.id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["admission_number"], "A-001")

    def test_direct_pupil_create_endpoint_does_not_exist(self):
        """
        POST /pupils/ (bare create) must not exist — /admit/ is the
        only entry point. DRF checks permissions before method
        existence, so a role without pupils.edit gets 403; a role
        WITH it (like School Admin) would get 405 instead. Either way,
        the bare create must never actually create a pupil.
        """
        client = self._login()
        response = client.post(
            "/api/v1/pupils/",
            {"admission_number": "A-002", "first_name": "X", "last_name": "Y"},
            format="json",
        )
        self.assertIn(response.status_code, (403, 404, 405))
        from apps.core.db import sync_db_session_tenant as _sync
        from apps.pupils.models import Pupil

        _sync(str(self.school.id))
        self.assertFalse(Pupil.all_objects.filter(admission_number="A-002").exists())
        _sync(None)

    def test_promote_pupil_via_api(self):
        client = self._login()
        admit_response = client.post(
            "/api/v1/pupils/admit/",
            {
                "admission_number": "A-001", "first_name": "Grace", "last_name": "Auma",
                "academic_year": str(self.year.id), "class_level": str(self.p5.id),
            },
            format="json",
        )
        pupil_id = admit_response.data["id"]

        sync_db_session_tenant(str(self.school.id))
        next_year = AcademicYear.objects.create(
            school=self.school, name="2027", start_date="2027-01-01", end_date="2027-12-15"
        )
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        sync_db_session_tenant(None)
        promote_response = client.post(
            f"/api/v1/pupils/{pupil_id}/promote/",
            {"academic_year": str(next_year.id), "class_level": str(p6.id)},
            format="json",
        )
        self.assertEqual(promote_response.status_code, 201, promote_response.content)
        self.assertEqual(promote_response.data["enrollment_type"], "promoted")

    def test_admit_then_link_guardian_via_api(self):
        client = self._login()
        admit_response = client.post(
            "/api/v1/pupils/admit/",
            {
                "admission_number": "A-001", "first_name": "Grace", "last_name": "Auma",
                "academic_year": str(self.year.id), "class_level": str(self.p5.id),
            },
            format="json",
        )
        pupil_id = admit_response.data["id"]

        guardian_response = client.post(
            "/api/v1/guardians/",
            {"first_name": "Peter", "last_name": "Auma", "phone": "+256700000001"},
            format="json",
        )
        self.assertEqual(guardian_response.status_code, 201, guardian_response.content)
        guardian_id = guardian_response.data["id"]

        link_response = client.post(
            f"/api/v1/guardians/{guardian_id}/link-to-pupil/",
            {"pupil": pupil_id, "relationship_type": "father", "is_primary_contact": True},
            format="json",
        )
        self.assertEqual(link_response.status_code, 201, link_response.content)
        self.assertEqual(link_response.data["relationship_type"], "father")

    def test_teacher_cannot_admit_pupil_via_api(self):
        sync_db_session_tenant(str(self.school.id))
        UserAccount.objects.create_user(
            username_or_phone="teacher_a", password="StrongPass123!", school=self.school,
            role=UserAccount.Role.TEACHER,
        )
        sync_db_session_tenant(None)

        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/pupils/admit/",
            {
                "admission_number": "A-999", "first_name": "X", "last_name": "Y",
                "academic_year": str(self.year.id), "class_level": str(self.p5.id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
