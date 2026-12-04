"""
Frontend Phase 9 backend support: input validation that used to fall
through to "everyone in the school", delivery summaries for the staff
screens, and what a parent may read (notices, homework).
"""

import datetime

from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.communication.models import Announcement, Homework
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.guardians.models import Guardian
from apps.guardians.services import link_guardian_to_pupil
from apps.pupils.services import admit_pupil
from apps.tenancy.models import School
from tests.test_phase8_parent_portal import _login, _set_tenant

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


class MessagingUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="StrongPass123!", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-31", is_current=True)
        self.term = Term.objects.create(school=self.school, academic_year=self.year, name="Term 1", sequence=1,
                                        start_date=TODAY - 30 * DAY, end_date=TODAY + 30 * DAY, is_current=True)
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)
        self.p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        self.blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        self.red = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Red")
        self.math = Subject.objects.create(school=self.school, name="Mathematics")
        kw = dict(actor=self.admin, class_level=self.p5, academic_year=self.year)
        self.amina = admit_pupil(school_id=str(self.school.id), admission_number="A-1", first_name="Amina", last_name="N", stream=self.blue, **kw)
        self.brian = admit_pupil(school_id=str(self.school.id), admission_number="A-2", first_name="Brian", last_name="S", stream=self.red, **kw)
        self.mother = Guardian.objects.create(school=self.school, first_name="Rose", last_name="N", phone="0700111222")
        self.nophone = Guardian.objects.create(school=self.school, first_name="Sam", last_name="S")
        link_guardian_to_pupil(pupil=self.amina, guardian=self.mother, actor=self.admin, relationship_type="mother")
        link_guardian_to_pupil(pupil=self.brian, guardian=self.nophone, actor=self.admin, relationship_type="father")
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        self.assertEqual(staff.post(f"/api/v1/guardians/{self.mother.id}/create-portal-account/", {"password": "MumPass12345!"}, format="json").status_code, 201)
        self.parent = _login(APIClient(), "kjs", "0700111222", "MumPass12345!")
        self.staff = staff
        _set_tenant(str(self.school.id))

    # --- staff: validation ---------------------------------------------
    def test_class_message_without_a_class_is_rejected_not_sent_school_wide(self):
        r = self.staff.post("/api/v1/communication/messages/send/", {"body": "Hi", "audience_type": "class"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.staff.get("/api/v1/communication/messages/")
        self.assertEqual(r.data["results"], [])

    def test_individual_message_needs_a_pupil_and_body_cannot_be_blank(self):
        self.assertEqual(self.staff.post("/api/v1/communication/messages/send/", {"body": "Hi", "audience_type": "individual"}, format="json").status_code, 400)
        self.assertEqual(self.staff.post("/api/v1/communication/messages/send/", {"body": "   ", "audience_type": "school_wide"}, format="json").status_code, 400)

    def test_announcement_validation(self):
        base = {"title": "T", "body": "B", "publish_date": TODAY.isoformat()}
        self.assertEqual(self.staff.post("/api/v1/communication/announcements/", {**base, "audience_scope": "class"}, format="json").status_code, 400)
        r = self.staff.post("/api/v1/communication/announcements/", {**base, "audience_scope": "school", "expiry_date": (TODAY - DAY).isoformat()}, format="json")
        self.assertEqual(r.status_code, 400)

    # --- staff: summaries ----------------------------------------------
    def test_list_has_counts_and_detail_has_recipients(self):
        r = self.staff.post("/api/v1/communication/messages/send/", {"body": "Hello", "audience_type": "school_wide"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(len(r.data["recipients"]), 2)
        listing = self.staff.get("/api/v1/communication/messages/").data["results"][0]
        self.assertNotIn("recipients", listing)
        self.assertEqual(listing["recipient_count"], 2)
        self.assertEqual(listing["status_counts"]["queued"], 2)
        self.assertEqual(listing["without_phone"], 1)
        detail = self.staff.get(f"/api/v1/communication/messages/{listing['id']}/").data
        self.assertEqual(sorted(x["guardian_name"] for x in detail["recipients"]), ["Rose N", "Sam S"])

    def test_status_endpoint_says_sms_is_not_connected(self):
        self.assertFalse(self.staff.get("/api/v1/communication/status/").data["sms_configured"])

    # --- parent: notices & homework ------------------------------------
    def _notice(self, title, scope="school", level=None, publish=None, expiry=None):
        _set_tenant(str(self.school.id))
        Announcement.objects.create(school=self.school, title=title, body="b", audience_scope=scope, class_level=level,
                                    publish_date=publish or TODAY, expiry_date=expiry)

    def test_parent_notices_respect_class_dates_and_expiry(self):
        self._notice("Whole school")
        self._notice("For P5", "class", self.p5)
        self._notice("For P6", "class", self.p6)
        self._notice("Expired", expiry=TODAY - DAY)
        self._notice("Tomorrow", publish=TODAY + DAY)
        titles = {n["title"] for n in self.parent.get("/api/v1/parent/notices/").data}
        self.assertEqual(titles, {"Whole school", "For P5"})

    def test_parent_homework_matches_the_childs_stream_only(self):
        _set_tenant(str(self.school.id))
        mk = lambda title, stream=None, level=None, due=TODAY + DAY: Homework.objects.create(
            school=self.school, subject=self.math, term=self.term, title=title, due_date=due, stream=stream, class_level=level)
        mk("Blue sums", stream=self.blue)
        mk("Red sums", stream=self.red)
        mk("Whole P5", level=self.p5)
        mk("Old", stream=self.blue, due=TODAY - 30 * DAY)
        titles = [h["title"] for h in self.parent.get(f"/api/v1/parent/children/{self.amina.id}/homework/").data]
        self.assertEqual(sorted(titles), ["Blue sums", "Whole P5"])
        self.assertEqual(self.parent.get(f"/api/v1/parent/children/{self.brian.id}/homework/").status_code, 404)

    def test_roles_are_kept_apart(self):
        self.assertEqual(self.staff.get("/api/v1/parent/notices/").status_code, 403)
        for url in ("/api/v1/communication/messages/", "/api/v1/communication/announcements/", "/api/v1/communication/status/"):
            self.assertEqual(self.parent.get(url).status_code, 403, url)
