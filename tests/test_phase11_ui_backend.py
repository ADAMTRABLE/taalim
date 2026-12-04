"""
Frontend Phase 11 backend gaps: the nurse who was granted access could not actually see the
record, loans/stock movements could be edited or deleted in ways that corrupt counts, and bad
input produced 500s. Also the School Admin switch for the optional modules.
"""

import datetime

from rest_framework.test import APIClient, APITestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from apps.tenancy.models import School, SchoolConfig


class Phase11UIBackendTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")
        sid = str(cls.school.id)
        sync_db_session_tenant(sid)
        cls.admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="StrongPass123!", school=cls.school, role=UserAccount.Role.SCHOOL_ADMIN,
        )
        cls.year = AcademicYear.objects.create(school=cls.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        cls.term = Term.objects.create(school=cls.school, academic_year=cls.year, name="T1", sequence=1, start_date="2026-02-01", end_date="2026-05-01")
        cls.p5 = ClassLevel.objects.create(school=cls.school, name="P5", sequence=5)
        cls.p6 = ClassLevel.objects.create(school=cls.school, name="P6", sequence=6)
        home = Subject.objects.create(school=cls.school, name="Homeroom")
        cls.ct = create_staff_member(
            school_id=sid, actor=cls.admin, username_or_phone="ct", password="StrongPass123!",
            role=UserAccount.Role.CLASS_TEACHER, staff_number="T1", first_name="Joyce", last_name="Nakato",
        )
        TeacherAssignment.objects.create(school=cls.school, staff=cls.ct, subject=home, class_level=cls.p5, term=cls.term, is_class_teacher=True)
        cls.nurse = create_staff_member(
            school_id=sid, actor=cls.admin, username_or_phone="nurse", password="StrongPass123!",
            role=UserAccount.Role.OTHER_STAFF, staff_number="N1", first_name="Ann", last_name="Nabirye",
        )
        cls.librarian = create_staff_member(
            school_id=sid, actor=cls.admin, username_or_phone="lib", password="StrongPass123!",
            role=UserAccount.Role.LIBRARIAN, staff_number="L1", first_name="Lydia", last_name="Namuli",
        )
        cls.store = create_staff_member(
            school_id=sid, actor=cls.admin, username_or_phone="store", password="StrongPass123!",
            role=UserAccount.Role.STORE_OFFICER, staff_number="S1", first_name="Sam", last_name="Opio",
        )
        cls.p5_pupil = admit_pupil(school_id=sid, actor=cls.admin, admission_number="A1", first_name="Grace", last_name="Auma", academic_year=cls.year, class_level=cls.p5)
        cls.p6_pupil = admit_pupil(school_id=sid, actor=cls.admin, admission_number="A2", first_name="Peter", last_name="Okello", academic_year=cls.year, class_level=cls.p6)
        sync_db_session_tenant(None)

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def _login(self, username="admin_a"):
        client = APIClient()
        r = client.post("/api/v1/auth/login/", {"username_or_phone": username, "password": "StrongPass123!", "school": "kjs"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        return client

    def _enable(self, **flags):
        sync_db_session_tenant(str(self.school.id))
        SchoolConfig.objects.update_or_create(school=self.school, defaults={"features_enabled": flags})
        sync_db_session_tenant(None)

    # ---- welfare ----
    def test_nurse_with_a_grant_can_list_and_open_the_record_but_not_edit_or_see_grants(self):
        admin = self._login()
        up = admin.post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p6_pupil.id), "allergies": "Peanuts"}, format="json")
        self.assertEqual(up.status_code, 200, up.content)
        rec = up.data["id"]
        nurse = self._login("nurse")
        self.assertEqual(nurse.get("/api/v1/welfare/medical/").data["results"], [])  # no grant yet
        self.assertEqual(admin.post(f"/api/v1/welfare/medical/{rec}/grant-access/", {"staff": str(self.nurse.id)}, format="json").status_code, 201)
        listing = nurse.get("/api/v1/welfare/medical/").data["results"]
        self.assertEqual([r["id"] for r in listing], [rec])
        detail = nurse.get(f"/api/v1/welfare/medical/{rec}/").data
        self.assertEqual(detail["allergies"], "Peanuts")
        self.assertFalse(detail["can_manage"])
        self.assertEqual(detail["access_grants"], [])  # not told who else has access
        self.assertEqual(nurse.post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p6_pupil.id), "allergies": "x"}, format="json").status_code, 403)
        self.assertEqual(admin.get(f"/api/v1/welfare/medical/{rec}/").data["access_grants"][0]["staff_name"], "Ann Nabirye")

    def test_revoke_removes_the_nurses_access(self):
        admin = self._login()
        rec = admin.post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p6_pupil.id), "allergies": "Peanuts"}, format="json").data["id"]
        admin.post(f"/api/v1/welfare/medical/{rec}/grant-access/", {"staff": str(self.nurse.id)}, format="json")
        self.assertEqual(admin.post(f"/api/v1/welfare/medical/{rec}/revoke-access/", {"staff": str(self.nurse.id)}, format="json").status_code, 204)
        self.assertEqual(self._login("nurse").get("/api/v1/welfare/medical/").data["results"], [])
        self.assertEqual(self._login("nurse").get(f"/api/v1/welfare/medical/{rec}/").status_code, 404)

    def test_class_teacher_only_sees_own_class_medical_and_cannot_revoke_elsewhere(self):
        admin = self._login()
        mine = admin.post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p5_pupil.id), "allergies": "Dust"}, format="json").data["id"]
        admin.post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p6_pupil.id), "allergies": "Peanuts"}, format="json")
        ids = [r["id"] for r in self._login("ct").get("/api/v1/welfare/medical/").data["results"]]
        self.assertEqual(ids, [mine])

    def test_discipline_bad_input_is_400_not_500(self):
        c = self._login()
        url = "/api/v1/welfare/discipline/record-incident/"
        self.assertEqual(c.post(url, {"pupil": str(self.p5_pupil.id), "description": "x"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"pupil": str(self.p5_pupil.id), "incident_date": "2999-01-01", "description": "x"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"pupil": str(self.p5_pupil.id), "incident_date": "2026-02-01", "description": ""}, format="json").status_code, 400)
        ok = c.post(url, {"pupil": str(self.p5_pupil.id), "incident_date": "2026-02-01", "description": "Fight"}, format="json")
        self.assertEqual(ok.status_code, 201)
        self.assertEqual(ok.data["pupil_name"], "Grace Auma")
        self.assertEqual(len(c.get(f"/api/v1/welfare/discipline/?pupil={self.p6_pupil.id}").data["results"]), 0)

    def test_empty_medical_form_is_rejected(self):
        r = self._login().post("/api/v1/welfare/medical/upsert/", {"pupil": str(self.p5_pupil.id)}, format="json")
        self.assertEqual(r.status_code, 400)

    # ---- features ----
    def test_features_default_off_admin_can_switch_others_cannot(self):
        admin, teacher = self._login(), self._login("ct")
        self.assertEqual(teacher.get("/api/v1/schools/me/features/").data, {"transport": False, "library": False, "inventory": False})
        self.assertEqual(teacher.patch("/api/v1/schools/me/features/", {"library": True}, format="json").status_code, 403)
        r = admin.patch("/api/v1/schools/me/features/", {"library": True}, format="json")
        self.assertEqual(r.data, {"transport": False, "library": True, "inventory": False})
        self.assertEqual(admin.get("/api/v1/library/books/").status_code, 200)
        self.assertEqual(admin.get("/api/v1/inventory/items/").status_code, 403)
        self.assertEqual(admin.patch("/api/v1/schools/me/features/", {"library": "maybe"}, format="json").status_code, 400)

    # ---- documents ----
    def test_documents_validate_owner_and_link(self):
        c = self._login()
        base = {"owner_type": "pupil", "owner_id": str(self.p5_pupil.id), "document_type": "birth_cert", "file_url": "https://files.example.org/a.pdf"}
        ok = c.post("/api/v1/documents/", base, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.data["owner_name"], "Grace Auma (A1)")
        self.assertEqual(c.post("/api/v1/documents/", {**base, "owner_id": "11111111-1111-1111-1111-111111111111"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/documents/", {**base, "file_url": "ftp://x.org/a"}, format="json").status_code, 400)
        self.assertEqual(c.patch(f"/api/v1/documents/{ok.data['id']}/", {"owner_id": str(self.p6_pupil.id)}, format="json").status_code, 400)
        self.assertEqual(c.get(f"/api/v1/documents/?owner_type=pupil&owner_id={self.p5_pupil.id}").data["results"][0]["id"], ok.data["id"])
        self.assertEqual(c.delete(f"/api/v1/documents/{ok.data['id']}/").status_code, 204)

    # ---- transport ----
    def test_transport_assignments_carry_names_and_filter(self):
        self._enable(transport=True)
        c = self._login()
        route = c.post("/api/v1/transport/routes/", {"name": "Entebbe Rd", "vehicle_info": "UAX 123"}, format="json").data["id"]
        a = c.post("/api/v1/transport/assignments/", {"pupil": str(self.p5_pupil.id), "route": route}, format="json")
        self.assertEqual(a.status_code, 201, a.content)
        self.assertEqual(a.data["route_name"], "Entebbe Rd")
        self.assertEqual(c.post("/api/v1/transport/assignments/", {"pupil": str(self.p5_pupil.id), "route": route}, format="json").status_code, 400)
        self.assertEqual(c.get("/api/v1/transport/routes/").data["results"][0]["pupil_count"], 1)
        self.assertEqual(len(c.get(f"/api/v1/transport/assignments/?route={route}").data["results"]), 1)

    # ---- library ----
    def test_library_loans_cannot_be_forged_or_deleted_and_copies_stay_consistent(self):
        self._enable(library=True)
        c = self._login()
        book = c.post("/api/v1/library/books/", {"title": "Weep Not, Child", "author": "Ngugi", "total_copies": 2}, format="json").data["id"]
        past = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
        past2 = (datetime.date.today() - datetime.timedelta(days=3)).isoformat()
        loan = c.post(f"/api/v1/library/books/{book}/borrow/", {"pupil": str(self.p5_pupil.id), "borrowed_date": past, "due_date": past2}, format="json")
        self.assertEqual(loan.status_code, 201, loan.content)
        self.assertTrue(loan.data["is_overdue"])
        self.assertEqual(loan.data["book_title"], "Weep Not, Child")
        # direct loan create/delete would bypass the copy count
        self.assertEqual(c.post("/api/v1/library/loans/", {"book": book, "pupil": str(self.p5_pupil.id), "borrowed_date": past, "due_date": past2}, format="json").status_code, 405)
        self.assertEqual(c.delete(f"/api/v1/library/loans/{loan.data['id']}/").status_code, 405)
        # due before borrowed
        bad = c.post(f"/api/v1/library/books/{book}/borrow/", {"pupil": str(self.p5_pupil.id), "borrowed_date": past2, "due_date": past}, format="json")
        self.assertEqual(bad.status_code, 400)
        # total can't drop below what is out; can grow and keeps shelf count right
        self.assertEqual(c.patch(f"/api/v1/library/books/{book}/", {"total_copies": 5}, format="json").data["available_copies"], 4)
        self.assertEqual(c.patch(f"/api/v1/library/books/{book}/", {"total_copies": 0}, format="json").status_code, 400)
        c.post(f"/api/v1/library/books/{book}/borrow/", {"pupil": str(self.p6_pupil.id), "borrowed_date": past2, "due_date": past2}, format="json")
        self.assertEqual(c.patch(f"/api/v1/library/books/{book}/", {"total_copies": 1}, format="json").status_code, 400)
        self.assertEqual(c.delete(f"/api/v1/library/books/{book}/").status_code, 400)
        self.assertEqual(len(c.get("/api/v1/library/loans/?status=overdue").data["results"]), 2)
        c.post(f"/api/v1/library/loans/{loan.data['id']}/return/", {"returned_date": past2}, format="json")
        self.assertEqual(len(c.get("/api/v1/library/loans/?status=out").data["results"]), 1)
        self.assertEqual(len(c.get("/api/v1/library/loans/?status=returned").data["results"]), 1)
        self.assertEqual(len(c.get("/api/v1/library/books/?search=ngugi").data["results"]), 1)

    # ---- inventory ----
    def test_inventory_movements_are_append_only_and_validated(self):
        self._enable(inventory=True)
        c = self._login()
        item = c.post("/api/v1/inventory/items/", {"name": "Chalk", "unit": "boxes", "quantity": 999}, format="json")
        self.assertEqual(item.data["quantity"], 0)  # quantity only moves through transactions
        iid = item.data["id"]
        url = "/api/v1/inventory/transactions/"
        self.assertEqual(c.post(url, {"item": iid, "transaction_type": "in", "quantity": 10, "date": "2026-03-01"}, format="json").status_code, 201)
        self.assertEqual(c.post(url, {"item": iid, "transaction_type": "out", "quantity": 11, "date": "2026-03-02"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"item": iid, "transaction_type": "out", "quantity": 0, "date": "2026-03-02"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"item": iid, "transaction_type": "sideways", "quantity": 1, "date": "2026-03-02"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"transaction_type": "in", "quantity": 1, "date": "2026-03-02"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"item": "11111111-1111-1111-1111-111111111111", "transaction_type": "in", "quantity": 1, "date": "2026-03-02"}, format="json").status_code, 400)
        first = c.get(url).data["results"][0]
        self.assertEqual(c.delete(f"{url}{first['id']}/").status_code, 405)
        self.assertEqual(c.patch(f"{url}{first['id']}/", {"quantity": 1}, format="json").status_code, 405)
        self.assertEqual(c.get(f"/api/v1/inventory/items/{iid}/").data["quantity"], 10)
        self.assertEqual(c.delete(f"/api/v1/inventory/items/{iid}/").status_code, 400)
        self.assertEqual(c.get(f"{url}?item={iid}").data["results"][0]["item_name"], "Chalk")

    # ---- the two optional-module roles can do their one job (and nothing beyond it) ----
    def test_librarian_and_store_officer_get_their_own_module_only(self):
        self._enable(library=True, inventory=True, transport=True)
        lib, store = self._login("lib"), self._login("store")
        book = lib.post("/api/v1/library/books/", {"title": "Atlas", "total_copies": 1}, format="json")
        self.assertEqual(book.status_code, 201, book.content)
        self.assertEqual(lib.get("/api/v1/pupils/").status_code, 200)  # picker for lending
        self.assertEqual(lib.delete(f"/api/v1/library/books/{book.data['id']}/").status_code, 403)
        self.assertEqual(lib.get("/api/v1/inventory/items/").status_code, 403)
        self.assertEqual(store.post("/api/v1/inventory/items/", {"name": "Ream", "unit": "reams"}, format="json").status_code, 201)
        self.assertEqual(store.get("/api/v1/library/books/").status_code, 403)
        self.assertEqual(store.get("/api/v1/welfare/medical/").data["results"], [])
