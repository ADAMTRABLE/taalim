from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import FeeStructure
from apps.pupils.services import admit_pupil
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


class Phase6APITests(APITestCase):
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
        cls.year = AcademicYear.objects.create(school=cls.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        cls.term = Term.objects.create(
            school=cls.school, academic_year=cls.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        cls.pupil = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), 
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

    def test_full_fee_and_cash_payment_flow_via_api(self):
        admin_client = self._login("admin_a")

        fs_response = admin_client.post(
            "/api/v1/fees/fee-structures/",
            {"academic_year": str(self.year.id), "term": str(self.term.id), "class_level": str(self.p5.id), "name": "P5 Fees"},
            format="json",
        )
        self.assertEqual(fs_response.status_code, 201, fs_response.content)
        fs_id = fs_response.data["id"]

        from apps.fees.models import FeeStructure
        set_current_school_id(str(self.school.id))
        sync_db_session_tenant(str(self.school.id))
        fs = FeeStructure.objects.get(id=fs_id)
        fs.items.create(school=self.school, name="Tuition", amount_minor_units=200_000)
        set_current_school_id(None)
        sync_db_session_tenant(None)

        publish_response = admin_client.post(f"/api/v1/fees/fee-structures/{fs_id}/publish/")
        self.assertEqual(publish_response.status_code, 200, publish_response.content)

        generate_response = admin_client.post(f"/api/v1/fees/fee-structures/{fs_id}/generate-invoices/")
        self.assertEqual(generate_response.status_code, 201, generate_response.content)
        self.assertEqual(len(generate_response.data), 1)

        bursar_client = self._login("bursar_a")
        pay_response = bursar_client.post(
            "/api/v1/payments/record/",
            {"pupil": str(self.pupil.id), "amount_minor_units": 200_000, "method": "cash"},
            format="json",
        )
        self.assertEqual(pay_response.status_code, 201, pay_response.content)
        self.assertEqual(pay_response.data["status"], "confirmed")
        self.assertIsNotNone(pay_response.data["receipt"])

    def test_teacher_cannot_record_payment_via_api(self):
        sync_db_session_tenant(str(self.school.id))
        UserAccount.objects.create_user(
            username_or_phone="teacher_a", password="StrongPass123!", school=self.school, role=UserAccount.Role.TEACHER,
        )
        sync_db_session_tenant(None)

        client = self._login("teacher_a")
        response = client.post(
            "/api/v1/payments/record/",
            {"pupil": str(self.pupil.id), "amount_minor_units": 100_000, "method": "cash"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_mobile_money_webhook_confirms_payment_via_public_endpoint(self):
        admin_client = self._login("admin_a")
        fs_response = admin_client.post(
            "/api/v1/fees/fee-structures/",
            {"academic_year": str(self.year.id), "term": str(self.term.id), "class_level": str(self.p5.id), "name": "P5 Fees"},
            format="json",
        )
        fs_id = fs_response.data["id"]
        set_current_school_id(str(self.school.id))
        sync_db_session_tenant(str(self.school.id))
        fs = FeeStructure.objects.get(id=fs_id)
        fs.items.create(school=self.school, name="Tuition", amount_minor_units=200_000)
        set_current_school_id(None)
        sync_db_session_tenant(None)
        admin_client.post(f"/api/v1/fees/fee-structures/{fs_id}/publish/")
        admin_client.post(f"/api/v1/fees/fee-structures/{fs_id}/generate-invoices/")

        initiate_response = admin_client.post(
            "/api/v1/payments/initiate-mobile-money/",
            {"pupil": str(self.pupil.id), "amount_minor_units": 200_000},
            format="json",
        )
        self.assertEqual(initiate_response.status_code, 201, initiate_response.content)
        provider_reference = initiate_response.data["provider_reference"]

        # Webhook call — deliberately NO auth header, since the whole
        # point is this endpoint isn't JWT-authenticated.
        webhook_client = APIClient()
        webhook_response = webhook_client.post(
            "/api/v1/payments/webhooks/mobile-money/kjs/",
            {"provider_reference": provider_reference},
            format="json",
        )
        self.assertEqual(webhook_response.status_code, 200)

        detail_response = admin_client.get(f"/api/v1/payments/{initiate_response.data['id']}/")
        self.assertEqual(detail_response.data["status"], "confirmed")

    def test_webhook_for_unknown_school_code_is_still_a_safe_200(self):
        webhook_client = APIClient()
        response = webhook_client.post(
            "/api/v1/payments/webhooks/mobile-money/nonexistent-school/",
            {"provider_reference": "whatever"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
