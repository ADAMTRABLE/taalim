"""Phase 22 - admissions pipeline: references, duplicates, capacity, waiting list, admit, letter."""
import datetime

from django.core.exceptions import ValidationError

from apps.academics_structure.models import AcademicYear, Stream, Term
from apps.guardians.models import Guardian, PupilGuardian
from apps.pupils import admissions as adm
from apps.pupils.models import AdmissionApplication as App, Enrollment, Pupil
from apps.pupils.services import admit_pupil
from tests import test_phase3_pupils_guardians as P3


class AdmissionsTests(P3.PupilLifecycleTests):
    def setUp(self):
        super().setUp()
        Term.objects.create(school=self.school, academic_year=self.year_2026, name="Term 1", sequence=1, start_date="2026-02-01", end_date="2026-05-01")

    def new(self, first="Joan", last="Namuli", **kw):
        kw.setdefault("desired_class_level", self.p5)
        kw.setdefault("desired_academic_year", self.year_2026)
        return adm.create_application(actor=self.admin, first_name=first, last_name=last, **kw)

    def test_references_and_next_admission_number(self):
        a, b = self.new(), self.new("Peter", "Ouma")
        self.assertNotEqual(a.reference, b.reference)
        year = AcademicYear.objects.get(pk=self.year_2026.pk)
        self.assertEqual(adm.suggest_admission_number(self.school, year), "KJS/26/001")
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="KJS/26/007", first_name="X", last_name="Y",
                    academic_year=self.year_2026, class_level=self.p5)
        self.assertEqual(adm.suggest_admission_number(self.school, year), "KJS/26/008")

    def test_validation(self):
        with self.assertRaises(ValidationError):
            self.new(first=" ")
        with self.assertRaises(ValidationError):
            self.new(date_of_birth=datetime.date.today() + datetime.timedelta(days=3))

    def test_duplicate_application_and_pupil_detection(self):
        self.new(date_of_birth=datetime.date(2015, 3, 3))
        with self.assertRaises(ValidationError) as c:
            self.new(first="Namuli", last="Joan", date_of_birth=datetime.date(2015, 3, 3))
        self.assertTrue(c.exception.duplicates)
        self.new(first="Namuli", last="Joan", date_of_birth=datetime.date(2015, 3, 3), confirm_duplicate=True)
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="A1", first_name="Sam", last_name="Kato",
                    date_of_birth=datetime.date(2014, 1, 1), academic_year=self.year_2026, class_level=self.p5)
        with self.assertRaises(ValidationError):
            self.new("Sam", "Kato", date_of_birth=datetime.date(2014, 1, 1))

    def test_phone_format_match(self):
        self.new(guardian_contact="0700 111 222")
        with self.assertRaises(ValidationError):
            self.new(guardian_contact="+256700111222")

    def test_siblings_not_flagged(self):
        self.new("Joan", "Namuli", guardian_contact="0700111222", date_of_birth=datetime.date(2015, 3, 3))
        self.new("Mark", "Namuli", guardian_contact="0700111222", date_of_birth=datetime.date(2017, 5, 5))

    def test_pipeline_rules(self):
        a = self.new()
        with self.assertRaises(ValidationError):
            adm.move(actor=self.admin, application=a, to="rejected")
        adm.move(actor=self.admin, application=a, to="offered")
        adm.move(actor=self.admin, application=a, to="rejected", reason="No place")
        with self.assertRaises(ValidationError):
            adm.move(actor=self.admin, application=a, to="offered")
        adm.move(actor=self.admin, application=a, to="submitted")
        b = self.new("No", "Class", desired_class_level=None)
        with self.assertRaises(ValidationError):
            adm.move(actor=self.admin, application=b, to="offered")

    def test_full_class_waiting_list_and_seats(self):
        self.p5.capacity = 1
        self.p5.save()
        a, b, c = self.new("A", "One"), self.new("B", "Two"), self.new("C", "Three")
        adm.move(actor=self.admin, application=a, to="offered")
        with self.assertRaises(ValidationError):
            adm.move(actor=self.admin, application=b, to="offered")
        adm.move(actor=self.admin, application=b, to="waitlisted")
        adm.move(actor=self.admin, application=c, to="waitlisted")
        self.assertEqual((adm.waiting_list(b), adm.waiting_list(c)), (1, 2))
        # the offered child may use their own reserved seat
        pupil = adm.admit_from_application(actor=self.admin, application=a, admission_number="Z1", academic_year=self.year_2026, class_level=self.p5, stream=None)
        self.assertEqual(pupil.first_name, "A")
        with self.assertRaises(ValidationError):
            adm.admit_from_application(actor=self.admin, application=b, admission_number="Z2", academic_year=self.year_2026, class_level=self.p5, stream=None)
        self.p5.capacity = 3
        self.p5.save()
        self.assertEqual(adm.seats_left(year=self.year_2026, class_level=self.p5), 2 - 0 - 0 if False else 2)

    def test_stream_capacity(self):
        s = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year_2026, name="Blue", capacity=1)
        a, b = self.new("A", "One"), self.new("B", "Two")
        adm.admit_from_application(actor=self.admin, application=a, admission_number="S1", academic_year=self.year_2026, class_level=None, stream=s)
        with self.assertRaises(ValidationError):
            adm.admit_from_application(actor=self.admin, application=b, admission_number="S2", academic_year=self.year_2026, class_level=None, stream=s)

    def test_admit_creates_pupil_enrolment_guardian_once(self):
        a = self.new("Joan", "Namuli", guardian_name="Rose Namuli", guardian_contact="0700111222", guardian_relationship="mother")
        p = adm.admit_from_application(actor=self.admin, application=a, admission_number="G1", academic_year=self.year_2026, class_level=self.p5, stream=None)
        a.refresh_from_db()
        self.assertEqual(a.status, "accepted")
        self.assertEqual(a.resulting_pupil_id, p.id)
        self.assertEqual(Enrollment.objects.filter(pupil=p).count(), 1)
        self.assertEqual(PupilGuardian.objects.filter(pupil=p).count(), 1)
        sib = self.new("Mark", "Namuli", guardian_name="Rose Namuli", guardian_contact="0700111222")
        adm.admit_from_application(actor=self.admin, application=sib, admission_number="G2", academic_year=self.year_2026, class_level=self.p5, stream=None)
        self.assertEqual(Guardian.objects.count(), 1)
        with self.assertRaises(ValidationError):
            adm.admit_from_application(actor=self.admin, application=a, admission_number="G3", academic_year=self.year_2026, class_level=self.p5, stream=None)

    def test_admit_refuses_lookalike_until_confirmed(self):
        admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="L1", first_name="Joan", last_name="Namuli",
                    date_of_birth=datetime.date(2015, 3, 3), academic_year=self.year_2026, class_level=self.p5)
        a = App.objects.create(school=self.school, prospective_pupil_name="Joan Namuli", first_name="Joan", last_name="Namuli",
                               date_of_birth=datetime.date(2015, 3, 3), desired_class_level=self.p5, desired_academic_year=self.year_2026)
        kw = dict(actor=self.admin, application=a, admission_number="L2", academic_year=self.year_2026, class_level=self.p5, stream=None)
        with self.assertRaises(ValidationError):
            adm.admit_from_application(**kw)
        self.assertEqual(adm.admit_from_application(confirm_duplicate=True, **kw).admission_number, "L2")

    def test_letter_only_after_offer(self):
        from apps.pupils.letter import render_letter
        a = self.new()
        with self.assertRaises(ValidationError):
            render_letter(a)
        adm.move(actor=self.admin, application=a, to="offered")
        name, data = render_letter(a)
        self.assertTrue(data.startswith(b"%PDF"))


for _n in [n for n in dir(P3.PupilLifecycleTests) if n.startswith("test_")]:
    setattr(AdmissionsTests, _n, None)
