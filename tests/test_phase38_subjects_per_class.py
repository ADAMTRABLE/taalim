"""Phase 38: Subjects per class (ClassSubject) managed in bulk, and exam paper generation that reads it."""
import datetime

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.academics_structure import class_subjects as cs
from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Subject
from apps.assessments import flow
from apps.assessments.models import Assessment, ExamSession, ExamSetType
from apps.tenancy.models import School
from tests import test_phase4_assessments_timetable as P4
from tests.test_phase8_parent_portal import _login

PW = "TeacherPass123!"


class SubjectsPerClassTests(P4.AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        self.p1 = ClassLevel.objects.create(school=self.school, name="P1", sequence=1)
        self.p2 = ClassLevel.objects.create(school=self.school, name="P2", sequence=2)
        self.p3 = ClassLevel.objects.create(school=self.school, name="P3", sequence=3)
        self.english = Subject.objects.create(school=self.school, name="English")
        self.science = Subject.objects.create(school=self.school, name="Science")
        self.levels = [self.p1, self.p2, self.p3, self.p5]      # P5 comes from the base set-up
        self.subjects = [self.math, self.english, self.science]
        ClassSubject.objects.all().delete()                       # start from nothing assigned
        self.opts = lambda **kw: dict(actor=self.admin, academic_year=self.year.id, **kw)

    def count(self, **kw):
        return ClassSubject.objects.filter(academic_year=self.year, **kw).count()

    # ---------- the four ways to assign ----------

    def test_one_subject_to_all_classes(self):
        out = cs.assign(**self.opts(subjects=[self.math.id], all_class_levels=True))
        self.assertEqual((out["created"], out["already_assigned"]), (4, 0))
        self.assertEqual(sorted(ClassSubject.objects.values_list("class_level__name", flat=True)), ["P1", "P2", "P3", "P5"])
        self.assertEqual(self.count(subject=self.math), 4)

    def test_all_subjects_to_one_class(self):
        out = cs.assign(**self.opts(class_levels=[self.p1.id], all_subjects=True))
        self.assertEqual(out["created"], 3)
        self.assertEqual(self.count(class_level=self.p1), 3)
        self.assertEqual(self.count(), 3)

    def test_all_subjects_to_all_classes_and_the_preview_saves_nothing(self):
        preview = cs.assign(**self.opts(all_subjects=True, all_class_levels=True, dry_run=True))
        self.assertEqual((preview["created"], preview["pairs"], preview["dry_run"]), (12, 12, True))
        self.assertEqual(self.count(), 0)
        cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        self.assertEqual(self.count(), 12)

    def test_chosen_subjects_for_chosen_classes_make_every_combination(self):
        out = cs.assign(**self.opts(subjects=[self.math.id, self.english.id, self.science.id], class_levels=[self.p3.id, self.p5.id, self.p2.id]))
        self.assertEqual(out["created"], 9)
        self.assertEqual(self.count(class_level=self.p1), 0)

    def test_all_includes_a_class_or_subject_added_later(self):
        cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        p4 = ClassLevel.objects.create(school=self.school, name="P4", sequence=4)
        again = cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        self.assertEqual((again["created"], again["already_assigned"]), (3, 12))
        self.assertEqual(self.count(class_level=p4), 3)

    # ---------- safe to repeat, never destructive ----------

    def test_repeating_an_assignment_creates_no_duplicates(self):
        cs.assign(**self.opts(subjects=[self.math.id], all_class_levels=True))
        again = cs.assign(**self.opts(subjects=[self.math.id], all_class_levels=True))
        self.assertEqual((again["created"], again["already_assigned"]), (0, 4))
        self.assertEqual(self.count(), 4)

    def test_adding_keeps_what_is_already_assigned(self):
        cs.assign(**self.opts(subjects=[self.english.id], class_levels=[self.p1.id]))
        cs.assign(**self.opts(subjects=[self.math.id], all_class_levels=True))
        self.assertTrue(ClassSubject.objects.filter(class_level=self.p1, subject=self.english, academic_year=self.year).exists())
        self.assertEqual(self.count(), 5)

    def test_removing_touches_only_the_pairs_named(self):
        cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        out = cs.remove(**self.opts(subjects=[self.math.id], class_levels=[self.p1.id, self.p2.id]))
        self.assertEqual(out["removed"], 2)
        self.assertEqual(self.count(), 10)
        self.assertFalse(ClassSubject.objects.filter(class_level=self.p1, subject=self.math).exists())
        self.assertTrue(ClassSubject.objects.filter(class_level=self.p1, subject=self.english).exists())
        self.assertTrue(ClassSubject.objects.filter(class_level=self.p3, subject=self.math).exists())
        self.assertEqual(cs.remove(**self.opts(subjects=[self.math.id], class_levels=[self.p1.id]))["removed"], 0)

    def test_removing_keeps_assessments_and_says_so(self):
        cs.assign(**self.opts(subjects=[self.math.id], class_levels=[self.p5.id]))
        Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="T", max_score=100, weight_percent=100, assessment_type="continuous")
        out = cs.remove(**self.opts(subjects=[self.math.id], class_levels=[self.p5.id]))
        self.assertEqual((out["removed"], out["assessments_kept"]), (1, 1))
        self.assertEqual(Assessment.objects.count(), 1)

    # ---------- years ----------

    def test_assignments_belong_to_their_academic_year(self):
        other = AcademicYear.objects.create(school=self.school, name="2027", start_date=datetime.date(2027, 1, 1), end_date=datetime.date(2027, 12, 31))
        cs.assign(**self.opts(all_subjects=True, class_levels=[self.p1.id]))
        self.assertEqual(cs.summary(academic_year=other.id)["totals"]["assignments"], 0)
        self.assertEqual(cs.summary(academic_year=self.year.id)["totals"]["assignments"], 3)

    def test_a_closed_year_cannot_be_changed_and_an_unknown_year_is_refused(self):
        closed = AcademicYear.objects.create(school=self.school, name="2020", start_date=datetime.date(2020, 1, 1), end_date=datetime.date(2020, 12, 31), status="closed")
        with self.assertRaisesMessage(ValidationError, "closed"):
            cs.assign(actor=self.admin, academic_year=closed.id, all_subjects=True, all_class_levels=True)
        with self.assertRaisesMessage(ValidationError, "closed"):
            cs.remove(actor=self.admin, academic_year=closed.id, all_subjects=True, all_class_levels=True)
        with self.assertRaisesMessage(ValidationError, "does not exist"):
            cs.assign(actor=self.admin, academic_year="00000000-0000-0000-0000-000000000000", all_subjects=True, all_class_levels=True)

    def test_a_choice_is_required(self):
        with self.assertRaisesMessage(ValidationError, "Choose at least one"):
            cs.assign(**self.opts(class_levels=[self.p1.id]))
        with self.assertRaisesMessage(ValidationError, "Choose at least one"):
            cs.assign(**self.opts(subjects=[self.math.id]))

    # ---------- the summary ----------

    def test_summary_counts_classes_subjects_and_gaps(self):
        cs.assign(**self.opts(subjects=[self.math.id, self.english.id], class_levels=[self.p1.id, self.p2.id]))
        cs.assign(**self.opts(class_levels=[self.p3.id], all_subjects=True))
        s = cs.summary(academic_year=self.year.id)
        rows = {r["name"]: (r["assigned"], r["status"]) for r in s["class_levels"]}
        self.assertEqual(rows, {"P1": (2, "configured"), "P2": (2, "configured"), "P3": (3, "all"), "P5": (0, "none")})
        self.assertEqual(s["classes_without_subjects"], ["P5"])
        self.assertEqual(s["unassigned_subjects"], [])
        self.assertEqual((s["totals"]["subjects"], s["totals"]["class_levels"], s["totals"]["assignments"]), (3, 4, 7))
        cs.remove(**self.opts(all_subjects=True, class_levels=[self.p3.id]))
        cs.remove(**self.opts(subjects=[self.science.id], all_class_levels=True))
        self.assertEqual([x["name"] for x in cs.summary(academic_year=self.year.id)["unassigned_subjects"]], ["Science"])

    # ---------- the API: permissions, validation, tenant isolation ----------

    def test_only_those_allowed_to_manage_setup_can_assign(self):
        body = {"academic_year": str(self.year.id), "all_subjects": True, "all_class_levels": True}
        teacher = _login(APIClient(), "kjs", "teacher_a", PW)
        self.assertEqual(teacher.post("/api/v1/academics/class-subjects/bulk-assign/", body, format="json").status_code, 403)
        self.assertEqual(teacher.post("/api/v1/academics/class-subjects/bulk-remove/", body, format="json").status_code, 403)
        admin = _login(APIClient(), "kjs", "admin", "x")
        r = admin.post("/api/v1/academics/class-subjects/bulk-assign/", body, format="json")
        self.assertEqual((r.status_code, r.data["created"]), (200, 12))
        self.assertEqual(admin.get(f"/api/v1/academics/class-subjects/summary/?academic_year={self.year.id}").data["totals"]["assignments"], 12)
        self.assertEqual(admin.post("/api/v1/academics/class-subjects/bulk-remove/", {**body, "subjects": [str(self.math.id)], "all_subjects": False}, format="json").data["removed"], 4)

    def test_the_api_explains_what_is_wrong(self):
        admin = _login(APIClient(), "kjs", "admin", "x")
        r = admin.post("/api/v1/academics/class-subjects/bulk-assign/", {"academic_year": str(self.year.id)}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Choose at least one", str(r.data))
        self.assertEqual(admin.get("/api/v1/academics/class-subjects/summary/").status_code, 400)

    def test_another_schools_subjects_classes_and_years_are_out_of_reach(self):
        from apps.core.db import sync_db_session_tenant
        from apps.core.tenant_context import set_current_school_id
        other = School.objects.create(name="Other", short_code="oth")
        set_current_school_id(str(other.id)); sync_db_session_tenant(str(other.id))
        foreign_subject = Subject.objects.create(school=other, name="Foreign")
        foreign_level = ClassLevel.objects.create(school=other, name="F1", sequence=1)
        foreign_year = AcademicYear.objects.create(school=other, name="2026", start_date=datetime.date(2026, 1, 1), end_date=datetime.date(2026, 12, 31))
        P4._set_tenant(str(self.school.id))
        with self.assertRaisesMessage(ValidationError, "does not exist"):
            cs.assign(**self.opts(subjects=[foreign_subject.id], class_levels=[self.p1.id]))
        with self.assertRaisesMessage(ValidationError, "does not exist"):
            cs.assign(**self.opts(subjects=[self.math.id], class_levels=[foreign_level.id]))
        with self.assertRaisesMessage(ValidationError, "does not exist"):
            cs.assign(actor=self.admin, academic_year=foreign_year.id, all_subjects=True, all_class_levels=True)
        # "all" means this school's own: the other school's subject is not included
        cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        self.assertFalse(ClassSubject.objects.filter(subject=foreign_subject).exists())

    # ---------- exam papers are generated from these assignments ----------

    def _event(self):
        sets = ExamSetType.objects.create(school=self.school, name="Beginning of term", sequence=1)
        return ExamSession.objects.create(school=self.school, term=self.term, name="BOT 2026", set_type=sets)

    def test_classes_without_subjects_are_reported_and_nothing_is_made(self):
        out = flow.generate_papers(session=self._event(), class_levels=self.levels, actor=self.admin)
        self.assertEqual((out["created"], sorted(out["levels_without_subjects"])), (0, ["P1", "P2", "P3", "P5"]))

    def test_after_assigning_papers_are_made_for_every_class_and_subject_once(self):
        session = self._event()
        cs.assign(**self.opts(all_subjects=True, all_class_levels=True))
        out = flow.generate_papers(session=session, class_levels=self.levels, actor=self.admin)
        self.assertEqual((out["created"], out["skipped"], out["levels_without_subjects"]), (12, 0, []))
        self.assertEqual(Assessment.objects.filter(session=session).count(), 12)
        again = flow.generate_papers(session=session, class_levels=self.levels, actor=self.admin)
        self.assertEqual((again["created"], again["skipped"]), (0, 12))
        self.assertEqual(Assessment.objects.filter(session=session).count(), 12)

    def test_papers_follow_each_classs_own_subjects_and_a_class_left_out_is_named(self):
        session = self._event()
        cs.assign(**self.opts(subjects=[self.math.id, self.english.id], class_levels=[self.p1.id]))
        cs.assign(**self.opts(subjects=[self.science.id], class_levels=[self.p2.id]))
        out = flow.generate_papers(session=session, class_levels=[self.p1, self.p2, self.p3], actor=self.admin)
        self.assertEqual((out["created"], out["levels_without_subjects"]), (3, ["P3"]))
        self.assertEqual(sorted(Assessment.objects.filter(session=session, class_level=self.p1).values_list("subject__name", flat=True)), ["English", "Mathematics"])

    def test_a_subject_assigned_in_another_year_is_not_used(self):
        other = AcademicYear.objects.create(school=self.school, name="2027", start_date=datetime.date(2027, 1, 1), end_date=datetime.date(2027, 12, 31))
        cs.assign(actor=self.admin, academic_year=other.id, all_subjects=True, all_class_levels=True)
        out = flow.generate_papers(session=self._event(), class_levels=[self.p1], actor=self.admin)
        self.assertEqual((out["created"], out["levels_without_subjects"]), (0, ["P1"]))


for _name in dir(P4.AssessmentAndResultsTestCase):
    if _name.startswith("test"):
        setattr(SubjectsPerClassTests, _name, None)
