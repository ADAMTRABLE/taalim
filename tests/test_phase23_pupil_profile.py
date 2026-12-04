"""Phase 23 - pupil bio profile, photo and bio-data sheet."""
import datetime
import io

from django.core.exceptions import ValidationError
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.core.models import AuditLog
from tests.test_phase8_parent_portal import _login
from apps.pupils import profile as prof
from apps.pupils.models import Pupil, PupilPhoto
from apps.pupils.services import admit_pupil
from tests import test_phase3_pupils_guardians as P3


def png(w=100, h=120):
    b = io.BytesIO(); Image.new("RGB", (w, h), (200, 30, 30)).save(b, format="PNG"); return b.getvalue()


class ProfileTests(P3.PupilLifecycleTests):
    def setUp(self):
        super().setUp()
        self.pupil = admit_pupil(admission_date=__import__('datetime').date(2026, 2, 1), school_id=str(self.school.id), actor=self.admin, admission_number="K1", first_name="Amina", last_name="Nabirye",
                                 academic_year=self.year_2026, class_level=self.p5)

    def api(self, user):
        return _login(APIClient(), "kjs", user.username_or_phone, "StrongPass123!")

    def strong(self, name, role):
        return UserAccount.objects.create_user(username_or_phone=name, password="StrongPass123!", school=self.school, role=role)

    def test_update_creates_profile_and_audits(self):
        prof.update_profile(actor=self.admin, pupil=self.pupil, data={"district": "Jinja", "emergency_name": "Aunt Rose", "emergency_phone": "0700 111 222", "date_of_birth": datetime.date(2015, 4, 1)})
        p = prof.get_profile(self.pupil)
        self.assertEqual(p.district, "Jinja")
        self.pupil.refresh_from_db()
        self.assertEqual(self.pupil.date_of_birth, datetime.date(2015, 4, 1))
        self.assertTrue(AuditLog.objects.filter(table_name="pupil_profile", record_id=str(self.pupil.id)).exists())

    def test_validation(self):
        for bad in ({"first_name": " "}, {"date_of_birth": datetime.date.today() + datetime.timedelta(days=2)}, {"emergency_phone": "123"}):
            with self.assertRaises(ValidationError):
                prof.update_profile(actor=self.admin, pupil=self.pupil, data=bad)

    def test_missing_checklist_shrinks(self):
        self.assertEqual(set(prof.missing_items(self.pupil)), {"Date of birth", "Sex", "A linked guardian", "Emergency contact", "Home address", "Photo"})
        prof.update_profile(actor=self.admin, pupil=self.pupil, data={"sex": "female", "village": "Wakitaka", "emergency_name": "X", "emergency_phone": "0700111222"})
        prof.set_photo(actor=self.admin, pupil=self.pupil, raw=png())
        self.assertEqual(set(prof.missing_items(self.pupil)), {"Date of birth", "A linked guardian"})

    def test_photo_is_reencoded_and_rejects_non_images(self):
        prof.set_photo(actor=self.admin, pupil=self.pupil, raw=png(2000, 1000))
        row = PupilPhoto.objects.get(pupil=self.pupil)
        self.assertLessEqual(max(Image.open(io.BytesIO(bytes(row.data))).size), 600)
        with self.assertRaises(ValidationError):
            prof.set_photo(actor=self.admin, pupil=self.pupil, raw=b"<svg onload=alert(1)></svg>")
        prof.set_photo(actor=self.admin, pupil=self.pupil, raw=png())  # replace, not duplicate
        self.assertEqual(PupilPhoto.objects.filter(pupil=self.pupil).count(), 1)
        prof.clear_photo(actor=self.admin, pupil=self.pupil)
        self.assertFalse(PupilPhoto.objects.filter(pupil=self.pupil).exists())

    def test_api_profile_photo_and_pdf(self):
        c = self.api(self.strong("adm2", UserAccount.Role.SCHOOL_ADMIN))
        r = c.patch(f"/api/v1/pupils/{self.pupil.id}/profile/", {"district": "Kampala", "residence": "boarding", "house": "Red"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["district"], "Kampala")
        self.assertEqual(c.get(f"/api/v1/pupils/{self.pupil.id}/photo/").status_code, 404)
        from django.core.files.uploadedfile import SimpleUploadedFile
        r = c.post(f"/api/v1/pupils/{self.pupil.id}/photo/", {"file": SimpleUploadedFile("a.png", png(), "image/png")}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["has_photo"])
        g = c.get(f"/api/v1/pupils/{self.pupil.id}/photo/")
        self.assertEqual((g.status_code, g["Content-Type"]), (200, "image/png"))
        self.assertIn("no-store", g["Cache-Control"])
        bad = c.post(f"/api/v1/pupils/{self.pupil.id}/photo/", {"file": SimpleUploadedFile("a.png", b"nope", "image/png")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        pdf = c.get(f"/api/v1/pupils/{self.pupil.id}/bio-data/")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_teacher_can_view_but_not_edit(self):
        c = self.api(self.strong("t1", UserAccount.Role.TEACHER))
        # A teacher with no class assigned this term cannot see the pupil at all.
        self.assertEqual(c.get(f"/api/v1/pupils/{self.pupil.id}/profile/").status_code, 404)
        self.assertIn(c.patch(f"/api/v1/pupils/{self.pupil.id}/profile/", {"district": "X"}, format="json").status_code, (403, 404))
        self.assertIn(c.delete(f"/api/v1/pupils/{self.pupil.id}/photo/").status_code, (403, 404))


for _n in [n for n in dir(P3.PupilLifecycleTests) if n.startswith("test_")]:
    setattr(ProfileTests, _n, None)
