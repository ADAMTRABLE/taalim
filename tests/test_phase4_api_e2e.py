from decimal import Decimal

from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import Assessment
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import GradingBand, GradingScale, School


class Phase4APITests(APITestCase):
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

        scale = GradingScale.objects.create(school=cls.school, name="Standard", is_default=True)
        GradingBand.objects.create(school=cls.school, grading_scale=scale, min_score=80, max_score=100, grade_label="A", points=1)
        GradingBand.objects.create(school=cls.school, grading_scale=scale, min_score=0, max_score=79, grade_label="B", points=2)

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

    def test_full_assessment_to_report_card_flow_via_api(self):
        admin_client = self._login("admin_a")

        assessment_response = admin_client.post(
            "/api/v1/assessments/",
            {
                "term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                "name": "Exam", "assessment_type": "exam", "max_score": 100, "weight_percent": 100,
            },
            format="json",
        )
        self.assertEqual(assessment_response.status_code, 201, assessment_response.content)
        assessment_id = assessment_response.data["id"]

        teacher_client = self._login("teacher_a")
        score_response = teacher_client.post(
            f"/api/v1/assessments/{assessment_id}/enter-score/",
            {"pupil": str(self.pupil.id), "score": "85"},
            format="json",
        )
        self.assertEqual(score_response.status_code, 200, score_response.content)

        compute_response = admin_client.post(
            "/api/v1/assessments/results/compute/",
            {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id)},
            format="json",
        )
        self.assertEqual(compute_response.status_code, 200, compute_response.content)
        self.assertEqual(compute_response.data[0]["final_score"], "85.00")
        self.assertEqual(compute_response.data[0]["grade_label"], "A")

        publish_response = admin_client.post(
            "/api/v1/assessments/report-cards/publish/",
            {"term": str(self.term.id), "class_level": str(self.p5.id)},
            format="json",
        )
        self.assertEqual(publish_response.status_code, 201, publish_response.content)
        self.assertEqual(publish_response.data[0]["version"], 1)

    def test_teacher_cannot_compute_or_publish_results(self):
        teacher_client = self._login("teacher_a")
        response = teacher_client.post(
            "/api/v1/assessments/results/compute/",
            {"term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

        response = teacher_client.post(
            "/api/v1/assessments/report-cards/publish/",
            {"term": str(self.term.id), "class_level": str(self.p5.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_timetable_clash_returns_friendly_400_via_api(self):
        from apps.academics_structure.models import Stream

        sync_db_session_tenant(str(self.school.id))
        stream = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="East")
        sync_db_session_tenant(None)

        admin_client = self._login("admin_a")
        first = admin_client.post(
            "/api/v1/timetable/",
            {
                "stream": str(stream.id), "subject": str(self.math.id), "staff": str(self.teacher_staff.id),
                "term": str(self.term.id), "day_of_week": 1, "period_number": 1,
                "start_time": "08:00", "end_time": "08:40",
            },
            format="json",
        )
        self.assertEqual(first.status_code, 201, first.content)

        clash = admin_client.post(
            "/api/v1/timetable/",
            {
                "stream": str(stream.id), "subject": str(self.math.id), "staff": str(self.teacher_staff.id),
                "term": str(self.term.id), "day_of_week": 1, "period_number": 1,
                "start_time": "09:00", "end_time": "09:40",
            },
            format="json",
        )
        self.assertEqual(clash.status_code, 400)

    # --- Findings from the React Phase-4 live run -------------------------

    def _make_assessment(self, client, max_score=50):
        response = client.post(
            "/api/v1/assessments/",
            {
                "term": str(self.term.id), "subject": str(self.math.id), "class_level": str(self.p5.id),
                "name": "Test", "assessment_type": "continuous", "max_score": max_score, "weight_percent": 40,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        return response.data["id"]

    def test_over_max_score_is_a_400_with_message_not_a_500(self):
        client = self._login("admin_a")
        assessment_id = self._make_assessment(client)
        response = client.post(
            f"/api/v1/assessments/{assessment_id}/enter-score/", {"pupil": str(self.pupil.id), "score": "77"}, format="json"
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("max_score", str(response.data))

    def test_scores_action_lists_entered_scores_and_filters_work(self):
        client = self._login("admin_a")
        assessment_id = self._make_assessment(client)
        client.post(f"/api/v1/assessments/{assessment_id}/enter-score/", {"pupil": str(self.pupil.id), "score": "42"}, format="json")
        scores = client.get(f"/api/v1/assessments/{assessment_id}/scores/")
        self.assertEqual(scores.status_code, 200)
        self.assertEqual([(str(s["pupil"]), s["score"]) for s in scores.data], [(str(self.pupil.id), "42.00")])
        filtered = client.get(f"/api/v1/assessments/?term={self.term.id}&subject={self.math.id}&class_level={self.p5.id}")
        self.assertEqual(len(filtered.data["results"]), 1)

    def test_timetable_teacher_clash_returns_friendly_message(self):
        from apps.academics_structure.models import Stream
        client = self._login("admin_a")
        sync_db_session_tenant(str(self.school.id))
        blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        red = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Red")
        sync_db_session_tenant(None)
        body = {
            "subject": str(self.math.id), "staff": str(self.teacher_staff.id), "term": str(self.term.id),
            "day_of_week": 1, "period_number": 1, "start_time": "08:00", "end_time": "08:40",
        }
        self.assertEqual(client.post("/api/v1/timetable/", {**body, "stream": str(blue.id)}, format="json").status_code, 201)
        clash = client.post("/api/v1/timetable/", {**body, "stream": str(red.id)}, format="json")
        self.assertEqual(clash.status_code, 400)
        self.assertIn("already scheduled", str(clash.data))
        stream_clash = client.post("/api/v1/timetable/", {**body, "stream": str(blue.id)}, format="json")
        self.assertIn("already has a class", str(stream_clash.data))
