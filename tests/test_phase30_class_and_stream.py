"""A stream never stands alone: it is always shown, stored and validated together with its class ("P7 - Blue")."""
from datetime import date

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.academics_structure.models import Stream
from apps.pupils.models import Enrollment
from apps.pupils.services import admit_pupil, promote_enrollment
from tests import test_phase8_parent_portal as P8
from tests.test_phase8_parent_portal import _login, _set_tenant


class ClassAndStreamTests(P8.ParentPortalTests):
    def test_label_and_name_cleaning(self):
        _set_tenant(str(self.school.id))
        for typed in ("Red", "P5 Red", "p5 - red", "P5-Red"):
            self.assertEqual(Stream.clean_name("P5", typed).lower(), "red")
        s = Stream.objects.create(school=self.school, class_level=self.p5, academic_year=self.year, name="P5 - Green")
        self.assertEqual(s.name, "Green")
        self.assertEqual(s.label, "P5 - Green")

    def test_api_returns_label_and_refuses_duplicates(self):
        staff = _login(APIClient(), "kjs", "admin", "StrongPass123!")
        r = staff.post("/api/v1/academics/streams/", {"class_level": str(self.p5.id), "academic_year": str(self.year.id), "name": "P5 Blue"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already exists", str(r.json()))
        r = staff.post("/api/v1/academics/streams/", {"class_level": str(self.p5.id), "academic_year": str(self.year.id), "name": "P5 - Yellow"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["name"], r.json()["label"]), ("Yellow", "P5 - Yellow"))

    def test_enrollment_always_stores_the_class(self):
        _set_tenant(str(self.school.id))
        e = Enrollment.objects.get(pupil=self.amina, status="active")
        self.assertEqual(e.stream_id, self.blue.id)
        self.assertEqual(e.class_level_id, self.p5.id)
        self.assertEqual(e.label, "P5 - Blue")

    def test_streamed_class_requires_a_stream(self):
        _set_tenant(str(self.school.id))
        with self.assertRaises(ValidationError) as cm:
            admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="Z-1", first_name="No", last_name="Stream",
                        academic_year=self.year, class_level=self.p5, admission_date=date(2026, 2, 1))
        self.assertIn("P5 - Blue", " ".join(cm.exception.messages))
        other = type(self.p5).objects.exclude(id=self.p5.id).first()
        if other is not None:
            with self.assertRaises(ValidationError):
                admit_pupil(school_id=str(self.school.id), actor=self.admin, admission_number="Z-2", first_name="Wrong", last_name="Pair",
                            academic_year=self.year, class_level=other, stream=self.blue, admission_date=date(2026, 2, 1))


for _n in [n for n in dir(P8.ParentPortalTests) if n.startswith("test_")]:
    setattr(ClassAndStreamTests, _n, None)
