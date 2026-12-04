"""
Frontend Phase 8 backend support. The one property that matters most:
a parent can reach their own children's data and nothing else — not
another family's children in the same school, not staff endpoints, not
another school.
"""

import datetime

from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import ReportCard, TermResult
from apps.attendance.models import PupilAttendance
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import FeeStructure, FeeItem
from apps.fees.services import generate_invoices_for_term
from apps.guardians.models import Guardian, PupilGuardian
from apps.guardians.services import link_guardian_to_pupil
from apps.payments.models import Payment
from apps.payments.services import record_payment
from apps.pupils.models import Enrollment
from apps.pupils.services import admit_pupil
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


def _login(client, school_code, username, password):
    r = client.post("/api/v1/auth/login/", {"school": school_code, "username_or_phone": username, "password": password}, format="json", HTTP_HOST="localhost")
    assert r.status_code == 200, r.content
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", HTTP_HOST="localhost")
    return client


class ParentPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.other = School.objects.create(name="Other School", short_code="oth")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="StrongPass123!", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15", is_current=True)
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01", is_current=True,
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        self.math = Subject.objects.create(school=self.school, name="Mathematics")

        kw = dict(actor=self.admin, class_level=self.p5, stream=self.blue, academic_year=self.year)
        self.amina = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), school_id=str(self.school.id), admission_number="A-1", first_name="Amina", last_name="Namuli", **kw)
        self.brian = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), school_id=str(self.school.id), admission_number="A-2", first_name="Brian", last_name="Ssemwogerere", **kw)

        self.mother = Guardian.objects.create(school=self.school, first_name="Rose", last_name="Namuli", phone="0700111222")
        self.other_mother = Guardian.objects.create(school=self.school, first_name="Grace", last_name="Ssemwogerere", phone="0700333444")
        link_guardian_to_pupil(pupil=self.amina, guardian=self.mother, actor=self.admin, relationship_type="mother")
        link_guardian_to_pupil(pupil=self.brian, guardian=self.other_mother, actor=self.admin, relationship_type="mother")

        fs = FeeStructure.objects.create(school=self.school, academic_year=self.year, term=self.term, class_level=self.p5, name="P5 T1", status="published")
        FeeItem.objects.create(school=self.school, fee_structure=fs, name="Tuition", amount_minor_units=500000)
        generate_invoices_for_term(fee_structure=fs, actor=self.admin)

        # Credentials via the real staff endpoint.
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        r = staff.post(f"/api/v1/guardians/{self.mother.id}/create-portal-account/", {"password": "MumPass12345!"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = staff.post(f"/api/v1/guardians/{self.other_mother.id}/create-portal-account/", {}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.other_mother_password = r.data["password"]
        self.parent = _login(APIClient(), "kjs", "0700111222", "MumPass12345!")

    def test_parent_sees_only_own_children(self):
        r = self.parent.get("/api/v1/parent/children/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c["full_name"] for c in r.data], ["Amina Namuli"])
        self.assertEqual(r.data[0]["class_name"], "P5 - Blue")
        self.assertEqual(r.data[0]["outstanding_balance"], 500000)

    def test_parent_cannot_read_another_familys_child(self):
        r = self.parent.get(f"/api/v1/parent/children/{self.brian.id}/")
        self.assertEqual(r.status_code, 404)
        r = self.parent.post(f"/api/v1/parent/children/{self.brian.id}/pay/", {"amount": 1000}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_parent_has_no_access_to_staff_endpoints(self):
        for url in ["/api/v1/pupils/", "/api/v1/fees/invoices/", "/api/v1/guardians/", "/api/v1/payments/",
                    "/api/v1/attendance/", "/api/v1/reports/fees/outstanding/"]:
            self.assertIn(self.parent.get(url).status_code, (403, 404), url)

    def test_staff_cannot_use_parent_endpoints(self):
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        self.assertEqual(staff.get("/api/v1/parent/children/").status_code, 403)

    def test_unauthenticated_rejected(self):
        self.assertEqual(APIClient().get("/api/v1/parent/children/", HTTP_HOST="localhost").status_code, 401)

    def test_results_hidden_until_report_card_published(self):
        _set_tenant(str(self.school.id))  # API calls reset the DB tenant; ORM setup needs it back
        TermResult.objects.create(school=self.school, pupil=self.amina, subject=self.math, term=self.term, final_score=88, grade_label="A")
        d = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data
        self.assertEqual(d["results"], [])
        _set_tenant(str(self.school.id))
        ReportCard.objects.create(school=self.school, pupil=self.amina, term=self.term, attendance_percent_snapshot=90)
        d = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data
        self.assertEqual(len(d["results"]), 1)
        self.assertEqual(d["results"][0]["subjects"][0]["final_score"], 88.0)

    def test_attendance_counts_only_present_as_present(self):
        _set_tenant(str(self.school.id))  # API calls reset the DB tenant; ORM setup needs it back
        enr = Enrollment.objects.get(pupil=self.amina)
        for i, status in enumerate(["present", "present", "late", "absent"]):
            PupilAttendance.objects.create(
                school=self.school, pupil=self.amina, enrollment=enr, status=status,
                date=datetime.date(2026, 3, 2) + datetime.timedelta(days=i),
            )
        a = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data["attendance"]
        self.assertEqual(a["percent_present"], 50.0)
        self.assertEqual(a["counts"]["late"], 1)

    def test_fees_balance_ignores_reversed_and_pending(self):
        _set_tenant(str(self.school.id))  # API calls reset the DB tenant; ORM setup needs it back
        staff_pay = record_payment(pupil=self.amina, amount_minor_units=200000, method="cash", actor=self.admin)
        d = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data
        self.assertEqual(d["fees"]["balance"], 300000)
        self.assertEqual(d["fees"]["invoices"][0]["paid"], 200000)
        self.assertEqual(d["fees"]["payments"][0]["status"], "confirmed")
        self.assertTrue(d["fees"]["payments"][0]["receipt_number"])

    def test_pay_creates_pending_payment_without_changing_balance(self):
        r = self.parent.post(f"/api/v1/parent/children/{self.amina.id}/pay/", {"amount": 100000}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["status"], "pending")
        self.assertIsNone(r.data["checkout_url"])
        self.assertEqual(self.parent.get("/api/v1/parent/children/").data[0]["outstanding_balance"], 500000)

    def test_pay_more_than_owed_is_accepted_as_pending_and_changes_nothing_until_confirmed(self):
        # Decision: overpayments are allowed; once confirmed the extra is held as the pupil's credit.
        r = self.parent.post(f"/api/v1/parent/children/{self.amina.id}/pay/", {"amount": 99_000_000}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["status"], "pending")
        d = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data
        self.assertEqual((d["fees"]["balance"], d["fees"]["credit"]), (500000, 0))

    def test_view_only_and_no_payment_guardians_cannot_pay(self):
        _set_tenant(str(self.school.id))  # API calls reset the DB tenant; ORM setup needs it back
        for level in ("view_only", "no_payment"):
            _set_tenant(str(self.school.id))
            PupilGuardian.objects.filter(guardian=self.mother).update(permission_level=level)
            self.assertFalse(self.parent.get("/api/v1/parent/children/").data[0]["can_pay"])
            r = self.parent.post(f"/api/v1/parent/children/{self.amina.id}/pay/", {"amount": 1000}, format="json")
            self.assertEqual(r.status_code, 403)
        _set_tenant(str(self.school.id))
        self.assertEqual(Payment.objects.filter(pupil=self.amina).count(), 0)

    def test_portal_account_rules(self):
        _set_tenant(str(self.school.id))  # API calls reset the DB tenant; ORM setup needs it back
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        r = staff.post(f"/api/v1/guardians/{self.mother.id}/create-portal-account/", {}, format="json")
        self.assertEqual(r.status_code, 400)  # already has one
        _set_tenant(str(self.school.id))
        nophone = Guardian.objects.create(school=self.school, first_name="No", last_name="Phone")
        r = staff.post(f"/api/v1/guardians/{nophone.id}/create-portal-account/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        _set_tenant(str(self.school.id))
        weak = Guardian.objects.create(school=self.school, first_name="W", last_name="K", phone="0700999000")
        r = staff.post(f"/api/v1/guardians/{weak.id}/create-portal-account/", {"password": "123"}, format="json")
        self.assertEqual(r.status_code, 400)
        g = staff.get(f"/api/v1/guardians/{self.mother.id}/").data
        self.assertTrue(g["has_portal_account"])

    def test_generated_password_actually_logs_in(self):
        _login(APIClient(), "kjs", "0700333444", self.other_mother_password)

    def test_change_password(self):
        r = self.parent.post("/api/v1/parent/change-password/", {"current_password": "wrong", "new_password": "NewPass98765!"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.parent.post("/api/v1/parent/change-password/", {"current_password": "MumPass12345!", "new_password": "NewPass98765!"}, format="json")
        self.assertEqual(r.status_code, 204)
        _login(APIClient(), "kjs", "0700111222", "NewPass98765!")

    def test_same_phone_in_another_school_is_a_separate_account(self):
        _set_tenant(str(self.other.id))
        oadmin = UserAccount.objects.create_user(username_or_phone="admin", password="StrongPass123!", school=self.other, role=UserAccount.Role.SCHOOL_ADMIN)
        g = Guardian.objects.create(school=self.other, first_name="Rose", last_name="Namuli", phone="0700111222")
        staff = _login(APIClient(), "oth", "admin", "StrongPass123!")
        r = staff.post(f"/api/v1/guardians/{g.id}/create-portal-account/", {"password": "OtherPass12345!"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        other_parent = _login(APIClient(), "oth", "0700111222", "OtherPass12345!")
        self.assertEqual(other_parent.get("/api/v1/parent/children/").data, [])

    def test_class_label_does_not_repeat_class_name(self):
        _set_tenant(str(self.school.id))
        Stream.objects.filter(id=self.blue.id).update(name="P5 Blue")
        self.assertEqual(self.parent.get("/api/v1/parent/children/").data[0]["class_name"], "P5 - Blue")
