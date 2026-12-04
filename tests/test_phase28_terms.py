"""Phase 28: term/year/class validation, closing a term, the marks lock and re-mark requests."""
import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.academics_structure.services import close_term, reopen_term, set_current_term
from apps.assessments import remark_requests as rr
from apps.assessments.models import Assessment, AssessmentScore, ExamSession
from apps.assessments.services import advance_session, enter_scores
from tests import test_phase16_exam_engine as E16
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase, _set_tenant

D = lambda v: v if isinstance(v, datetime.date) else datetime.date.fromisoformat(str(v))
ExamEngineTests = E16.ExamEngineTests


class TermRulesTests(AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.admin.set_password("StrongPass123!"); self.admin.save()

    def api(self):
        from tests.test_phase8_parent_portal import _login
        c = _login(APIClient(), "kjs", self.admin.username_or_phone, "StrongPass123!")
        _set_tenant(str(self.school.id))
        return c

    def post_term(self, c, **kw):
        body = dict(academic_year=str(self.year.id), name="T", sequence=9, start_date="2026-05-01", end_date="2026-06-01"); body.update(kw)
        r = c.post("/api/v1/academics/terms/", body, format="json"); _set_tenant(str(self.school.id)); return r

    def test_term_dates_must_be_sane(self):
        c = self.api()
        y = self.year
        ys, ye = D(y.start_date), D(y.end_date)
        mid = ys + datetime.timedelta(days=30)
        self.assertEqual(self.post_term(c, start_date=str(mid), end_date=str(mid - datetime.timedelta(days=5))).status_code, 400)  # ends first
        self.assertEqual(self.post_term(c, start_date=str(ys - datetime.timedelta(days=20)), end_date=str(ys + datetime.timedelta(days=3))).status_code, 400)  # before the year
        self.assertEqual(self.post_term(c, start_date=str(ye - datetime.timedelta(days=3)), end_date=str(ye + datetime.timedelta(days=30))).status_code, 400)  # after the year

    def test_term_numbers_are_unique_and_follow_the_calendar(self):
        c = self.api()
        t1 = self.term
        later = D(t1.end_date) + datetime.timedelta(days=10)
        r = self.post_term(c, sequence=t1.sequence, start_date=str(later), end_date=str(later + datetime.timedelta(days=20)))
        self.assertEqual(r.status_code, 400); self.assertIn("already a term number", str(r.data))
        # a higher number placed before term 1 in time
        early = D(t1.start_date) - datetime.timedelta(days=1)
        r = self.post_term(c, sequence=t1.sequence + 1, start_date=str(early - datetime.timedelta(days=5)), end_date=str(early))
        self.assertEqual(r.status_code, 400)

    def test_class_level_numbers_and_names_are_unique(self):
        c = self.api()
        have = ClassLevel.objects.filter(school=self.school).first()
        _set_tenant(str(self.school.id))
        r = c.post("/api/v1/academics/class-levels/", {"name": "PX", "sequence": have.sequence, "curriculum_mode": "subject_based"}, format="json")
        self.assertEqual(r.status_code, 400); self.assertIn("order number", str(r.data))
        _set_tenant(str(self.school.id))
        r = c.post("/api/v1/academics/class-levels/", {"name": have.name.lower(), "sequence": 99, "curriculum_mode": "subject_based"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_academic_year_must_end_after_start_and_not_overlap(self):
        c = self.api()
        r = c.post("/api/v1/academics/academic-years/", {"name": "2099", "start_date": "2099-05-01", "end_date": "2099-04-01"}, format="json")
        self.assertEqual(r.status_code, 400)
        _set_tenant(str(self.school.id))
        r = c.post("/api/v1/academics/academic-years/", {"name": "dup", "start_date": str(self.year.start_date), "end_date": str(self.year.end_date)}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_close_reopen_and_current(self):
        c = self.api()
        set_current_term(self.term)
        r = c.post(f"/api/v1/academics/terms/{self.term.id}/close/"); _set_tenant(str(self.school.id))
        self.assertEqual(r.status_code, 200); self.assertEqual(r.data["status"], "closed"); self.assertFalse(r.data["is_current"])
        r = c.post(f"/api/v1/academics/terms/{self.term.id}/set-current/"); _set_tenant(str(self.school.id))
        self.assertEqual(r.status_code, 400)
        r = c.post(f"/api/v1/academics/terms/{self.term.id}/reopen/", {"reason": ""}, format="json"); _set_tenant(str(self.school.id))
        self.assertEqual(r.status_code, 400)
        r = c.post(f"/api/v1/academics/terms/{self.term.id}/reopen/", {"reason": "Closed too early"}, format="json"); _set_tenant(str(self.school.id))
        self.assertEqual(r.status_code, 200); self.assertEqual(r.data["status"], "open")

    def test_only_head_or_admin_close_a_term(self):
        from apps.accounts.models import UserAccount
        from tests.test_phase8_parent_portal import _login
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="bur", password="StrongPass123!", school=self.school, role="bursar")
        c = _login(APIClient(), "kjs", "bur", "StrongPass123!"); _set_tenant(str(self.school.id))
        self.assertEqual(c.post(f"/api/v1/academics/terms/{self.term.id}/close/").status_code, 403)


class MarksLockTests(E16.ExamEngineTests):
    """Inherits the exam fixtures; the inherited tests are switched off below."""

    def lock(self):
        self.open()
        enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(50), actor=self.teacher_user)
        close_term(term=self.term, actor=self.admin)

    def test_closed_term_blocks_everyone_including_head_and_bulk(self):
        self.lock()
        for who in (self.teacher_user, self.admin):
            with self.assertRaisesMessage(ValidationError, "closed"):
                enter_scores(assessment=self.test, pupil=self.pupil, score=Decimal(70), actor=who, reason="x")
        self.assertEqual(AssessmentScore.objects.get(assessment=self.test, pupil=self.pupil).score, Decimal(50))

    def test_remark_request_flow(self):
        self.lock()
        with self.assertRaisesMessage(ValidationError, "Say why"):
            rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=70, reason="")
        with self.assertRaisesMessage(ValidationError, "between 0 and"):
            rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=500, reason="typo")
        req = rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=70, reason="Added the wrong column")
        with self.assertRaisesMessage(ValidationError, "already an open request"):
            rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=71, reason="again")
        with self.assertRaises(PermissionDenied):
            rr.decide(actor=self.teacher_user, req=req, approve=True)
        rr.decide(actor=self.admin, req=req, approve=True)
        self.assertEqual(AssessmentScore.objects.get(assessment=self.test, pupil=self.pupil).score, Decimal(70))
        with self.assertRaisesMessage(ValidationError, "already been decided"):
            rr.decide(actor=self.admin, req=req, approve=True)

    def test_declined_request_changes_nothing_and_needs_a_reason(self):
        self.lock()
        req = rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=90, reason="Parent asked")
        with self.assertRaisesMessage(ValidationError, "declined"):
            rr.decide(actor=self.admin, req=req, approve=False)
        rr.decide(actor=self.admin, req=req, approve=False, note="Script rechecked, mark stands")
        self.assertEqual(AssessmentScore.objects.get(assessment=self.test, pupil=self.pupil).score, Decimal(50))

    def test_request_not_allowed_while_term_is_open(self):
        self.open()
        with self.assertRaisesMessage(ValidationError, "still open"):
            rr.request_remark(actor=self.teacher_user, assessment=self.test, pupil=self.pupil, new_score=70, reason="x")


for _n in [n for n in dir(ExamEngineTests) if n.startswith("test_") and n not in ("test_closed_term_blocks_everyone_including_head_and_bulk", "test_remark_request_flow", "test_declined_request_changes_nothing_and_needs_a_reason", "test_request_not_allowed_while_term_is_open")]:
    setattr(MarksLockTests, _n, None)
for _n in [n for n in dir(AssessmentAndResultsTestCase) if n.startswith("test_")]:
    setattr(TermRulesTests, _n, None)


from tests import test_phase20_teachers as T20


class TeacherScopeTests(T20.TeacherTests):
    def test_teacher_sees_only_pupils_of_assigned_classes(self):
        from apps.academics_structure.services import set_current_term
        set_current_term(self.term)
        _set_tenant(str(self.school.id))
        before = self.t1_c.get("/api/v1/pupils/")
        self.assertEqual(before.status_code, 200)
        self.assertEqual(len(before.data["results"] if isinstance(before.data, dict) else before.data), 0)
        self.assertEqual(self._assign(self.t1, self.math, stream=str(self.blue.id)).status_code, 201)
        after = self.t1_c.get("/api/v1/pupils/")
        rows = after.data["results"] if isinstance(after.data, dict) else after.data
        self.assertTrue(len(rows) >= 1)
        admin_rows = self.admin_c.get("/api/v1/pupils/").data
        admin_rows = admin_rows["results"] if isinstance(admin_rows, dict) else admin_rows
        self.assertTrue(len(admin_rows) >= len(rows))
        outside = [p["id"] for p in admin_rows if p["id"] not in {r["id"] for r in rows}]
        if outside:
            self.assertEqual(self.t1_c.get(f"/api/v1/pupils/{outside[0]}/").status_code, 404)


for _n in [n for n in dir(T20.TeacherTests) if n.startswith("test_") and n != "test_teacher_sees_only_pupils_of_assigned_classes"]:
    setattr(TeacherScopeTests, _n, None)


class TimetableAndAttendanceRuleTests(T20.TeacherTests):
    def slot(self, staff, period, day=1, start="08:00", end="08:40"):
        r = self.admin_c.post("/api/v1/timetable/", {"term": str(self.term.id), "stream": str(self.blue.id), "subject": str(self.math.id),
                              "staff": str(staff.id), "day_of_week": day, "period_number": period, "start_time": start, "end_time": end}, format="json")
        _set_tenant(str(self.school.id))
        return r

    def test_overlapping_times_are_refused_for_class_and_teacher(self):
        self.assertEqual(self.slot(self.t1, 1).status_code, 201)
        clash = self.slot(self.t2, 2, start="08:20", end="09:00")  # different period number, overlapping time, same class
        self.assertEqual(clash.status_code, 400); self.assertIn("already has a lesson", str(clash.data))
        self.assertEqual(self.slot(self.t1, 3, start="09:00", end="09:40").status_code, 201)  # back-to-back is fine

    def test_period_table_sets_times_and_blocks_breaks(self):
        def period(n, s, e, brk=False):
            r = self.admin_c.post("/api/v1/timetable/periods/", {"number": n, "label": f"P{n}", "start_time": s, "end_time": e, "is_break": brk}, format="json")
            _set_tenant(str(self.school.id)); return r
        self.assertEqual(period(1, "08:00", "08:40").status_code, 201)
        self.assertEqual(period(2, "08:40", "09:20").status_code, 201)
        self.assertEqual(period(3, "09:20", "09:40", True).status_code, 201)
        self.assertEqual(period(4, "08:30", "09:00").status_code, 400)  # overlaps
        self.assertEqual(period(1, "10:00", "10:40").status_code, 400)  # number reused
        ok = self.slot(self.t1, 2, start="01:00", end="01:10")  # client times ignored
        self.assertEqual(ok.status_code, 201); self.assertEqual(str(ok.data["start_time"])[:5], "08:40")
        self.assertIn("break", str(self.slot(self.t2, 3, day=2).data))
        self.assertIn("period table", str(self.slot(self.t2, 9, day=2).data))

    def test_attendance_needs_a_lesson_that_day(self):
        import datetime
        from apps.attendance.services import assert_can_mark
        from django.core.exceptions import PermissionDenied
        user = self.t1.user_account
        self.assertEqual(self._assign(self.t1, self.math, stream=str(self.blue.id)).status_code, 201)
        d = datetime.date.fromisoformat(str(self.term.start_date)) + datetime.timedelta(days=7)
        while d > datetime.date.today():
            d -= datetime.timedelta(days=7)
        assert_can_mark(actor=user, term=self.term, date=d, stream=self.blue)  # no timetable yet: assignment is enough
        self.assertEqual(self.slot(self.t2, 1, day=d.isoweekday() % 7 + 1).status_code, 201)  # a timetable exists, not for t1
        with self.assertRaises(PermissionDenied):
            assert_can_mark(actor=user, term=self.term, date=d, stream=self.blue)
        with self.assertRaisesMessage(Exception, "outside"):
            assert_can_mark(actor=self.admin, term=self.term, date=datetime.date(2020, 1, 1), stream=self.blue)

    def test_timetable_is_per_stream_or_per_whole_class(self):
        _set_tenant(str(self.school.id))
        plain = ClassLevel.objects.create(school=self.school, name="P1", sequence=1)

        def post(**kw):
            r = self.admin_c.post("/api/v1/timetable/", {"term": str(self.term.id), "subject": str(self.math.id), "staff": str(self.t1.id),
                                  "day_of_week": 2, "period_number": 1, "start_time": "08:00", "end_time": "08:40", **kw}, format="json")
            _set_tenant(str(self.school.id)); return r
        ok = post(class_level=str(plain.id))                                   # a class with no streams: whole-class timetable
        self.assertEqual(ok.status_code, 201, ok.data)
        self.assertEqual(ok.data["stream"], None)
        again = post(class_level=str(plain.id), staff=str(self.t2.id))        # same class, same period
        self.assertEqual(again.status_code, 400); self.assertIn("already has a lesson", str(again.data))
        split = post(class_level=str(self.blue.class_level_id))                # a streamed class needs a stream
        self.assertEqual(split.status_code, 400); self.assertIn("split into streams", str(split.data))
        self.assertEqual(post(stream=str(self.blue.id), staff=str(self.t2.id), period_number=3, start_time="09:20", end_time="10:00").status_code, 201)
        self.assertEqual(post(class_level=str(plain.id), stream=str(self.blue.id), staff=str(self.t2.id), period_number=4, start_time="10:00", end_time="10:40").status_code, 400)
        self.assertEqual(post().status_code, 400)  # neither a class nor a stream


for _n in [n for n in dir(T20.TeacherTests) if n.startswith("test_")]:
    setattr(TimetableAndAttendanceRuleTests, _n, getattr(TimetableAndAttendanceRuleTests, _n) if _n in ("test_overlapping_times_are_refused_for_class_and_teacher", "test_period_table_sets_times_and_blocks_breaks", "test_attendance_needs_a_lesson_that_day") else None)

# (new test is defined on the class itself, so the suppression loop above leaves it alone)
