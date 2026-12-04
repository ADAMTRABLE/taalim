"""Phase 37: who may see and enter marks.

A subject teacher sees and enters only the subjects assigned to them. A class teacher may also see and enter every subject
of their own class, and the Director of Studies every subject, but on behalf of the subject teacher: a reason is needed
each time. For a subject they teach themselves they enter normally. The head teacher / administrator are unchanged."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.academics_structure.models import ClassLevel, ClassSubject, Stream, Subject
from apps.accounts.models import UserAccount
from apps.assessments import flow
from apps.assessments.models import Assessment, ExamSession, ScoreHistory
from apps.assessments.services import advance_session, enter_scores
from apps.core.models import AuditLog
from apps.pupils.services import admit_pupil
from apps.staff.models import TeacherAssignment
from apps.staff.services import create_staff_member
from tests import test_phase4_assessments_timetable as P4
from tests.test_phase8_parent_portal import _login

D = Decimal
PW = "TeacherPass123!"


class MarkEntryRuleTests(P4.AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        sub = lambda name: Subject.objects.create(school=self.school, name=name)
        self.english, self.science, self.sst = sub("English"), sub("Science"), sub("Social Studies")
        # P5 takes Maths (teacher_a, from the base set-up), English (teacher_b), Science (class teacher), Social Studies (DOS)
        self.staff = lambda username, role, number: create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone=username, password=PW, role=role, staff_number=number,
            first_name=username.title(), last_name="Test")
        self.class_teacher = self.staff("class_t", UserAccount.Role.CLASS_TEACHER, "T-010")
        self.dos = self.staff("dos", UserAccount.Role.DIRECTOR_OF_STUDIES, "T-011")
        for staff, subject, is_ct in ((self.other_teacher_staff, self.english, False), (self.class_teacher, self.science, True), (self.dos, self.sst, False)):
            TeacherAssignment.objects.create(school=self.school, staff=staff, subject=subject, class_level=self.p5, term=self.term, is_class_teacher=is_ct)
        for subject in (self.math, self.english, self.science, self.sst):
            ClassSubject.objects.create(school=self.school, class_level=self.p5, subject=subject, academic_year=self.year)
        self.paper = {s.name: Assessment.objects.create(school=self.school, term=self.term, subject=s, class_level=self.p5, name="Test", max_score=100,
                                                        weight_percent=100, assessment_type="continuous")
                      for s in (self.math, self.english, self.science, self.sst)}

    def as_user(self, username, password=PW):
        return _login(APIClient(), "kjs", username, password)

    def tenant(self):
        P4._set_tenant(str(self.school.id))  # a request clears the tenant

    def enter(self, who, subject, reason="", score="50"):
        return enter_scores(assessment=self.paper[subject], pupil=self.pupil, score=D(score), actor=who.user_account, reason=reason)

    # ---------- the subject teacher ----------

    def test_a_subject_teacher_enters_only_their_own_subject(self):
        self.assertEqual(enter_scores(assessment=self.paper["Mathematics"], pupil=self.pupil, score=D(50), actor=self.teacher_user).score, D(50))
        for other in ("English", "Science", "Social Studies"):
            with self.assertRaises(PermissionDenied):
                enter_scores(assessment=self.paper[other], pupil=self.pupil, score=D(50), actor=self.teacher_user, reason="I would like to")

    def test_a_subject_teacher_sees_only_their_own_subject(self):
        rows = self.as_user("teacher_a").get("/api/v1/assessments/").data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual({str(r["subject"]) for r in rows}, {str(self.math.id)})
        self.assertEqual({r["entry_basis"] for r in rows}, {"own"})
        english_id = self.paper["English"].id
        self.assertEqual(self.as_user("teacher_a").get(f"/api/v1/assessments/{english_id}/").status_code, 404)
        self.assertEqual(self.as_user("teacher_a").post(f"/api/v1/assessments/{english_id}/enter-score/", {"pupil": str(self.pupil.id), "score": "50", "status": "present"}, format="json").status_code, 404)

    # ---------- the class teacher ----------

    def test_a_class_teacher_enters_their_own_subject_normally(self):
        score = self.enter(self.class_teacher, "Science")
        self.assertEqual(score.score, D(50))
        self.assertFalse(ScoreHistory.objects.get(assessment=self.paper["Science"]).reason)

    def test_a_class_teacher_enters_another_teachers_subject_only_with_a_reason(self):
        with self.assertRaisesMessage(ValidationError, "reason"):
            self.enter(self.class_teacher, "Mathematics")
        self.enter(self.class_teacher, "Mathematics", reason="Mrs Nakato is in hospital")
        row = ScoreHistory.objects.get(assessment=self.paper["Mathematics"])
        self.assertEqual(row.reason, "On behalf of the subject teacher: Mrs Nakato is in hospital")
        self.assertEqual(row.changed_by, self.class_teacher.user_account)
        log = AuditLog.objects.filter(table_name="assessment_score", action="create").order_by("-occurred_at").first()
        self.assertTrue(log.new_value["on_behalf"])

    def test_a_class_teacher_sees_every_subject_of_their_class_and_how_they_may_enter(self):
        rows = self.as_user("class_t").get("/api/v1/assessments/").data
        rows = rows["results"] if isinstance(rows, dict) else rows
        basis = {str(r["subject"]): r["entry_basis"] for r in rows}
        self.assertEqual(basis, {str(self.math.id): "on_behalf", str(self.english.id): "on_behalf", str(self.science.id): "own", str(self.sst.id): "on_behalf"})

    def test_a_class_teacher_has_no_rights_in_another_class(self):
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        other = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=p6, name="P6 test", max_score=100, weight_percent=100, assessment_type="continuous")
        with self.assertRaises(PermissionDenied):
            enter_scores(assessment=other, pupil=self.pupil, score=D(50), actor=self.class_teacher.user_account, reason="Because")
        self.assertEqual(self.as_user("class_t").get(f"/api/v1/assessments/{other.id}/").status_code, 404)

    def test_the_class_teacher_scope_lists_own_and_on_behalf_subjects(self):
        out = self.as_user("class_t").get("/api/v1/assessments/my-scope/").data
        self.assertTrue(out["restricted"])
        self.assertEqual({r["subject_name"]: r["basis"] for r in out["rows"]}, {"Mathematics": "on_behalf", "English": "on_behalf", "Science": "own", "Social Studies": "on_behalf"})
        teacher = self.as_user("teacher_a").get("/api/v1/assessments/my-scope/").data
        self.assertEqual([(r["subject_name"], r["basis"]) for r in teacher["rows"]], [("Mathematics", "own")])

    # ---------- the Director of Studies ----------

    def test_the_director_of_studies_needs_a_reason_except_for_their_own_subject(self):
        self.enter(self.dos, "Social Studies")  # their own
        with self.assertRaisesMessage(ValidationError, "reason"):
            self.enter(self.dos, "English")
        self.enter(self.dos, "English", reason="Teacher on leave")
        self.assertEqual(ScoreHistory.objects.get(assessment=self.paper["English"]).reason, "On behalf of the subject teacher: Teacher on leave")
        self.assertFalse(self.as_user("dos").get("/api/v1/assessments/my-scope/").data["restricted"])

    def test_the_director_of_studies_sees_every_subject_in_the_school(self):
        rows = self.as_user("dos").get("/api/v1/assessments/").data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual(len(rows), 4)
        self.assertEqual({str(r["subject"]): r["entry_basis"] for r in rows}[str(self.sst.id)], "own")

    # ---------- the head teacher / administrator are unchanged ----------

    def test_the_school_administrator_still_enters_any_sheet_without_a_reason(self):
        self.assertEqual(enter_scores(assessment=self.paper["English"], pupil=self.pupil, score=D(50), actor=self.admin).score, D(50))
        rows = self.as_user("admin", "x").get("/api/v1/assessments/my-scope/").data
        self.assertFalse(rows["restricted"])

    # ---------- the API and the sheet ----------

    def test_entering_on_behalf_over_the_api_needs_the_reason(self):
        c = self.as_user("class_t")
        body = {"pupil": str(self.pupil.id), "score": "61", "status": "present"}
        url = f"/api/v1/assessments/{self.paper['Mathematics'].id}/enter-score/"
        self.assertEqual(c.post(url, body, format="json").status_code, 400)
        self.assertEqual(c.post(url, {**body, "reason": "Class teacher cover"}, format="json").status_code, 200)

    def test_handing_in_a_sheet_on_behalf_needs_the_reason_too(self):
        self.enter(self.class_teacher, "Mathematics", reason="Cover")
        paper = self.paper["Mathematics"]
        with self.assertRaisesMessage(ValidationError, "reason"):
            flow.submit_sheet(assessment=paper, actor=self.class_teacher.user_account)
        self.assertIsNotNone(flow.submit_sheet(assessment=paper, actor=self.class_teacher.user_account, reason="Cover").submitted_at)
        # the subject teacher hands in their own without one
        self.enter(self.other_teacher_staff, "English")
        self.assertIsNotNone(flow.submit_sheet(assessment=self.paper["English"], actor=self.other_teacher_staff.user_account).submitted_at)


class StreamEntryTests(P4.AssessmentAndResultsTestCase):
    """A paper is for the whole class, but a teacher is often assigned to one stream of it."""

    def setUp(self):
        super().setUp()
        self.blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        self.green = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Green")
        mk = lambda n, last, stream: admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number=n, first_name="Pupil", last_name=last,
                                                 academic_year=self.year, class_level=self.p5, stream=stream)
        self.in_blue, self.in_green = mk("B-1", "Blue", self.blue), mk("G-1", "Green", self.green)
        TeacherAssignment.objects.filter(staff=self.teacher_staff).delete()
        TeacherAssignment.objects.create(school=self.school, staff=self.teacher_staff, subject=self.math, stream=self.blue, term=self.term)
        self.paper = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="Class paper",
                                               max_score=100, weight_percent=100, assessment_type="exam")

    def test_a_stream_teacher_enters_marks_for_their_own_streams_pupils_only(self):
        self.assertEqual(enter_scores(assessment=self.paper, pupil=self.in_blue, score=D(70), actor=self.teacher_user).score, D(70))
        with self.assertRaises(PermissionDenied):
            enter_scores(assessment=self.paper, pupil=self.in_green, score=D(70), actor=self.teacher_user)

    def test_a_streams_view_includes_the_papers_made_for_the_whole_class(self):
        c = _login(APIClient(), "kjs", "teacher_a", PW)
        rows = c.get(f"/api/v1/assessments/?for_stream={self.blue.id}").data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual([r["name"] for r in rows], ["Class paper"])
        self.assertEqual(rows[0]["entry_basis"], "own")


# These classes borrow the base class's set-up only; its own tests are run by their own module.
for _cls in (MarkEntryRuleTests, StreamEntryTests):
    for _name in dir(P4.AssessmentAndResultsTestCase):
        if _name.startswith("test"):
            setattr(_cls, _name, None)
