"""Phase 40: weighted contributions, interim (visitation day) results, exam-set printouts, broadsheets, saved layouts, report-card
columns and historical snapshots, all from one results engine."""
import io
from decimal import Decimal

from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.academics_structure.models import ClassLevel, Stream, Subject
from apps.assessments import breakdown as bk
from apps.assessments import flow, report_layouts, reports, reports_render, schemes
from apps.assessments.models import Assessment, ExamSession, ExamSetType, ReportCard, ReportLayout, TermResult
from apps.assessments.pdf import render_report_card, report_context
from apps.assessments.services import enter_scores, publish_report_cards
from apps.core.models import AuditLog
from apps.pupils.models import Enrollment
from apps.pupils.services import admit_pupil
from tests import test_phase4_assessments_timetable as P4
from tests.test_phase8_parent_portal import _login

D = Decimal


class ReportFixture(P4.AssessmentAndResultsTestCase):
    """P5: Maths and English; pupils Ann (base pupil) and Hana. Scheme: Continuous 10, Beginning 20, Midterm 30, End 40."""

    def setUp(self):
        super().setUp()
        self.ann = self.pupil
        self.hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako", academic_year=self.year, class_level=self.p5)
        self.english = Subject.objects.create(school=self.school, name="English")
        mk = lambda name, kind, seq: ExamSetType.objects.create(school=self.school, name=name, kind=kind, sequence=seq)
        self.ca, self.bot = mk("Continuous", "continuous", 1), mk("Beginning", "exam", 2)
        self.mid, self.end = mk("Midterm", "exam", 3), mk("End Term", "exam", 4)
        self.scheme = self.make_scheme()

    def make_scheme(self, method="weighted", missing_rule="rescale", weights=(10, 20, 30, 40), name="Standard", level=None, best_n=None, replace=None):
        comps = [{"set_type": str(t.id), "weight_percent": w, "included": True} for t, w in zip((self.ca, self.bot, self.mid, self.end), weights)]
        return schemes.save_scheme(actor=self.admin, scheme=replace, name=name, class_level=level, effective_from=None, method=method, best_n=best_n,
                                   missing_rule=missing_rule, is_active=True, components=comps)

    def paper(self, set_type, marks, *, status="closed", out_of=100, level=None, name=None):
        """One exam event for the set with a Maths and an English paper. marks = {subject: {pupil: score or ("excused",)}}."""
        level = level or self.p5
        if set_type.kind == "continuous":
            session = flow.ensure_continuous_session(term=self.term, school_id=self.school.id)
        else:
            session = ExamSession.objects.create(school=self.school, term=self.term, name=name or set_type.name, set_type=set_type, status=ExamSession.Status.MARKS_OPEN)
        for subject, rows in marks.items():
            a = Assessment.objects.create(school=self.school, term=self.term, subject=subject, class_level=level, name=set_type.name, max_score=out_of, weight_percent=100,
                                          assessment_type="continuous" if set_type.kind == "continuous" else "exam", session=session)
            for pupil, score in rows.items():
                if isinstance(score, tuple):
                    enter_scores(assessment=a, pupil=pupil, status=score[0], actor=self.admin)
                else:
                    enter_scores(assessment=a, pupil=pupil, score=D(score), actor=self.admin)
        if status != "marks_open" and set_type.kind != "continuous":
            ExamSession.objects.filter(pk=session.pk).update(status=status)
        return session

    def all_sets(self, status="closed"):
        m, e = self.math, self.english
        self.paper(self.ca, {m: {self.ann: 16, self.hana: 10}, e: {self.ann: 18, self.hana: 12}}, out_of=20)
        self.paper(self.bot, {m: {self.ann: 35, self.hana: 25}, e: {self.ann: 40, self.hana: 30}}, out_of=50, status=status)
        self.paper(self.mid, {m: {self.ann: 60, self.hana: 40}, e: {self.ann: 70, self.hana: 50}}, status=status)
        self.paper(self.end, {m: {self.ann: 90, self.hana: 60}, e: {self.ann: 80, self.hana: 70}}, status=status)

    def data(self, *pupils):
        return bk.TermData(self.term, list(pupils) or [self.ann])

    def bd(self, subject=None, pupil=None):
        pupil = pupil or self.ann
        return bk.subject_breakdown(self.data(pupil), pupil, (subject or self.math).id)

    def comp(self, bd, name):
        return next(c for c in bd["components"] if c["name"] == name)

    def build(self, **kw):
        kw.setdefault("view", "term")
        kw.setdefault("term", self.term)
        kw.setdefault("scope", "pupil")
        kw.setdefault("pupil", self.ann)
        return reports.build(**kw)


# =============================================================== the arithmetic ===============================================================

class WeightedContributionTests(ReportFixture):
    def test_raw_marks_become_a_percentage_and_stay_apart_from_the_contribution(self):
        self.all_sets()
        bot = self.comp(self.bd(), "Beginning")
        self.assertEqual((bot["raw"], bot["max"], bot["percentage"], bot["weight"], bot["contribution"]), (D("35.00"), 50, D("70.00"), D(20), D("14.00")))

    def test_every_component_contributes_its_percentage_times_its_weight(self):
        self.all_sets()
        bd = self.bd()
        self.assertEqual({c["name"]: (c["percentage"], c["contribution"]) for c in bd["components"]},
                         {"Continuous": (D("80.00"), D("8.00")), "Beginning": (D("70.00"), D("14.00")), "Midterm": (D("60.00"), D("18.00")), "End Term": (D("90.00"), D("36.00"))})

    def test_the_final_result_is_the_sum_of_the_contributions_and_equals_the_stored_term_result(self):
        self.all_sets()
        bd = self.bd()
        self.assertEqual((bd["final"], bd["earned"], bd["weight_assessed"]), (D("76.00"), D("76.00"), D(100)))
        self.assertEqual(TermResult.objects.get(pupil=self.ann, subject=self.math).final_score, D("76.00"))
        english = self.bd(self.english)
        self.assertEqual((english["final"], english["earned"]), (D("78.00"), D("78.00")))
        self.assertEqual(TermResult.objects.get(pupil=self.ann, subject=self.english).final_score, D("78.00"))

    def test_contributions_follow_the_scheme_of_the_pupils_class_level(self):
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        self.make_scheme(weights=(50, 50, 0, 0), name="P6 scheme", level=p6)
        pupil6 = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="S-1", first_name="Six", last_name="Pupil", academic_year=self.year, class_level=p6)
        self.paper(self.ca, {self.math: {pupil6: 10}}, out_of=20, level=p6)
        self.paper(self.bot, {self.math: {pupil6: 40}}, out_of=50, level=p6, name="P6 BOT")
        six = self.bd(pupil=pupil6)
        self.assertEqual((self.comp(six, "Continuous")["contribution"], self.comp(six, "Beginning")["contribution"], six["final"]), (D("25.00"), D("40.00"), D("65.00")))
        self.assertEqual(six["scheme"]["name"], "P6 scheme")
        self.assertEqual(self.bd()["scheme"]["name"], "Standard")


# =============================================================== missing / unfinished ===============================================================

class MissingComponentTests(ReportFixture):
    def test_a_set_that_was_not_held_is_left_out_and_the_rest_rescaled(self):
        m = self.math
        self.paper(self.ca, {m: {self.ann: 16}}, out_of=20)
        self.paper(self.mid, {m: {self.ann: 60}})
        self.paper(self.end, {m: {self.ann: 90}})
        bd = self.bd()
        self.assertEqual(self.comp(bd, "Beginning")["state"], "not_held")
        self.assertEqual(bd["final"], D("77.50"))          # (8 + 18 + 36) / 80 x 100: Beginning's 20 is left out, not counted as 0 (that would be 62)
        self.assertEqual((bd["earned"], bd["weight_assessed"], bd["normalised"]), (D("62.00"), D(80), D("77.50")))

    def test_the_zero_rule_counts_an_unheld_set_as_zero(self):
        self.scheme = self.make_scheme(missing_rule="zero", replace=self.scheme)
        m = self.math
        self.paper(self.ca, {m: {self.ann: 16}}, out_of=20)
        self.paper(self.mid, {m: {self.ann: 60}})
        self.paper(self.end, {m: {self.ann: 90}})
        self.assertEqual(self.bd()["final"], D("62.00"))   # 8 + 0 + 18 + 36 over a full 100

    def test_never_held_pending_missing_marks_and_excused_are_four_different_states(self):
        m = self.math
        self.paper(self.ca, {m: {self.ann: 16, self.hana: 10}}, out_of=20)
        self.paper(self.bot, {m: {self.ann: 35, self.hana: ("excused",)}}, out_of=50)                       # closed; Hana excused
        self.paper(self.mid, {m: {self.ann: 60}}, status="closed")                                           # closed; Hana has no mark
        self.paper(self.end, {m: {self.ann: 90, self.hana: 60}}, status="marks_open")                        # still being marked
        ann, hana = self.bd(), self.bd(pupil=self.hana)
        self.assertEqual([self.comp(ann, n)["state"] for n in ("Continuous", "Beginning", "Midterm", "End Term")], ["complete", "complete", "complete", "pending"])
        self.assertEqual([self.comp(hana, n)["state"] for n in ("Continuous", "Beginning", "Midterm", "End Term")], ["complete", "excused", "missing_marks", "pending"])
        self.assertIsNone(self.comp(hana, "Beginning")["percentage"])        # excused is not zero
        self.assertEqual(self.comp(self.bd(self.english), "Beginning")["state"], "not_held")

    def test_an_excused_set_is_left_out_not_counted_as_zero(self):
        m = self.math
        self.paper(self.ca, {m: {self.hana: 10}}, out_of=20)
        self.paper(self.bot, {m: {self.hana: ("excused",)}}, out_of=50)
        self.paper(self.end, {m: {self.hana: 60}})
        bd = self.bd(pupil=self.hana)
        self.assertEqual(bd["final"], D("58.00"))   # (5 + 24) / 50 x 100: Beginning's 20 is not in the denominator

    def test_incomplete_mark_sheets_make_the_report_interim_and_say_which(self):
        self.all_sets()
        enter_scores(assessment=Assessment.objects.get(session__set_type=self.end, subject=self.math), pupil=self.hana, status="excused", actor=self.admin, reason="late entry")
        ExamSession.objects.filter(set_type=self.mid).update(status="marks_open")
        table = self.build()
        self.assertEqual(table["status"], "INTERIM")
        self.assertIn("Some examination sets are not finished", table["status_note"])
        self.assertEqual([(p["name"], p["state"]) for p in table["pending"]], [("Midterm", "pending")])


# =============================================================== interim / visitation day ===============================================================

class InterimTests(ReportFixture):
    def setUp(self):
        super().setUp()
        m = self.math
        self.paper(self.ca, {m: {self.ann: 16}}, out_of=20)                    # 80%
        self.paper(self.bot, {m: {self.ann: 35}}, out_of=50)                   # 70%, closed
        self.paper(self.mid, {m: {self.ann: 60}}, status="marks_open")        # being marked
        self.layout = report_layouts.save_layout(actor=self.admin, layout=None, name="Visit", kind="visitation", set_types=[str(self.ca.id), str(self.bot.id)],
                                                  fields={"percentage": True, "contribution": True, "weight": True, "weighted_total": True, "normalised": True, "grade": True},
                                                  column_order=["subject", "components", "weighted_total", "normalised", "grade"])

    def test_interim_shows_weighted_marks_earned_and_the_normalised_percentage(self):
        iv = bk.interim(self.bd(), only={self.ca.id, self.bot.id})
        self.assertEqual((iv["earned"], iv["weight_assessed"], iv["value"]), (D("22.00"), D(30), D("73.33")))      # 22 / 30 x 100
        self.assertTrue(iv["complete"])

    def test_the_visitation_report_is_labelled_interim_and_lists_what_is_not_counted(self):
        t = self.build(view="term", layout=self.layout)
        self.assertEqual(t["status"], "INTERIM")
        self.assertIn("It shows only Continuous, Beginning", t["status_note"])
        row = t["rows"][0]
        self.assertEqual((row["earned"], row["weight_assessed"], row["normalised"]), (22.0, 30.0, 73.33))
        self.assertEqual([c["name"] for c in t["components"]], ["Continuous", "Beginning"])
        self.assertEqual([(c["name"], c["contribution"]) for c in row["set_cells"]], [("Continuous", 8.0), ("Beginning", 14.0)])

    def test_the_pdf_says_interim_and_never_final(self):
        t = self.build(view="term", layout=self.layout)
        pdf = PdfReader(io.BytesIO(reports_render.build_pdf(school=self.school, table=t)))
        text = " ".join(p.extract_text() for p in pdf.pages)
        self.assertIn("INTERIM", text)
        self.assertIn("22/30", text)
        self.assertIn("73.33%", text)

    def test_all_sets_in_view_but_one_unfinished_is_interim_not_final(self):
        t = self.build(view="term")
        self.assertEqual(t["status"], "INTERIM")
        self.assertEqual({(p["name"], p["state"]) for p in t["pending"]}, {("Midterm", "pending"), ("End Term", "not_held")})

    def test_once_every_set_is_done_the_full_scheme_gives_the_final_result(self):
        m = self.math
        ExamSession.objects.filter(set_type=self.mid).update(status="closed")
        self.paper(self.end, {m: {self.ann: 90}})
        t = self.build(view="term")
        self.assertEqual(t["status"], "FINAL")
        row = t["rows"][0]
        self.assertEqual((row["value"], row["earned"], row["total_weight"]), (76.0, 76.0, 100.0))

    def test_a_zero_rule_scheme_counts_unfinished_sets_as_zero_in_the_interim_too(self):
        self.scheme = self.make_scheme(missing_rule="zero", replace=self.scheme)
        iv = bk.interim(self.bd(), only={self.ca.id, self.bot.id, self.mid.id, self.end.id})
        self.assertEqual(iv["value"], D("22.00"))        # 8 + 14, the rest as zero, over the full 100


# =============================================================== other methods ===============================================================

class OtherMethodTests(ReportFixture):
    def test_equal_average_takes_the_mean_and_shows_no_weighted_contributions(self):
        self.scheme = self.make_scheme(method="average", replace=self.scheme)
        self.all_sets()
        bd = self.bd()
        self.assertEqual(bd["final"], D("75.00"))        # (80 + 70 + 60 + 90) / 4
        self.assertFalse(bd["weighted"])
        self.assertTrue(all(c["contribution"] is None for c in bd["components"]))
        t = self.build(view="term")
        self.assertIn("average of the sets", reports_render.method_note(t))
        self.assertIn("not a total of weighted contributions", reports_render.method_note(t))
        self.assertEqual([c["weight"] for c in t["components"]], [None] * 4)

    def test_best_n_takes_the_mean_of_the_best_sets(self):
        self.scheme = self.make_scheme(method="best_n", best_n=2, replace=self.scheme)
        self.all_sets()
        bd = self.bd()
        self.assertEqual(bd["final"], D("85.00"))        # best two of 80, 70, 60, 90: (90 + 80) / 2
        self.assertIn("best 2 sets", reports_render.method_note(self.build(view="term")))

    def test_the_report_card_does_not_pretend_a_non_weighted_result_is_a_sum(self):
        self.scheme = self.make_scheme(method="average", replace=self.scheme)
        self.all_sets(status="moderated")
        ExamSession.objects.filter(set_type=self.ca).update(status="moderated")
        ctx = report_context(publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5)[0])
        self.assertTrue(any("not a total of weighted contributions" in n for n in ctx["notes"]))
        self.assertEqual(ctx["headers"][1], "Continuous")        # no "(10)" weights in the headings


# =============================================================== the report card ===============================================================

class ReportCardTests(ReportFixture):
    def publish(self, **kw):
        self.all_sets(status="moderated")
        ExamSession.objects.filter(set_type=self.ca).update(status="moderated")
        return publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, **kw)

    def card(self, cards, pupil=None):
        return next(c for c in cards if c.pupil_id == (pupil or self.ann).id)

    def test_component_columns_hold_the_weighted_contributions_with_their_weights_in_the_heading(self):
        ctx = report_context(self.card(self.publish()))
        self.assertEqual(ctx["headers"][:6], ["Subject", "Continuous (10)", "Beginning (20)", "Midterm (30)", "End Term (40)", "Final (100)"])
        maths = next(r for r in ctx["rows"] if r[0] == "Mathematics")
        self.assertEqual(maths[:6], ["Mathematics", "8", "14", "18", "36", "76"])        # contributions, and their sum
        english = next(r for r in ctx["rows"] if r[0] == "English")
        self.assertEqual(english[:6], ["English", "9", "16", "21", "32", "78"])

    def test_a_layout_can_show_the_percentage_beside_each_contribution(self):
        layout = report_layouts.save_layout(actor=self.admin, layout=None, name="With percentages", kind="term_report", set_types=[],
                                            fields={"percentage": True, "contribution": True, "weighted_total": True, "grade": True}, column_order=["subject", "components", "weighted_total", "grade"])
        ctx = report_context(self.card(self.publish(layout=layout)))
        maths = next(r for r in ctx["rows"] if r[0] == "Mathematics")
        self.assertEqual(maths[:6], ["Mathematics", "8 (80%)", "14 (70%)", "18 (60%)", "36 (90%)", "76"])

    def test_the_card_pdf_prints(self):
        name, data = render_report_card(self.card(self.publish()))
        text = " ".join(" ".join(p.extract_text().split()) for p in PdfReader(io.BytesIO(data)).pages)
        self.assertTrue(name.endswith(".pdf"))
        self.assertIn("Continuous (10)", text)
        self.assertIn("76", text)
        self.assertNotIn("INTERIM", text)

    def test_a_published_card_does_not_change_when_the_scheme_is_edited_later(self):
        card = self.card(self.publish())
        before = report_context(card)["rows"]
        self.make_scheme(weights=(40, 30, 20, 10), replace=self.scheme)          # the weights are reversed afterwards
        card.refresh_from_db()
        self.assertEqual(report_context(card)["rows"], before)
        self.assertEqual(report_context(card)["headers"][1], "Continuous (10)")
        self.assertEqual(card.results_snapshot["scheme"]["components"][0]["weight"], "10.00")
        # ...while a report built now uses the new scheme
        self.assertEqual(self.build(view="term")["components"][0]["weight"], 40.0)

    def test_a_published_card_keeps_its_grading_key_and_layout(self):
        layout = report_layouts.save_layout(actor=self.admin, layout=None, name="Card layout", kind="term_report", set_types=[], fields={"contribution": True, "weighted_total": True}, column_order=["subject", "components", "weighted_total"])
        card = self.card(self.publish(layout=layout))
        self.assertEqual(card.results_snapshot["layout"]["name"], "Card layout")
        self.assertEqual(card.results_snapshot["status"], "FINAL")
        self.assertIn("grading_key", card.results_snapshot)

    def test_a_correction_is_a_new_version_with_its_own_snapshot(self):
        first = self.card(self.publish())
        TermResult.objects.filter(pupil=self.ann).update(is_locked=False)
        again = self.card(publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5))
        self.assertEqual((first.version, again.version), (1, 2))
        self.assertEqual(ReportCard.objects.filter(pupil=self.ann, term=self.term).count(), 2)
        self.assertTrue(ReportCard.objects.get(id=first.id).results_snapshot["table"])

    def test_cards_published_before_snapshots_print_as_they_always_did(self):
        card = self.card(self.publish())
        ReportCard.objects.filter(id=card.id).update(results_snapshot={})
        card.refresh_from_db()
        ctx = report_context(card)
        self.assertEqual(ctx["headers"][1:3], ["Continuous", "Beginning"])      # the stored set scores, as before

    def test_a_school_without_a_scheme_keeps_its_old_report_card(self):
        self.scheme.is_active = False
        self.scheme.save()
        a = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="T", max_score=100, weight_percent=100, assessment_type="exam")
        enter_scores(assessment=a, pupil=self.ann, score=D(50), actor=self.admin)
        TermResult.objects.filter(pupil=self.ann).update(final_score=D(50))
        ctx = report_context(ReportCard.objects.create(school=self.school, pupil=self.ann, term=self.term, version=1))
        self.assertEqual(ctx["headers"] if "headers" in ctx else None, None)    # no scheme columns invented
        self.assertTrue(ctx["rows"])


# =============================================================== exam-set printouts and broadsheets ===============================================================

class ExamSetReportTests(ReportFixture):
    def setUp(self):
        super().setUp()
        self.all_sets()

    def test_an_individual_exam_set_report_shows_every_figure(self):
        t = self.build(view="set", set_type=self.mid)
        self.assertEqual(t["status"], "EXAM SET RESULT")
        self.assertEqual(t["context"]["pupil"], self.ann.full_name)
        maths = next(r for r in t["rows"] if r["subject"] == "Mathematics")
        self.assertEqual((maths["raw"], maths["max"], maths["percentage"], maths["weight"], maths["contribution"]), (60.0, 100, 60.0, 30.0, 18.0))
        english = next(r for r in t["rows"] if r["subject"] == "English")
        self.assertEqual((english["raw"], english["percentage"], english["contribution"]), (70.0, 70.0, 21.0))

    def test_the_exam_sets_come_from_the_schools_configuration(self):
        extra = ExamSetType.objects.create(school=self.school, name="Mock", kind="exam", sequence=5)
        t = self.build(view="set", set_type=extra)
        self.assertEqual(t["rows"], [])               # nothing sat yet, not an error
        self.assertEqual(t["context"]["set"], "Mock")

    def test_an_exam_set_report_needs_a_set_and_a_scheme(self):
        with self.assertRaisesMessage(ValidationError, "Choose the exam set"):
            self.build(view="set")
        self.scheme.is_active = False
        self.scheme.save()
        with self.assertRaisesMessage(ValidationError, "no result scheme"):
            self.build(view="set", set_type=self.mid)

    def streams(self):
        blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        green = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Green")
        Enrollment.objects.filter(pupil=self.ann).update(stream=blue)
        Enrollment.objects.filter(pupil=self.hana).update(stream=green)
        return blue, green

    def test_a_class_broadsheet_ranks_every_pupil(self):
        t = self.build(view="set", scope="class", pupil=None, class_level=self.p5, set_type=self.mid)
        rows = {r["name"]: r for r in t["rows"]}
        self.assertEqual(t["subjects"], ["English", "Mathematics"])
        self.assertEqual((rows[self.ann.full_name]["average"], rows[self.ann.full_name]["position"]), (65.0, 1))       # (60 + 70) / 2
        self.assertEqual((rows[self.hana.full_name]["average"], rows[self.hana.full_name]["position"]), (45.0, 2))
        self.assertEqual(rows[self.ann.full_name]["cells"]["Mathematics"]["contribution"], 18.0)

    def test_a_stream_broadsheet_has_only_that_streams_pupils(self):
        blue, _ = self.streams()
        t = self.build(view="set", scope="stream", pupil=None, stream=blue, set_type=self.mid)
        self.assertEqual([r["name"] for r in t["rows"]], [self.ann.full_name])
        self.assertEqual(t["context"]["stream"], "Blue")

    def test_the_consolidated_report_keeps_the_streams_apart_and_averages_each(self):
        self.streams()
        t = self.build(view="set", scope="consolidated", pupil=None, class_level=self.p5, set_type=self.mid)
        self.assertEqual([(s["stream"], s["pupils"], s["average"]) for s in t["sections"]], [("Blue", 1, 65.0), ("Green", 1, 45.0)])
        self.assertEqual([r["stream"] for r in t["rows"]], ["Blue", "Green"])
        self.assertEqual({r["name"]: r["position"] for r in t["rows"]}, {self.ann.full_name: 1, self.hana.full_name: 2})   # across the whole class

    def test_a_term_broadsheet_shows_final_results_and_ranks_them(self):
        ExamSession.objects.all().update(status="closed")
        t = self.build(view="term", scope="class", pupil=None, class_level=self.p5)
        self.assertEqual(t["status"], "FINAL")
        rows = {r["name"]: r for r in t["rows"]}
        self.assertEqual((rows[self.ann.full_name]["cells"]["Mathematics"]["value"], rows[self.ann.full_name]["average"]), (76.0, 77.0))
        self.assertEqual(rows[self.hana.full_name]["position"], 2)

    def test_a_subject_filter_narrows_the_report(self):
        t = self.build(view="set", set_type=self.mid, subject=self.english)
        self.assertEqual([r["subject"] for r in t["rows"]], ["English"])

    def test_every_class_of_a_school_with_other_levels_uses_its_own_scheme(self):
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        self.make_scheme(weights=(0, 0, 100, 0), name="Midterm only", level=p6)
        pupil6 = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="S-1", first_name="Six", last_name="Pupil", academic_year=self.year, class_level=p6)
        self.paper(self.mid, {self.math: {pupil6: 50}}, level=p6, name="P6 Midterm")
        t = self.build(view="set", pupil=pupil6, set_type=self.mid)
        self.assertEqual(t["rows"][0]["weight"], 100.0)


# =============================================================== PDF and Excel print the same table ===============================================================

class ConsistencyTests(ReportFixture):
    def setUp(self):
        super().setUp()
        self.all_sets()

    def sheet(self, table):
        ws = load_workbook(io.BytesIO(reports_render.build_xlsx(school=self.school, table=table))).worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        start = next(i for i, r in enumerate(rows) if r and r[0] in ("Subject", "Position"))
        return rows[start], [r for r in rows[start + 1:] if r and r[0] not in (None, "")]

    def pdf_text(self, table):
        return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(reports_render.build_pdf(school=self.school, table=table))).pages)

    def test_the_excel_figures_are_the_tables_figures(self):
        t = self.build(view="term", layout=report_layouts.save_layout(actor=self.admin, layout=None, name="All", kind="custom", set_types=[],
                                                                      fields={"percentage": True, "contribution": True, "weighted_total": True, "grade": True}, column_order=["subject", "components", "weighted_total", "grade"]))
        header, rows = self.sheet(t)
        maths = next(r for r in rows if r[0] == "Mathematics")
        self.assertEqual(maths[header.index("Continuous Contribution")], 8.0)
        self.assertEqual(maths[header.index("Beginning %")], 70.0)
        self.assertEqual(maths[header.index("Weighted total")], 76.0)
        self.assertEqual(maths[header.index("Final / value")], 76.0)

    def test_the_pdf_prints_the_same_figures_as_the_table(self):
        t = self.build(view="term")
        text = self.pdf_text(t)
        for row in t["rows"]:
            for cell in row["set_cells"]:
                self.assertIn(reports_render.cell_text(cell, t["fields"]).split(" ")[0], text)
        self.assertIn("76", text)
        self.assertIn(t["title"].upper().split(":")[0], text)

    def test_an_exam_set_pdf_and_excel_agree(self):
        t = self.build(view="set", set_type=self.end)
        header, rows = self.sheet(t)
        maths = next(r for r in rows if r[0] == "Mathematics")
        self.assertEqual(maths[header.index("End Term Raw")], 90.0)
        self.assertEqual(maths[header.index("End Term Contribution")], 36.0)
        self.assertIn("EXAMINATION SET RESULT", self.pdf_text(t))

    def test_the_broadsheet_pdf_and_excel_agree(self):
        t = self.build(view="set", scope="class", pupil=None, class_level=self.p5, set_type=self.mid)
        header, rows = self.sheet(t)
        ann = next(r for r in rows if r[2] == self.ann.full_name)
        self.assertEqual(ann[header.index("Average")], 65.0)
        self.assertEqual(ann[0], 1)
        text = self.pdf_text(t)
        self.assertIn(self.ann.admission_number, text)
        self.assertIn("65", text)

    def test_the_consolidated_excel_has_a_stream_averages_sheet(self):
        blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        Enrollment.objects.filter(pupil=self.ann).update(stream=blue)
        t = self.build(view="set", scope="consolidated", pupil=None, class_level=self.p5, set_type=self.mid)
        wb = load_workbook(io.BytesIO(reports_render.build_xlsx(school=self.school, table=t)))
        self.assertEqual(wb.sheetnames, ["Results", "Stream averages"])


# =============================================================== layouts, API and permissions ===============================================================

class LayoutTests(ReportFixture):
    def test_a_layout_is_saved_named_validated_and_audited(self):
        layout = report_layouts.save_layout(actor=self.admin, layout=None, name="Mine", kind="custom", set_types=[str(self.ca.id)], fields={"percentage": True},
                                            column_order=["components", "subject"])
        self.assertEqual((layout.set_types, layout.column_order), ([str(self.ca.id)], ["components", "subject"]))
        self.assertTrue(AuditLog.objects.filter(table_name="report_layout", action="create", record_id=str(layout.id)).exists())
        report_layouts.save_layout(actor=self.admin, layout=layout, name="Mine", kind="custom", set_types=[], fields={"percentage": True, "grade": True}, column_order=["subject"], is_active=False)
        layout.refresh_from_db()
        self.assertFalse(layout.is_active)
        update = AuditLog.objects.filter(table_name="report_layout", action="update", record_id=str(layout.id)).first()
        self.assertEqual(update.previous_value["is_active"], True)

    def test_bad_layouts_are_refused(self):
        make = lambda **kw: report_layouts.save_layout(actor=self.admin, layout=None, **{"name": "X", "kind": "custom", "set_types": [], "fields": {"grade": True}, "column_order": [], **kw})
        with self.assertRaisesMessage(ValidationError, "name"):
            make(name=" ")
        with self.assertRaisesMessage(ValidationError, "Unknown report field"):
            make(fields={"nope": True})
        with self.assertRaisesMessage(ValidationError, "Unknown column block"):
            make(column_order=["nope"])
        with self.assertRaisesMessage(ValidationError, "only once"):
            make(column_order=["subject", "subject"])
        with self.assertRaisesMessage(ValidationError, "at least one"):
            make(fields={"grade": False})
        with self.assertRaisesMessage(ValidationError, "does not exist"):
            make(set_types=["00000000-0000-0000-0000-000000000000"])
        make()
        with self.assertRaisesMessage(ValidationError, "already a layout"):
            make()

    def test_starter_layouts_are_made_once_and_not_overwritten(self):
        made = report_layouts.create_starters(actor=self.admin)
        self.assertEqual(sorted(l.name for l in made), ["Examination Broadsheet", "Individual Examination Report", "Term Report Card", "Visitation Day Report"])
        edited = ReportLayout.objects.get(name="Term Report Card")
        edited.fields = {"grade": True}
        edited.save()
        self.assertEqual(report_layouts.create_starters(actor=self.admin), [])
        self.assertEqual(ReportLayout.objects.get(name="Term Report Card").fields, {"grade": True})

    def test_a_layout_changes_what_prints_and_not_the_result(self):
        self.all_sets()
        plain = self.build(view="term")
        narrow = report_layouts.save_layout(actor=self.admin, layout=None, name="Grades only", kind="custom", set_types=[str(self.end.id)], fields={"grade": True}, column_order=["subject", "grade"])
        t = self.build(view="term", layout=narrow)
        self.assertEqual([c["name"] for c in t["components"]], ["End Term"])
        self.assertEqual(t["status"], "INTERIM")         # it shows only part of the scheme, so it is provisional by design
        self.assertEqual(next(r for r in plain["rows"] if r["subject"] == "Mathematics")["value"], 76.0)

    def test_the_column_order_is_respected(self):
        self.all_sets()
        a = report_layouts.save_layout(actor=self.admin, layout=None, name="A", kind="custom", set_types=[], fields={"contribution": True, "grade": True}, column_order=["subject", "components", "grade"])
        b = report_layouts.save_layout(actor=self.admin, layout=None, name="B", kind="custom", set_types=[], fields={"contribution": True, "grade": True}, column_order=["subject", "grade", "components"])
        ha = reports_render._pupil_rows(self.build(view="term", layout=a))[0]
        hb = reports_render._pupil_rows(self.build(view="term", layout=b))[0]
        self.assertEqual((ha[1], ha[-1]), ("Continuous (10)", "Grade"))
        self.assertEqual((hb[1], hb[2]), ("Grade", "Continuous (10)"))


class ReportApiTests(ReportFixture):
    def setUp(self):
        super().setUp()
        self.all_sets()
        self.q = lambda **kw: "?" + "&".join(f"{k}={v}" for k, v in {"term": self.term.id, **kw}.items())

    def as_user(self, user, password):
        return _login(APIClient(), "kjs", user, password)

    def test_the_preview_pdf_and_excel_come_from_one_endpoint(self):
        c = self.as_user("admin", "x")
        url = "/api/v1/assessments/reports/" + self.q(view="set", scope="pupil", pupil=self.ann.id, set_type=self.mid.id)
        j = c.get(url)
        maths = next(r for r in j.data["rows"] if r["subject"] == "Mathematics")
        self.assertEqual((j.status_code, j.data["status"], maths["contribution"]), (200, "EXAM SET RESULT", 18.0))
        pdf = c.get(url + "&output=pdf")
        self.assertEqual((pdf.status_code, pdf["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        xl = c.get(url + "&output=xlsx")
        self.assertEqual(xl.status_code, 200)
        self.assertEqual(load_workbook(io.BytesIO(xl.content)).sheetnames[0], "Results")

    def test_the_api_explains_what_is_missing(self):
        c = self.as_user("admin", "x")
        r = c.get("/api/v1/assessments/reports/" + self.q(view="set", scope="pupil", pupil=self.ann.id))
        self.assertEqual(r.status_code, 400)
        self.assertIn("exam set", str(r.data))

    def test_layouts_have_their_own_endpoints_and_teachers_cannot_change_them(self):
        admin, teacher = self.as_user("admin", "x"), self.as_user("teacher_a", "TeacherPass123!")
        body = {"name": "Via API", "kind": "custom", "set_types": [str(self.ca.id)], "fields_shown": {"percentage": True}, "column_order": ["subject", "components"]}
        self.assertEqual(teacher.post("/api/v1/assessments/report-layouts/", body, format="json").status_code, 403)
        r = admin.post("/api/v1/assessments/report-layouts/", body, format="json")
        self.assertEqual((r.status_code, r.data["name"]), (201, "Via API"))
        self.assertEqual(admin.patch(f"/api/v1/assessments/report-layouts/{r.data['id']}/", {"is_active": False}, format="json").data["is_active"], False)
        self.assertEqual(admin.post("/api/v1/assessments/report-layouts/", {**body, "fields_shown": {"nope": True}}, format="json").status_code, 400)
        self.assertEqual(admin.delete(f"/api/v1/assessments/report-layouts/{r.data['id']}/").status_code, 405)
        self.assertEqual(len(admin.post("/api/v1/assessments/report-layouts/starters/").data), 4)
        self.assertIn("fields", admin.get("/api/v1/assessments/report-layouts/options/").data)

    def test_a_teacher_cannot_print_a_class_they_are_not_class_teacher_of(self):
        teacher = self.as_user("teacher_a", "TeacherPass123!")
        r = teacher.get("/api/v1/assessments/reports/" + self.q(view="term", scope="class", class_level=self.p5.id))
        self.assertEqual(r.status_code, 403)
        consolidated = teacher.get("/api/v1/assessments/reports/" + self.q(view="term", scope="consolidated", class_level=self.p5.id))
        self.assertEqual(consolidated.status_code, 403)
        admin = self.as_user("admin", "x")
        self.assertEqual(admin.get("/api/v1/assessments/reports/" + self.q(view="term", scope="consolidated", class_level=self.p5.id)).status_code, 200)


for _cls in (ReportFixture, WeightedContributionTests, MissingComponentTests, InterimTests, OtherMethodTests, ReportCardTests, ExamSetReportTests, ConsistencyTests, LayoutTests, ReportApiTests):
    for _name in dir(P4.AssessmentAndResultsTestCase):
        if _name.startswith("test"):
            setattr(_cls, _name, None)
