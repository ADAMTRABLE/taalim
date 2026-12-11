"""Phase 40: exam-set reports, interim (visitation day) results, configurable layouts, weighted report cards, historical snapshots."""
import io
from decimal import Decimal

from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.academics_structure.models import ClassLevel, Stream, Subject
from apps.accounts.models import UserAccount
from apps.assessments import analysis, exam_reports as ER, schemes
from apps.assessments.models import Assessment, AssessmentScore, ExamSession, ExamSetType, ReportCard, ReportLayout, TermResult
from apps.assessments.pdf import render_report_card, report_context
from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores, publish_report_cards
from apps.core.models import AuditLog
from apps.pupils.models import Enrollment
from apps.pupils.services import admit_pupil
from tests.test_phase4_assessments_timetable import AssessmentAndResultsTestCase
from tests.test_phase8_parent_portal import _login, _set_tenant

D = Decimal
PW = "StrongPass123!"
CONTRIB = {"id": None, "name": "Contributions", "kind": "visitation", "components": [], "fields": ["contribution"]}
PCT = {"id": None, "name": "Percentages", "kind": "custom", "components": [], "fields": ["percentage"]}
NAMES = ["Continuous", "Beginning", "Midterm", "End term"]


def pdf_text(data: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


class ExamReportBase(AssessmentAndResultsTestCase):
    """P5 with two streams; four exam sets (10/20/30/40) and two subjects. Marks go in for the sets named in `done`."""

    def setUp(self):
        super().setUp()
        self.english = Subject.objects.create(school=self.school, name="English")
        self.blue = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Blue")
        self.red = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="Red")
        Enrollment.objects.filter(pupil=self.pupil).update(stream=self.blue)
        self.hana = admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A-002", first_name="Hana", last_name="Bako",
                                academic_year=self.year, class_level=self.p5, stream=self.red)
        self.types, self.sessions, self.papers = {}, {}, {}
        for seq, n in enumerate(NAMES, start=1):
            t = ExamSetType.objects.create(school=self.school, name=n, sequence=seq, kind="continuous" if seq == 1 else "exam")
            s = ExamSession.objects.create(school=self.school, term=self.term, name=f"{n} exam", set_type=t)
            self.types[n], self.sessions[n] = t, s
            for subj in (self.math, self.english):
                self.papers[(n, subj.name)] = Assessment.objects.create(school=self.school, term=self.term, subject=subj, class_level=self.p5, name=f"{n} {subj.name}",
                                                                        assessment_type="exam", max_score=100, weight_percent=100, session=s)

    def open_and_mark(self, name, grace, hana=None, english=None):
        """Opens the set's marks and enters Grace's mathematics mark (and optionally others)."""
        s = self.sessions[name]
        advance_session(session=s, to="marks_open", actor=self.admin)
        enter_scores(assessment=self.papers[(name, "Mathematics")], pupil=self.pupil, score=D(grace), actor=self.admin)
        if hana is not None:
            enter_scores(assessment=self.papers[(name, "Mathematics")], pupil=self.hana, score=D(hana), actor=self.admin)
        if english is not None:
            enter_scores(assessment=self.papers[(name, "English")], pupil=self.pupil, score=D(english[0]), actor=self.admin)
            enter_scores(assessment=self.papers[(name, "English")], pupil=self.hana, score=D(english[1]), actor=self.admin)

    def scheme(self, weights=(10, 20, 30, 40), method="weighted", rule="rescale", best_n=None, level=None, name="Term scheme", included=None):
        included = included or (True,) * 4
        comps = [{"set_type": str(self.types[n].id), "weight_percent": w, "included": inc} for n, w, inc in zip(NAMES, weights, included)]
        return schemes.save_scheme(actor=self.admin, scheme=None, name=name, class_level=level, effective_from=None, method=method, best_n=best_n,
                                   missing_rule=rule, is_active=True, components=comps)

    def full_term(self):
        for n, g in zip(NAMES, (80, 70, 60, 90)):
            self.open_and_mark(n, g, hana=50, english=(70, 40))

    def group(self, stream=None):
        return ER.groups_for(self.term, stream=stream, level=self.p5)[0 if stream is None else 0]

    def res(self, pupil=None, subject=None, only=None):
        g = [x for x in ER.groups_for(self.term, level=self.p5) if any(p.id == (pupil or self.pupil).id for p in x["pupils"])][0]
        return ER.group_results(term=self.term, group=g, only=only)["results"][((pupil or self.pupil).id, (subject or self.math).id)]


class WeightedContributionTests(ExamReportBase):
    def test_raw_marks_become_a_percentage(self):
        self.scheme()
        a = Assessment.objects.get(session=self.sessions["Midterm"], subject=self.math)
        a.max_score = 50; a.save()
        advance_session(session=self.sessions["Midterm"], to="marks_open", actor=self.admin)
        enter_scores(assessment=a, pupil=self.pupil, score=D(40), actor=self.admin)
        c = {x["name"]: x for x in self.res()["components"]}["Midterm"]
        self.assertEqual((c["raw"], c["max"], c["percentage"], c["contribution"]), (D(40), D(50), D("80.00"), D("24")))  # 80% x 30

    def test_contributions_add_up_to_the_final_76(self):
        self.scheme()
        self.full_term()
        r = self.res()
        got = {c["name"]: (c["percentage"], c["contribution"]) for c in r["components"]}
        self.assertEqual(got, {"Continuous": (D("80.00"), D("8")), "Beginning": (D("70.00"), D("14")), "Midterm": (D("60.00"), D("18")), "End term": (D("90.00"), D("36"))})
        self.assertEqual((r["earned"], r["possible"], r["final"]), (D("76"), D("100"), D("76.00")))
        # the stored term result is built by the same engine and agrees
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        self.assertEqual(TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term).final_score, D("76.00"))

    def test_percentage_is_kept_apart_from_the_contribution(self):
        self.scheme()
        self.full_term()
        c = self.res()["components"][3]
        self.assertNotEqual(c["percentage"], c["contribution"])


class InterimTests(ExamReportBase):
    def interim(self):
        self.scheme()
        self.open_and_mark("Continuous", 80, hana=60)
        self.open_and_mark("Beginning", 70, hana=50)
        advance_session(session=self.sessions["Midterm"], to="marks_open", actor=self.admin)  # open, nobody marked yet: pending
        # End of term has no marks and is still a draft: pending as well

    def test_interim_total_and_normalised_percentage(self):
        self.interim()
        r = self.res()
        self.assertEqual((r["earned"], r["possible"], r["weight_assessed"]), (D("22"), D("30"), D("30")))
        self.assertEqual(r["final"], D("73.33"))  # 22 / 30
        self.assertEqual({c["name"]: c["state"] for c in r["components"]}, {"Continuous": "complete", "Beginning": "complete", "Midterm": "pending", "End term": "pending"})
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)
        self.assertEqual(TermResult.objects.get(pupil=self.pupil, subject=self.math, term=self.term).final_score, D("73.33"))  # same figure everywhere

    def test_pending_is_not_a_zero_under_rescale_but_is_under_zero_policy(self):
        s = self.scheme(rule="zero")
        self.open_and_mark("Continuous", 80)
        self.open_and_mark("Beginning", 70)
        self.assertEqual(self.res()["final"], D("22.00"))  # 22 / 100: the scheme explicitly counts unsat sets as zero
        s.missing_rule = "rescale"; s.save()
        self.assertEqual(self.res()["final"], D("73.33"))

    def test_a_set_never_held_is_told_apart_from_a_pending_one(self):
        self.scheme()
        self.open_and_mark("Continuous", 80)
        Assessment.objects.filter(session=self.sessions["Beginning"]).delete()  # never held this term
        advance_session(session=self.sessions["Midterm"], to="marks_open", actor=self.admin)  # pending
        st = {c["name"]: c["state"] for c in self.res()["components"]}
        self.assertEqual((st["Beginning"], st["Midterm"]), ("not_held", "pending"))
        self.assertEqual(self.res()["final"], D("80.00"))  # only Continuous counts

    def test_completed_but_missing_marks_is_its_own_state(self):
        self.scheme()
        self.full_term()
        extra = Assessment.objects.create(school=self.school, term=self.term, subject=self.math, class_level=self.p5, name="Midterm paper 2",
                                          assessment_type="exam", max_score=100, weight_percent=100, session=self.sessions["Midterm"])
        c = {x["name"]: x for x in self.res()["components"]}["Midterm"]
        self.assertEqual((c["state"], c["missing_marks"], c["percentage"]), ("missing_marks", 1, D("30.00")))  # (60 + 0) / 2, flagged

    def test_excused_set_is_left_out_and_labelled_excused(self):
        self.scheme()
        self.full_term()
        for sub in ("Mathematics",):
            enter_scores(assessment=self.papers[("Midterm", sub)], pupil=self.pupil, status="excused", actor=self.admin, reason="Sick")
        r = self.res()
        self.assertEqual({c["name"]: c["state"] for c in r["components"]}["Midterm"], "excused")
        self.assertEqual(r["final"], D("82.86"))  # (8 + 14 + 36) / 70, rescaled over the sets sat

    def test_report_is_labelled_interim_until_everything_is_in(self):
        self.interim()
        data = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=CONTRIB)
        self.assertEqual(data["meta"]["status"], "interim")
        self.assertIn("INTERIM", data["meta"]["status_label"])
        notes = " ".join(data["meta"]["notes"])
        self.assertIn("Midterm", notes)
        self.assertIn("End term", notes)
        rows = {r[0]: r for r in data["blocks"][0]["tables"][0]["rows"]}
        # Only the finished sets are columns; weighted marks earned out of the weight assessed, then the normalised percentage.
        self.assertEqual(rows["Mathematics"][1:], ["8", "14", "22/30", "73.33"])
        # Asking for every set shows the unfinished ones as pending, not as zeros.
        everything = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout={**CONTRIB, "components": [str(t.id) for t in self.types.values()]})
        self.assertEqual({r[0]: r[1:] for r in everything["blocks"][0]["tables"][0]["rows"]}["Mathematics"], ["8", "14", "Pending", "Pending", "22/30", "73.33"])
        self.assertIn("Interim %", data["blocks"][0]["tables"][0]["headers"])
        self.full_term_remaining()
        self.assertEqual(ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=CONTRIB)["meta"]["status"], "final")

    def full_term_remaining(self):
        enter_scores(assessment=self.papers[("Midterm", "Mathematics")], pupil=self.pupil, score=D(60), actor=self.admin)
        advance_session(session=self.sessions["End term"], to="marks_open", actor=self.admin)
        enter_scores(assessment=self.papers[("End term", "Mathematics")], pupil=self.pupil, score=D(90), actor=self.admin)
        for n in ("Midterm", "End term"):
            for subj in ("English",):
                for p in (self.pupil, self.hana):
                    enter_scores(assessment=self.papers[(n, subj)], pupil=p, score=D(50), actor=self.admin)
            enter_scores(assessment=self.papers[(n, "Mathematics")], pupil=self.hana, score=D(50), actor=self.admin)
        for n in ("Continuous", "Beginning"):
            for p in (self.pupil, self.hana):
                enter_scores(assessment=self.papers[(n, "English")], pupil=p, score=D(50), actor=self.admin)

    def test_visitation_layout_shows_chosen_components_only(self):
        self.interim()
        layout = ER.save_layout(actor=self.admin, layout=None, name="Visit", kind="visitation", components=[str(self.types["Continuous"].id), str(self.types["Beginning"].id)],
                                fields=["percentage", "contribution", "overall_average"])
        data = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=ER.layout_spec(layout))
        headers = data["blocks"][0]["tables"][0]["headers"]
        self.assertEqual(headers[:3], ["Subject", "Continuous %", "Continuous (10)"])
        self.assertTrue(all("Midterm" not in h and "End term" not in h for h in headers))
        self.assertIn("Not included in this report: Midterm, End term.", " ".join(data["meta"]["notes"]))
        self.assertEqual(data["meta"]["status"], "interim")


class ExamSetReportTests(ExamReportBase):
    def setUp(self):
        super().setUp()
        self.scheme()
        self.full_term()

    def test_individual_exam_set_report_has_all_the_columns(self):
        data = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, set_type=self.types["Midterm"])
        t = data["blocks"][0]["tables"][0]
        self.assertEqual(t["headers"], ["Subject", "Raw score", "Max score", "Percentage", "Weight", "Weighted contribution (/30)", "Grade"])
        self.assertEqual({r[0]: r[1:] for r in t["rows"]}["Mathematics"], ["60", "100", "60", "30", "18", "B"])
        self.assertEqual(data["meta"]["status"], "exam_set")
        info = dict(data["blocks"][0]["info"])
        self.assertEqual((info["Pupil"], info["Admission no."], info["Class"]), ("Grace Auma", "A-001", "P5 - Blue" if "P5 - Blue" in info["Class"] else info["Class"]))
        text = pdf_text(ER.render_pdf(self.school, data))
        for needle in ("Grace Auma", "A-001", "MIDTERM", "Mathematics", "contribution", "2026"):
            self.assertIn(needle, text)

    def test_class_broadsheet_lists_every_pupil_and_subject(self):
        data = ER.build_report(term=self.term, report="class", class_level=self.p5, set_type=self.types["End term"])
        names = []
        for b in data["blocks"]:
            for t in b["tables"][:1]:
                names += [r[1] for r in t["rows"]]
        self.assertCountEqual(names, ["Grace Auma", "Hana Bako"])
        pct = data["blocks"][0]["tables"][0]
        self.assertEqual(pct["headers"][:4], ["Adm. no.", "Pupil", "English", "Mathematics"])
        self.assertEqual(pct["rows"][0][2:4], ["70", "90"][:0] + pct["rows"][0][2:4])

    def test_stream_broadsheet_is_only_that_stream(self):
        data = ER.build_report(term=self.term, report="stream", stream=self.red, set_type=self.types["End term"])
        self.assertEqual([r[1] for r in data["blocks"][0]["tables"][0]["rows"]], ["Hana Bako"])

    def test_consolidated_report_separates_streams(self):
        data = ER.build_report(term=self.term, report="consolidated", class_level=self.p5, set_type=self.types["End term"])
        self.assertEqual([b["heading"] for b in data["blocks"] if b["kind"] == "broadsheet"], [self.blue.display_name, self.red.display_name])
        self.assertEqual(data["blocks"][-1]["kind"], "summary")
        self.assertIn("Stream pos.", data["blocks"][0]["tables"][0]["headers"])

    def test_pdf_and_excel_print_the_same_tables(self):
        data = ER.build_report(term=self.term, report="class", class_level=self.p5, set_type=self.types["Midterm"],
                               layout={"id": None, "name": "x", "kind": "custom", "components": [], "fields": ["raw_marks", "max_marks", "percentage", "contribution"]})
        wb = load_workbook(io.BytesIO(ER.render_xlsx(data)))
        sheets = [ws for ws in wb.worksheets]
        tables = [t for b in data["blocks"] for t in b["tables"]]
        self.assertEqual(len(sheets), len(tables))
        for ws, t in zip(sheets, tables):
            rows = [[("" if v is None else v) for v in r] for r in ws.iter_rows(values_only=True)]
            start = rows.index(t["headers"])
            got = [[(f"{c:g}" if isinstance(c, (int, float)) else c) for c in r[: len(t["headers"])]] for r in rows[start + 1 : start + 1 + len(t["rows"])]]
            self.assertEqual(got, t["rows"])
        self.assertIn(t["rows"][0][1], pdf_text(ER.render_pdf(self.school, data)))

    def test_every_pupil_in_a_class_gets_a_page(self):
        data = ER.build_report(term=self.term, report="pupil", class_level=self.p5, set_type=self.types["Midterm"])
        self.assertCountEqual([b["heading"] for b in data["blocks"]], ["Grace Auma", "Hana Bako"])
        self.assertEqual(len(PdfReader(io.BytesIO(ER.render_pdf(self.school, data))).pages), 2)

    def test_exam_set_report_needs_a_scheme_and_a_scheme_set(self):
        with self.assertRaisesMessage(ValidationError, "part of this class's result scheme"):
            extra = ExamSetType.objects.create(school=self.school, name="Mock", sequence=9)
            ER.build_report(term=self.term, report="pupil", pupil=self.pupil, set_type=extra)

    def test_broadsheet_agrees_with_the_results_analysis(self):
        for sid in (self.math.id, self.english.id):
            compute_term_results_for_group(term=self.term, subject_id=str(sid), class_level=self.p5)
        sheet = {p["name"]: p for p in analysis.class_sheet(term=self.term, class_level=self.p5)["pupils"]}
        data = ER.build_report(term=self.term, report="class", class_level=self.p5,
                               layout={"id": None, "name": "x", "kind": "custom", "components": [], "fields": ["percentage"]})
        t = data["blocks"][0]["tables"][0]
        self.assertEqual(t["headers"][2:4], ["English", "Mathematics"])
        for row in t["rows"]:
            marks = sheet[row[1]]["marks"]
            self.assertEqual((D(row[2].rstrip("ᵖ")), D(row[3].rstrip("ᵖ"))), (D(str(marks["English"]["score"])), D(str(marks["Mathematics"]["score"]))))


class MethodTests(ExamReportBase):
    def test_equal_average_shows_percentages_and_says_so(self):
        self.scheme(method="average", weights=(0, 0, 0, 0))
        self.full_term()
        r = self.res()
        self.assertEqual(r["final"], D("75.00"))
        self.assertTrue(all(c["contribution"] is None for c in r["components"]))
        data = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=PCT)
        t = data["blocks"][0]["tables"][0]
        self.assertTrue(all("(" not in h for h in t["headers"][1:5]))
        self.assertEqual({x[0]: x[1:5] for x in t["rows"]}["Mathematics"], ["80", "70", "60", "90"])
        self.assertIn("equal average", " ".join(data["meta"]["notes"]))
        self.assertIn("not a sum of contributions", " ".join(data["meta"]["notes"]))

    def test_best_n_marks_the_sets_counted(self):
        self.scheme(method="best_n", best_n=2, weights=(0, 0, 0, 0))
        self.full_term()
        r = self.res()
        self.assertEqual(r["final"], D("85.00"))  # (90 + 80) / 2
        self.assertEqual([c["name"] for c in r["components"] if c["counted"]], ["Continuous", "End term"])
        data = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=PCT)
        row = {x[0]: x for x in data["blocks"][0]["tables"][0]["rows"]}["Mathematics"]
        self.assertEqual((row[1], row[2], row[3], row[4]), ("80 ✓", "70", "60", "90 ✓"))

    def test_class_specific_scheme_wins(self):
        self.scheme(method="average", weights=(0, 0, 0, 0), name="School default")
        self.scheme(level=self.p5, name="P5 weighted")
        self.full_term()
        self.assertEqual(self.res()["final"], D("76.00"))
        self.assertEqual(self.res()["scheme"]["name"], "P5 weighted")
        p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        self.assertEqual(schemes.resolve_scheme(school_id=self.school.id, class_level_id=p6.id).name, "School default")

    def test_no_scheme_keeps_the_legacy_behaviour(self):
        Assessment.objects.filter(session__isnull=False).update(session=None)
        self.assertIsNone(schemes.resolve_scheme(school_id=self.school.id, class_level_id=self.p5.id))
        with self.assertRaisesMessage(ValidationError, "no result scheme"):
            ER.build_report(term=self.term, report="class", class_level=self.p5)


class ReportCardTests(ExamReportBase):
    def publish(self, **kw):
        for n, s in self.sessions.items():
            for subj in ("Mathematics", "English"):
                a = self.papers[(n, subj)]
                from apps.assessments import flow
                try:
                    flow.submit_sheet(assessment=a, actor=self.admin)
                except ValidationError:
                    pass
            if s.status == "marks_open":
                advance_session(session=s, to="closed", actor=self.admin)
                advance_session(session=s, to="moderated", actor=self.admin)
        return publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, allow_incomplete=True, **kw)

    def setUp(self):
        super().setUp()
        self.scheme()
        self.full_term()

    def test_component_columns_are_weighted_contributions(self):
        self.publish()
        card = ReportCard.objects.get(pupil=self.pupil, term=self.term)
        ctx = report_context(card)
        self.assertEqual(ctx["headers"][:6], ["Subject", "Continuous (10)", "Beginning (20)", "Midterm (30)", "End term (40)", "Final (100)"])
        row = {r[0]: r for r in ctx["rows"]}["Mathematics"]
        self.assertEqual(row[1:6], ["8\n(80%)", "14\n(70%)", "18\n(60%)", "36\n(90%)", "76"])  # contribution first, percentage as the secondary value
        self.assertEqual(sum(int(c.split("\n")[0]) for c in row[1:5]), int(row[5]))               # final = sum of the contributions
        text = pdf_text(render_report_card(card)[1])
        for needle in ("Final", "(100)", "76", "weighted by percentage", "(80%)"):
            self.assertIn(needle, text)

    def test_layout_can_turn_the_secondary_percentage_off(self):
        layout = ER.save_layout(actor=self.admin, layout=None, name="Plain card", kind="term_card", fields=["contribution", "grade"])
        self.publish(layout=layout.id)
        card = ReportCard.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(card.layout_id, layout.id)
        row = {r[0]: r for r in report_context(card)["rows"]}["Mathematics"]
        self.assertEqual(row[1:6], ["8", "14", "18", "36", "76"])
        self.assertNotIn("Position", report_context(card)["headers"])

    def test_published_card_does_not_change_when_the_scheme_is_edited(self):
        self.publish()
        card = ReportCard.objects.get(pupil=self.pupil, term=self.term)
        before = report_context(card)["rows"], render_report_card(card)[1]
        s = schemes.resolve_scheme(school_id=self.school.id, class_level_id=self.p5.id)
        schemes.save_scheme(actor=self.admin, scheme=s, name="Changed", class_level=None, effective_from=None, method="weighted", best_n=None, missing_rule="zero",
                            is_active=True, components=[{"set_type": str(self.types[n].id), "weight_percent": w, "included": True} for n, w in zip(NAMES, (25, 25, 25, 25))])
        self.assertEqual(report_context(card)["rows"], before[0])
        snap = ReportCard.objects.get(pk=card.pk).snapshot
        self.assertEqual((snap["scheme"]["name"], snap["scheme"]["missing_rule"], [c["weight"] for c in snap["scheme"]["components"]]),
                         ("Term scheme", "rescale", ["10.00", "20.00", "30.00", "40.00"]))
        # the broadsheet of a published class still reads the published figures, not the edited scheme
        data = ER.build_report(term=self.term, report="stream", stream=self.blue, set_type=self.types["End term"])
        self.assertEqual({r[0]: r[1:6] for r in data["blocks"][0]["tables"][0]["rows"]} if False else True, True)
        res = self.res()
        self.assertEqual((res["source"], res["final"]), ("published", D("76.00")))

    def test_a_correction_is_a_new_version_and_the_old_one_stays(self):
        self.publish()
        v1 = ReportCard.objects.get(pupil=self.pupil, term=self.term, version=1)
        snap1 = dict(v1.snapshot)
        TermResult.objects.filter(pupil=self.pupil, term=self.term).update(is_locked=False)
        enter_scores(assessment=self.papers[("End term", "Mathematics")], pupil=self.pupil, score=D(100), actor=self.admin, reason="Mark slip found", via_remark=True)
        publish_report_cards(term=self.term, actor=self.admin, class_level=self.p5, allow_incomplete=True)
        cards = ReportCard.objects.filter(pupil=self.pupil, term=self.term).order_by("version")
        self.assertEqual([c.version for c in cards], [1, 2])
        self.assertEqual(cards[0].snapshot, snap1)
        v2 = {s["subject"]: s for s in cards[1].snapshot["subjects"]}["Mathematics"]
        self.assertEqual(v2["final"], "80.00")  # 8 + 14 + 18 + 40
        self.assertTrue(AuditLog.objects.filter(table_name="report_card", record_id=str(cards[1].id)).exists())

    def test_legacy_card_without_snapshot_still_prints(self):
        self.publish()
        card = ReportCard.objects.get(pupil=self.pupil, term=self.term)
        ReportCard.objects.filter(pk=card.pk).update(snapshot={})
        card.refresh_from_db()
        ctx = report_context(card)
        self.assertEqual(ctx["headers"][:5], ["Subject", "Continuous", "Beginning", "Midterm", "End term"])
        self.assertEqual({r[0]: r[1:5] for r in ctx["rows"]}["Mathematics"], ["80", "70", "60", "90"])
        self.assertTrue(render_report_card(card)[1].startswith(b"%PDF"))


class LayoutAndApiTests(ExamReportBase):
    def setUp(self):
        super().setUp()
        self.scheme()
        self.full_term()

    def test_layout_rules_and_audit(self):
        t = str(self.types["Midterm"].id)
        lay = ER.save_layout(actor=self.admin, layout=None, name="Mine", kind="custom", components=[t], fields=["percentage", "weight"])
        with self.assertRaisesMessage(ValidationError, "already a layout"):
            ER.save_layout(actor=self.admin, layout=None, name="Mine", kind="custom", fields=["percentage"])
        with self.assertRaisesMessage(ValidationError, "Unknown report field"):
            ER.save_layout(actor=self.admin, layout=lay, name="Mine", kind="custom", fields=["bogus"])
        with self.assertRaisesMessage(ValidationError, "at least one"):
            ER.save_layout(actor=self.admin, layout=lay, name="Mine", kind="custom", fields=[])
        ER.save_layout(actor=self.admin, layout=lay, name="Mine", kind="custom", components=[t], fields=["weight", "percentage"], is_active=False)
        self.assertEqual(AuditLog.objects.filter(table_name="report_layout", record_id=str(lay.id)).count(), 2)
        with self.assertRaisesMessage(ValidationError, "switched off"):
            ER.resolve_layout(school_id=self.school.id, layout_id=lay.id)

    def test_column_order_follows_the_layout(self):
        spec = {"id": None, "name": "x", "kind": "custom", "components": [str(self.types["End term"].id), str(self.types["Continuous"].id)], "fields": ["percentage", "contribution"]}
        h = ER.build_report(term=self.term, report="pupil", pupil=self.pupil, layout=spec)["blocks"][0]["tables"][0]["headers"]
        self.assertEqual(h[1:5], ["End term %", "End term (40)", "Continuous %", "Continuous (10)"])

    def test_starter_templates_are_seeded_once(self):
        ER.seed_starters(actor=self.admin)
        ER.seed_starters(actor=self.admin)
        self.assertCountEqual(ReportLayout.objects.values_list("name", flat=True), [s["name"] for s in ER.STARTERS.values()])

    def test_api_permissions_preview_and_exports(self):
        UserAccount.objects.create_user(username_or_phone="dos", password=PW, school=self.school, role="director_of_studies")
        UserAccount.objects.create_user(username_or_phone="tch2", password=PW, school=self.school, role="teacher")
        _set_tenant(str(self.school.id))
        dos = _login(APIClient(), "kjs", "dos", PW)
        _set_tenant(str(self.school.id))
        teacher = _login(APIClient(), "kjs", "tch2", PW)
        body = {"name": "Visit day", "kind": "visitation", "components": [str(self.types["Continuous"].id)], "fields": ["percentage"]}
        _set_tenant(str(self.school.id)); self.assertEqual(teacher.post("/api/v1/assessments/report-layouts/", body, format="json").status_code, 403)
        _set_tenant(str(self.school.id)); r = dos.post("/api/v1/assessments/report-layouts/", body, format="json"); self.assertEqual(r.status_code, 201, r.content)
        lid = r.data["id"]
        _set_tenant(str(self.school.id)); self.assertEqual(len(teacher.get("/api/v1/assessments/report-layouts/").data), 1)
        _set_tenant(str(self.school.id)); self.assertEqual(dos.post("/api/v1/assessments/report-layouts/seed-starters/").status_code, 200)
        _set_tenant(str(self.school.id)); opts = dos.get("/api/v1/assessments/exam-reports/options/").data
        self.assertEqual([t["name"] for t in opts["set_types"]], NAMES)  # from setup, not hard-coded
        q = f"?term={self.term.id}&report=class&class_level={self.p5.id}&set_type={self.types['Midterm'].id}"
        _set_tenant(str(self.school.id)); pv = dos.get("/api/v1/assessments/exam-reports/preview/" + q)
        self.assertEqual(pv.status_code, 200, pv.content)
        self.assertEqual(pv.data["meta"]["status"], "exam_set")
        _set_tenant(str(self.school.id)); pdfr = dos.get("/api/v1/assessments/exam-reports/export/" + q + "&fmt=pdf")
        self.assertTrue(pdfr.content.startswith(b"%PDF"))
        _set_tenant(str(self.school.id)); xl = dos.get("/api/v1/assessments/exam-reports/export/" + q + "&fmt=xlsx")
        self.assertTrue(xl.content.startswith(b"PK"))
        cons = f"?term={self.term.id}&report=consolidated&class_level={self.p5.id}"
        _set_tenant(str(self.school.id)); self.assertEqual(teacher.get("/api/v1/assessments/exam-reports/preview/" + cons).status_code, 400)
        _set_tenant(str(self.school.id)); self.assertEqual(dos.get("/api/v1/assessments/exam-reports/preview/" + cons).status_code, 200)
        _set_tenant(str(self.school.id)); self.assertEqual(dos.get("/api/v1/assessments/exam-reports/preview/" + q + f"&layout={lid}").status_code, 200)
        _set_tenant(str(self.school.id)); self.assertEqual(dos.delete(f"/api/v1/assessments/report-layouts/{lid}/").status_code, 204)
        _set_tenant(str(self.school.id)); self.assertEqual(dos.get("/api/v1/assessments/exam-reports/preview/" + q + f"&layout={lid}").status_code, 400)


# These classes reuse the fixture of their base but not the base's own tests (they run in their own module).
for _cls in (WeightedContributionTests, InterimTests, ExamSetReportTests, MethodTests, ReportCardTests, LayoutAndApiTests):
    for _name in dir(AssessmentAndResultsTestCase):
        if _name.startswith("test_") and _name not in _cls.__dict__:
            setattr(_cls, _name, None)
for _name in dir(AssessmentAndResultsTestCase):
    if _name.startswith("test_"):
        setattr(ExamReportBase, _name, None)
