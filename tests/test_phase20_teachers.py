"""Phase 20 (Step 2): teacher bio data, assignment rules, matrix, copy, workload, own classes."""
from rest_framework.test import APIClient

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.core.models import AuditLog
from apps.staff.models import Staff, TeacherAssignment
from tests import test_phase8_parent_portal as P8
from tests.test_phase8_parent_portal import _login, _set_tenant


class TeacherTests(P8.ParentPortalTests.__mro__[1]):
    setUpTestData = classmethod(P8.ParentPortalTests.setUpTestData.__func__)

    def setUp(self):
        P8.ParentPortalTests.setUp(self)
        _set_tenant(str(self.school.id))
        self.eng = Subject.objects.create(school=self.school, name="English")
        self.sci = Subject.objects.create(school=self.school, name="Science")
        self.admin_c = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        self.t1 = self._staff("T-1", "tone", "Tom", "One", "teacher")
        self.t2 = self._staff("T-2", "ttwo", "Tina", "Two", "teacher")
        self.bursar = self._staff("B-1", "burs", "Bea", "Bursar", "bursar")
        self.t1_c = _login(APIClient(), "kjs", "tone", "StrongPass123!")
        _set_tenant(str(self.school.id))

    def _staff(self, no, user, first, last, role):
        r = self.admin_c.post("/api/v1/staff/", {"username_or_phone": user, "password": "StrongPass123!", "role": role,
                                                 "staff_number": no, "first_name": first, "last_name": last}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        _set_tenant(str(self.school.id))
        return Staff.objects.get(staff_number=no)

    def _assign(self, staff, subject, **kw):
        body = {"staff": str(staff.id), "subject": str(subject.id), "term": str(self.term.id), **kw}
        r = self.admin_c.post("/api/v1/staff/teacher-assignments/", body, format="json")
        _set_tenant(str(self.school.id))
        return r

    # ---- bio data ----
    def test_bio_data_saved_audited_and_sensitive_fields_hidden(self):
        r = self.admin_c.patch(f"/api/v1/staff/{self.t1.id}/", {"gender": "M", "qualification": "degree", "specialisation": "Maths",
                               "national_id": "CM123456", "emergency_contact_phone": "0700000001"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["national_id"], "CM123456")
        _set_tenant(str(self.school.id))
        log = AuditLog.objects.filter(table_name="staff", record_id=str(self.t1.id), action="update").latest("occurred_at")
        self.assertNotIn("CM123456", str(log.new_value))  # never copied into the audit log
        self.assertEqual(log.new_value["specialisation"], "Maths")
        # another teacher cannot read the staff list; the head teacher can, but see-through only for privileged roles
        me = self.t1_c.get("/api/v1/staff/me/")
        self.assertEqual(me.data["national_id"], "CM123456")
        self.assertEqual(self.t1_c.get("/api/v1/staff/").status_code, 403)

    def test_self_service_limits_and_duplicate_staff_number(self):
        r = self.t1_c.patch("/api/v1/staff/me/", {"phone": "0711", "address": "Ntinda", "job_title": "Boss", "staff_number": "X"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["phone"], r.data["address"], r.data["job_title"], r.data["staff_number"]), ("0711", "Ntinda", "", "T-1"))
        d = self.admin_c.patch(f"/api/v1/staff/{self.t1.id}/", {"staff_number": "T-2"}, format="json")
        self.assertEqual(d.status_code, 400)

    # ---- assignment rules ----
    def test_assign_and_conflicts(self):
        s = {"stream": str(self.blue.id)}
        self.assertEqual(self._assign(self.t1, self.math, **s).status_code, 201)
        dup = self._assign(self.t1, self.math, **s)
        self.assertEqual(dup.status_code, 400); self.assertIn("already assigned", str(dup.data))
        other = self._assign(self.t2, self.math, **s)
        self.assertEqual(other.status_code, 400); self.assertIn("Tom One", str(other.data))
        overlap = self._assign(self.t2, self.math, class_level=str(self.p5.id))  # class-level overlaps stream
        self.assertEqual(overlap.status_code, 400)
        self.assertEqual(self._assign(self.bursar, self.eng, **s).status_code, 400)  # not a teaching role
        both = self._assign(self.t2, self.eng, stream=str(self.blue.id), class_level=str(self.p5.id))
        self.assertEqual(both.status_code, 400)

    def test_one_class_teacher_per_class_and_inactive_staff(self):
        s = {"stream": str(self.blue.id)}
        self.assertEqual(self._assign(self.t1, self.math, is_class_teacher=True, **s).status_code, 201)
        r = self._assign(self.t2, self.eng, is_class_teacher=True, **s)
        self.assertEqual(r.status_code, 400); self.assertIn("class teacher", str(r.data))
        self.assertEqual(self._assign(self.t2, self.eng, **s).status_code, 201)
        self.t2.employment_status = "on_leave"; self.t2.save()
        self.assertEqual(self._assign(self.t2, self.sci, **s).status_code, 400)

    def test_subject_must_be_offered_when_a_curriculum_is_declared(self):
        ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=self.math, academic_year=self.year)
        r = self._assign(self.t1, self.eng, stream=str(self.blue.id))
        self.assertEqual(r.status_code, 400); self.assertIn("not offered", str(r.data))
        self.assertEqual(self._assign(self.t1, self.math, stream=str(self.blue.id)).status_code, 201)

    def test_edit_and_delete_are_audited(self):
        a = self._assign(self.t1, self.math, stream=str(self.blue.id)).data["id"]
        r = self.admin_c.patch(f"/api/v1/staff/teacher-assignments/{a}/", {"staff": str(self.t2.id)}, format="json")
        self.assertEqual(r.status_code, 200, r.content); self.assertEqual(r.data["staff_name"], "Tina Two")
        self.assertEqual(self.admin_c.delete(f"/api/v1/staff/teacher-assignments/{a}/").status_code, 204)
        _set_tenant(str(self.school.id))
        self.assertEqual(list(AuditLog.objects.filter(table_name="teacher_assignment").order_by("occurred_at").values_list("action", flat=True)),
                         ["create", "update", "delete"])

    def test_teacher_cannot_change_assignments(self):
        body = {"staff": str(self.t1.id), "subject": str(self.math.id), "term": str(self.term.id), "stream": str(self.blue.id)}
        self.assertEqual(self.t1_c.post("/api/v1/staff/teacher-assignments/", body, format="json").status_code, 403)

    # ---- matrix, workload, mine, copy ----
    def test_matrix_shows_gaps_and_class_teacher(self):
        s = {"stream": str(self.blue.id)}
        self._assign(self.t1, self.math, is_class_teacher=True, **s)
        self._assign(self.t2, self.eng, **s)
        Subject.objects.filter(name="Science")  # science is a subject nobody teaches yet
        ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=self.sci, academic_year=self.year)
        ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=self.math, academic_year=self.year)
        ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=self.eng, academic_year=self.year)
        m = self.admin_c.get("/api/v1/staff/teacher-assignments/matrix/", {"term": str(self.term.id)}).data
        row = m["rows"][0]
        self.assertEqual(row["label"], "P5 - Blue"); self.assertEqual(row["class_teacher"], "Tom One")
        self.assertEqual(row["gaps"], 1); self.assertEqual(m["total_gaps"], 1)
        self.assertEqual(row["cells"][str(self.sci.id)], None)
        self.assertEqual(row["cells"][str(self.math.id)]["staff_name"], "Tom One")

    def test_workload_and_mine(self):
        self._assign(self.t1, self.math, stream=str(self.blue.id), is_class_teacher=True)
        self._assign(self.t1, self.eng, stream=str(self.blue.id))
        w = {x["staff_name"]: x for x in self.admin_c.get("/api/v1/staff/teacher-assignments/workload/").data}
        self.assertEqual((w["Tom One"]["subjects"], w["Tom One"]["classes"], w["Tom One"]["pupils"]), (2, 1, 2))
        self.assertEqual(w["Tina Two"]["assignments"], [])  # idle teacher is listed
        self.assertNotIn("Bea Bursar", w)
        mine = self.t1_c.get("/api/v1/staff/teacher-assignments/mine/").data
        self.assertEqual((mine["subjects"], mine["class_teacher_of"]), (2, ["P5 - Blue"]))
        self.assertEqual(self.t1_c.get("/api/v1/staff/teacher-assignments/workload/").status_code, 403)

    def test_copy_forward_reports_skips(self):
        self._assign(self.t1, self.math, stream=str(self.blue.id))
        self._assign(self.t2, self.eng, stream=str(self.blue.id))
        t2 = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-09-01")
        self.t2.employment_status = "terminated"; self.t2.save()
        r = self.admin_c.post("/api/v1/staff/teacher-assignments/copy/", {"from_term": str(self.term.id), "to_term": str(t2.id)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["copied"], 1); self.assertIn("not an active", r.data["skipped"][0])
        again = self.admin_c.post("/api/v1/staff/teacher-assignments/copy/", {"from_term": str(self.term.id), "to_term": str(t2.id)}, format="json")
        self.assertEqual(again.data["copied"], 0)  # idempotent: second run copies nothing
        same = self.admin_c.post("/api/v1/staff/teacher-assignments/copy/", {"from_term": str(self.term.id), "to_term": str(self.term.id)}, format="json")
        self.assertEqual(same.status_code, 400)

    def test_leaving_the_school_disables_login_and_return_restores_it(self):
        r = self.admin_c.patch(f"/api/v1/staff/{self.t2.id}/", {"employment_status": "terminated"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        denied = APIClient().post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "ttwo", "password": "StrongPass123!"}, format="json", HTTP_HOST="localhost")
        self.assertNotEqual(denied.status_code, 200)
        self.admin_c.patch(f"/api/v1/staff/{self.t2.id}/", {"employment_status": "active"}, format="json")
        ok = APIClient().post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "ttwo", "password": "StrongPass123!"}, format="json", HTTP_HOST="localhost")
        self.assertEqual(ok.status_code, 200)
