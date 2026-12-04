"""Phase 18: report-card comments, conduct, next-term date, promotion line and the phrase bank."""
import datetime
import io
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from pypdf import PdfReader

from apps.assessments import annual, remarks
from apps.assessments.models import PromotionDecision, ReportCard, TermResult
from apps.assessments.pdf import render_report_card
from apps.assessments.services import publish_report_cards
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase


class RemarkTests(AssessmentAndResultsTestCase):
    def setUp(self):
        super().setUp()
        from apps.staff.models import TeacherAssignment
        self.staff = self.teacher_user.staff_profile
        # the fixture teacher teaches this class; being its class teacher is a flag on that assignment
        self.assignment = TeacherAssignment.objects.filter(staff=self.staff, term=self.term).first()
        self.assignment.is_class_teacher = True
        self.assignment.save()
        TermResult.objects.create(school=self.school, pupil=self.pupil, subject=self.math, term=self.term, final_score=Decimal(72))

    def save(self, actor, **data):
        return remarks.save_remark(pupil=self.pupil, term=self.term, actor=actor, data=data)

    def test_class_teacher_writes_comment_and_conduct_but_not_the_head_comment(self):
        r = self.save(self.teacher_user, class_teacher_comment="Good term", conduct="very_good")
        self.assertEqual((r.class_teacher_comment, r.conduct), ("Good term", "very_good"))
        with self.assertRaises(PermissionDenied): self.save(self.teacher_user, head_teacher_comment="Well done")
        self.save(self.admin, head_teacher_comment="Well done")

    def test_a_teacher_who_is_not_the_class_teacher_is_refused(self):
        self.assignment.is_class_teacher = False; self.assignment.save()
        with self.assertRaises(PermissionDenied): self.save(self.teacher_user, class_teacher_comment="x")
        self.save(self.admin, class_teacher_comment="Admin can")

    def test_validation(self):
        with self.assertRaisesMessage(ValidationError, "400"): self.save(self.admin, class_teacher_comment="x" * 401)
        with self.assertRaisesMessage(ValidationError, "conduct"): self.save(self.admin, conduct="legendary")

    def test_listing_shows_average_and_flags_published(self):
        self.save(self.admin, class_teacher_comment="Nice")
        row = remarks.list_remarks(term=self.term, class_level=self.p5)[0]
        self.assertEqual((row["average"], row["class_teacher_comment"], row["published"]), (72.0, "Nice", False))

    def test_published_card_freezes_the_remarks_and_prints_them(self):
        self.term.next_term_begins = datetime.date(2026, 9, 7); self.term.save()
        self.save(self.admin, class_teacher_comment="Keeps improving", head_teacher_comment="Congratulations", conduct="excellent")
        [card] = publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, allow_incomplete=True)
        self.assertEqual((card.class_teacher_comment, card.conduct, card.next_term_begins), ("Keeps improving", "excellent", datetime.date(2026, 9, 7)))
        with self.assertRaisesMessage(ValidationError, "already published"): self.save(self.admin, class_teacher_comment="Changed")
        _, data = render_report_card(card)
        text = " ".join(pg.extract_text() for pg in PdfReader(io.BytesIO(data)).pages)
        for needle in ("Keeps improving", "Congratulations", "Excellent", "07 September 2026"):
            self.assertIn(needle, text)

    def test_promotion_decision_appears_only_on_the_years_last_term_card(self):
        # the fixture year has a single term, so this term is the last one
        annual.compute_annual_results(academic_year=self.year, class_level=self.p5, actor=self.admin)
        annual.record_decision(pupil=self.pupil, academic_year=self.year, decision="conditional", reason="Maths is weak", actor=self.admin)
        [card] = publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, allow_incomplete=True)
        self.assertEqual((card.promotion_decision, card.promotion_reason), ("conditional", "Maths is weak"))
        text = " ".join(pg.extract_text() for pg in PdfReader(io.BytesIO(render_report_card(card)[1])).pages)
        self.assertIn("Promoted on trial", text); self.assertIn("Maths is weak", text)

    def test_phrase_bank_is_seeded_and_filtered_by_average(self):
        got = list(remarks.phrases_for(school_id=self.school.id, role="class_teacher", average=90).values_list("text", flat=True))
        self.assertEqual(len(got), 1); self.assertIn("excellent", got[0].lower())
        low = remarks.phrases_for(school_id=self.school.id, role="class_teacher", average=20).first()
        self.assertIn("weak", low.text.lower())


for _n in [n for n in dir(AssessmentAndResultsTestCase) if n.startswith("test_")]:
    setattr(RemarkTests, _n, None)
