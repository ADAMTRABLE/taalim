"""Phase 39: streams in the bulk marks sheet and in the bulk pupil import."""
import datetime
import io
from decimal import Decimal

from django.core.exceptions import ValidationError
from openpyxl import Workbook, load_workbook

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream
from apps.assessments import marks_import
from apps.assessments.models import Assessment, AssessmentScore
from apps.assessments.services import enter_scores
from apps.imports.models import ImportBatch
from apps.imports.services import CSV_TEMPLATES, commit_import_batch, get_csv_template, parse_and_validate_csv
from apps.pupils.models import Enrollment, Pupil
from apps.pupils.services import admit_pupil
from tests import test_phase4_assessments_timetable as P4

D = Decimal


def xlsx(rows):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class StreamFixture(P4.AssessmentAndResultsTestCase):
    """P5 has two streams (Blue, Green); P4 has one (East); P6 has none."""

    def setUp(self):
        super().setUp()
        Enrollment.objects.filter(pupil=self.pupil).delete()   # the base set-up's pupil has no stream; P5 is streamed here
        self.p4 = ClassLevel.objects.create(school=self.school, name="P4", sequence=4)
        self.p6 = ClassLevel.objects.create(school=self.school, name="P6", sequence=6)
        mk = lambda level, name, year=None: Stream.objects.create(school=self.school, class_level=level, academic_year=year or self.year, name=name)
        self.blue, self.green, self.east = mk(self.p5, "Blue"), mk(self.p5, "Green"), mk(self.p4, "East")
        admit = lambda num, first, level, stream=None: admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number=num, first_name=first,
                                                                   last_name="Test", academic_year=self.year, class_level=level, stream=stream)
        self.ann = admit("B-1", "Ann", self.p5, self.blue)
        self.ben = admit("B-2", "Ben", self.p5, self.blue)
        self.gus = admit("G-1", "Gus", self.p5, self.green)
        self.pam = admit("P6-1", "Pam", self.p6)


# ======================================= bulk marks upload =======================================

class StreamMarksTests(StreamFixture):
    def sheet(self, assessment):
        ws = load_workbook(io.BytesIO(marks_import.build_template(assessment))).worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]

    def paper(self, **kw):
        return Assessment.objects.create(school=self.school, term=self.term, subject=self.math, name="Test", max_score=100, weight_percent=100, assessment_type="continuous", **kw)

    def preview(self, assessment, rows):
        return marks_import.preview(assessment=assessment, filename="m.xlsx", data=xlsx(rows), actor=self.admin)

    HEAD = ["Admission number", "Pupil name", "Class", "Stream", "Mark (out of 100)"]

    # ---- the template ----

    def test_template_shows_class_and_the_assessments_stream(self):
        rows = self.sheet(self.paper(stream=self.blue))
        self.assertEqual(rows[0], self.HEAD)
        self.assertEqual({r[0]: (r[2], r[3]) for r in rows[1:]}, {"B-1": ("P5", "Blue"), "B-2": ("P5", "Blue")})

    def test_a_class_wide_paper_shows_each_pupils_own_stream(self):
        rows = self.sheet(self.paper(class_level=self.p5))
        self.assertEqual({r[0]: r[3] for r in rows[1:]}, {"B-1": "Blue", "B-2": "Blue", "G-1": "Green"})

    def test_a_class_without_streams_says_no_stream(self):
        rows = self.sheet(self.paper(class_level=self.p6))
        self.assertEqual([(r[2], r[3]) for r in rows[1:]], [("P6", "No Stream")])

    def test_existing_marks_are_filled_in(self):
        a = self.paper(stream=self.blue)
        enter_scores(assessment=a, pupil=self.ann, score=D(55), actor=self.admin)
        self.assertEqual({r[0]: r[4] for r in self.sheet(a)[1:]}, {"B-1": 55, "B-2": None})

    # ---- the upload ----

    def test_a_valid_sheet_is_saved(self):
        a = self.paper(stream=self.blue)
        out = marks_import.apply(assessment=a, filename="m.xlsx", actor=self.admin,
                                 data=xlsx([self.HEAD, ["B-1", "Ann", "P5", "Blue", 80], ["B-2", "Ben", "P5", "Blue", "AB"]]))
        self.assertTrue(out["applied"])
        self.assertEqual(AssessmentScore.objects.count(), 2)
        self.assertEqual(out["rows"][0]["stream_name"], "Blue")

    def test_a_pupil_from_another_stream_is_rejected_by_name_and_nothing_is_saved(self):
        a = self.paper(stream=self.blue)
        out = marks_import.apply(assessment=a, filename="m.xlsx", actor=self.admin,
                                 data=xlsx([self.HEAD, ["B-1", "Ann", "P5", "Blue", 80], ["G-1", "Gus", "P5", "Green", 70]]))
        self.assertFalse(out["applied"])
        bad = out["rows"][1]
        self.assertEqual(bad["error"], "Pupil belongs to P5 Green, but this assessment is for P5 Blue.")
        self.assertEqual((bad["class_name"], bad["stream_name"]), ("P5", "Green"))
        self.assertEqual(AssessmentScore.objects.count(), 0)  # the good row is not saved either: all or nothing

    def test_a_pupil_from_another_class_is_named_too(self):
        out = self.preview(self.paper(stream=self.blue), [self.HEAD, ["P6-1", "Pam", "P6", "No Stream", 60]])
        self.assertEqual(out["rows"][0]["error"], "Pupil belongs to P6, but this assessment is for P5 Blue.")

    def test_an_unknown_admission_number_still_says_so(self):
        out = self.preview(self.paper(stream=self.blue), [self.HEAD, ["ZZZ", "Nobody", "P5", "Blue", 60]])
        self.assertIn("not in this class", out["rows"][0]["error"])

    def test_the_uploaded_stream_must_match_the_assessments_stream(self):
        a = self.paper(stream=self.blue)
        out = self.preview(a, [self.HEAD, ["B-1", "Ann", "P5", "Green", 80], ["B-2", "Ben", "P5", "No Stream", 80]])
        self.assertEqual(out["summary"]["error"], 2)
        self.assertEqual(out["rows"][0]["error"], "Uploaded stream Green does not match the assessment stream Blue.")

    def test_the_uploaded_class_must_match_the_assessments_class(self):
        out = self.preview(self.paper(stream=self.blue), [self.HEAD, ["B-1", "Ann", "P4", "Blue", 80]])
        self.assertEqual(out["rows"][0]["error"], "Uploaded class P4 does not match this assessment's class P5.")

    def test_on_a_class_wide_paper_the_stream_must_be_the_pupils_own(self):
        a = self.paper(class_level=self.p5)
        out = self.preview(a, [self.HEAD, ["B-1", "Ann", "P5", "Blue", 80], ["G-1", "Gus", "P5", "Blue", 70]])
        self.assertEqual(out["summary"]["error"], 1)
        self.assertEqual(out["rows"][1]["error"], "Uploaded stream Blue does not match the pupil's stream Green.")

    def test_stream_may_be_written_with_its_class_and_in_any_case(self):
        out = self.preview(self.paper(stream=self.blue), [self.HEAD, ["B-1", "Ann", "p5", "p5 - blue", 80], ["B-2", "Ben", "P5", "BLUE", 80]])
        self.assertEqual(out["summary"]["error"], 0)

    def test_marks_can_still_be_updated(self):
        a = self.paper(stream=self.blue)
        enter_scores(assessment=a, pupil=self.ann, score=D(50), actor=self.admin)
        out = marks_import.apply(assessment=a, filename="m.xlsx", actor=self.admin, data=xlsx([self.HEAD, ["B-1", "Ann", "P5", "Blue", 65]]))
        self.assertEqual((out["applied"], out["rows"][0]["action"]), (True, "change"))
        self.assertEqual(AssessmentScore.objects.get(assessment=a, pupil=self.ann).score, D(65))

    def test_an_older_sheet_without_class_and_stream_is_still_accepted(self):
        out = self.preview(self.paper(stream=self.blue), [["Admission number", "Pupil", "Mark (out of 100)"], ["B-1", "Ann", 80], ["G-1", "Gus", 70]])
        self.assertEqual(out["summary"]["error"], 1)  # Gus is still caught: he is in Green
        self.assertEqual(out["rows"][0]["action"], "new")

    def test_a_class_without_streams_accepts_no_stream(self):
        a = self.paper(class_level=self.p6)
        out = self.preview(a, [self.HEAD, ["P6-1", "Pam", "P6", "No Stream", 60]])
        self.assertEqual(out["summary"]["error"], 0)


# ======================================= bulk pupil import =======================================

HEADER = "admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,stream,admission_date"


class StreamPupilImportTests(StreamFixture):
    def upload(self, *lines, year=None):
        return parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content="\n".join([HEADER, *lines]) + "\n",
                                      school_id=str(self.school.id), actor=self.admin, original_filename="p.csv", academic_year=year)

    def row(self, batch, n):
        return batch.rows.get(row_number=n)

    def reasons(self, batch, n):
        return [e["reason"] for e in self.row(batch, n).errors]

    def test_the_template_has_a_stream_column_in_the_agreed_place(self):
        self.assertEqual(CSV_TEMPLATES[ImportBatch.EntityType.PUPILS], HEADER.split(","))
        self.assertEqual(get_csv_template(ImportBatch.EntityType.PUPILS).strip(), HEADER)

    def test_pupils_go_into_different_streams_and_classes_from_one_file(self):
        batch = self.upload("N-1,Ann,One,,2015-01-01,F,P5,Blue,2026-01-10", "N-2,Ben,Two,,2015-01-01,M,P5,Green,2026-01-10",
                            "N-3,Cat,Three,,2015-01-01,F,P4,East,2026-01-10", "N-4,Dan,Four,,2015-01-01,M,P6,,2026-01-10", year=self.year)
        self.assertEqual(batch.summary["valid_count"], 4)
        commit_import_batch(batch=batch, actor=self.admin, academic_year=self.year)
        place = lambda n: Enrollment.objects.get(pupil__admission_number=n, academic_year=self.year)
        self.assertEqual((place("N-1").class_level, place("N-1").stream), (self.p5, self.blue))
        self.assertEqual((place("N-2").class_level, place("N-2").stream), (self.p5, self.green))
        self.assertEqual((place("N-3").class_level, place("N-3").stream), (self.p4, self.east))
        self.assertEqual((place("N-4").class_level, place("N-4").stream_id), (self.p6, None))

    def test_the_stream_may_be_written_with_the_class_name(self):
        batch = self.upload("N-1,Ann,One,,,,P5,P5 - Blue,", "N-2,Ben,Two,,,,P5,p5 green,", year=self.year)
        self.assertEqual(batch.summary["valid_count"], 2)

    def test_a_stream_that_does_not_exist_is_flagged_and_names_the_real_ones(self):
        batch = self.upload("N-1,Ann,One,,,,P5,North,", year=self.year)
        self.assertEqual(self.reasons(batch, 1), ["no_matching_stream"])
        self.assertIn("Blue, Green", self.row(batch, 1).errors[0]["detail"])

    def test_a_stream_of_another_class_is_rejected(self):
        batch = self.upload("N-1,Ann,One,,,,P5,P4 East,", year=self.year)
        self.assertEqual(self.reasons(batch, 1), ["stream_belongs_to_other_class"])
        self.assertIn("P4", self.row(batch, 1).errors[0]["detail"])

    def test_a_missing_stream_is_flagged_where_the_class_has_streams_and_not_guessed(self):
        batch = self.upload("N-1,Ann,One,,,,P5,,", year=self.year)
        self.assertEqual(self.reasons(batch, 1), ["stream_required"])
        commit_import_batch(batch=batch, actor=self.admin, academic_year=self.year)
        self.assertFalse(Pupil.objects.filter(admission_number="N-1").exists())

    def test_a_class_without_streams_takes_an_empty_stream_and_refuses_a_named_one(self):
        batch = self.upload("N-1,Ann,One,,,,P6,,", "N-2,Ben,Two,,,,P6,Blue,", year=self.year)
        self.assertEqual((self.reasons(batch, 1), self.reasons(batch, 2)), ([], ["no_streams_for_class"]))

    def test_invalid_rows_are_not_imported_but_good_rows_are(self):
        batch = self.upload("N-1,Ann,One,,,,P5,Blue,", "N-2,Ben,Two,,,,P5,North,", "N-3,Cat,Three,,,,P6,,", year=self.year)
        self.assertEqual((batch.summary["valid_count"], batch.summary["flagged_count"]), (2, 1))
        commit_import_batch(batch=batch, actor=self.admin, academic_year=self.year)
        self.assertEqual(sorted(Pupil.objects.filter(admission_number__startswith="N-").values_list("admission_number", flat=True)), ["N-1", "N-3"])
        self.assertEqual(self.row(batch, 2).status, "flagged")

    def test_streams_are_checked_against_the_chosen_academic_year(self):
        year2 = AcademicYear.objects.create(school=self.school, name="2027", start_date=datetime.date(2027, 1, 1), end_date=datetime.date(2027, 12, 31))
        Stream.objects.create(school=self.school, class_level=self.p5, academic_year=year2, name="Blue")   # only Blue exists in 2027
        in_2027 = self.upload("N-1,Ann,One,,,,P5,Blue,", "N-2,Ben,Two,,,,P5,Green,", year=year2)
        self.assertEqual((self.reasons(in_2027, 1), self.reasons(in_2027, 2)), ([], ["no_matching_stream"]))
        commit_import_batch(batch=in_2027, actor=self.admin, academic_year=year2)
        enrol = Enrollment.objects.get(pupil__admission_number="N-1")
        self.assertEqual((enrol.academic_year, enrol.stream.academic_year), (year2, year2))
        self.assertFalse(Pupil.objects.filter(admission_number="N-2").exists())

    def test_committing_to_a_different_year_rechecks_the_stream(self):
        year2 = AcademicYear.objects.create(school=self.school, name="2027", start_date=datetime.date(2027, 1, 1), end_date=datetime.date(2027, 12, 31))
        Stream.objects.create(school=self.school, class_level=self.p5, academic_year=year2, name="Blue")
        batch = self.upload("N-1,Ann,One,,,,P5,Blue,", "N-2,Ben,Two,,,,P5,Green,", year=self.year)   # both fine in the first year
        self.assertEqual(batch.summary["valid_count"], 2)
        done = commit_import_batch(batch=batch, actor=self.admin, academic_year=year2)
        self.assertEqual((done.summary["committed_count"], done.summary["skipped_at_commit"]), (1, 1))
        self.assertEqual(self.row(batch, 2).status, "flagged")
        self.assertFalse(Pupil.objects.filter(admission_number="N-2").exists())

    def test_the_current_year_is_used_when_none_is_chosen(self):
        batch = self.upload("N-1,Ann,One,,,,P5,Blue,")
        self.assertEqual(batch.summary["academic_year"], str(self.year.id))
        self.assertEqual(self.reasons(batch, 1), [])

    def test_a_file_without_a_stream_column_still_imports_classes_without_streams(self):
        csv_text = "admission_number,first_name,last_name,class_level\nN-1,Ann,One,P6\nN-2,Ben,Two,P5\n"
        batch = parse_and_validate_csv(entity_type=ImportBatch.EntityType.PUPILS, csv_content=csv_text, school_id=str(self.school.id), actor=self.admin, academic_year=self.year)
        self.assertEqual((self.reasons(batch, 1), self.reasons(batch, 2)), ([], ["stream_required"]))

    def test_the_stream_name_in_a_placement_error_is_readable(self):
        with self.assertRaises(ValidationError) as ctx:
            admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="X-1", first_name="X", last_name="Y", academic_year=self.year,
                        class_level=self.p6, stream=self.blue)
        self.assertIn("P5 - Blue is not a stream of P6", str(ctx.exception))


for _cls in (StreamFixture, StreamMarksTests, StreamPupilImportTests):
    for _name in dir(P4.AssessmentAndResultsTestCase):
        if _name.startswith("test"):
            setattr(_cls, _name, None)
