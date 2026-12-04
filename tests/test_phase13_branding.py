"""School branding: uploaded logo / letterhead, accent colour, footer notes; applied to receipts and report cards."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.branding.models import SchoolBranding
from apps.core.models import AuditLog
from apps.payments.services import record_payment
from tests import test_phase8_parent_portal as _p8
from tests.test_phase12_credit_and_pdfs import pdf_text

_login, _set_tenant, ParentPortalTests = _p8._login, _p8._set_tenant, _p8.ParentPortalTests


def png(w=200, h=100, color=(200, 30, 30), **save):
    buf = io.BytesIO(); Image.new("RGB", (w, h), color).save(buf, "PNG", **save); return buf.getvalue()


def upload(name, data, ctype="image/png"):
    return {"file": SimpleUploadedFile(name, data, content_type=ctype)}


class BrandingTests(TestCase):
    setUpTestData = classmethod(ParentPortalTests.setUpTestData.__func__)
    setUp = ParentPortalTests.setUp

    def admin_client(self):
        return _login(APIClient(), "kjs", "admin", "StrongPass123!")

    def pay(self):
        _set_tenant(str(self.school.id))
        return record_payment(pupil=self.amina, amount_minor_units=100000, method="cash", actor=self.admin)

    def images_on_first_page(self, response):
        return len(PdfReader(io.BytesIO(response.content)).pages[0].images)

    # ---------- access ----------
    def test_only_the_school_admin_can_see_or_change_branding(self):
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="teach", password="StrongPass123!", school=self.school, role=UserAccount.Role.TEACHER)
        t = _login(APIClient(), "kjs", "teach", "StrongPass123!")
        self.assertEqual(t.get("/api/v1/branding/").status_code, 403)
        self.assertEqual(t.patch("/api/v1/branding/", {"accent_color": "#123456"}, format="json").status_code, 403)
        self.assertEqual(t.post("/api/v1/branding/logo/", upload("l.png", png()), format="multipart").status_code, 403)
        self.assertEqual(self.parent.get("/api/v1/branding/").status_code, 403)
        d = self.admin_client().get("/api/v1/branding/").data
        self.assertEqual((d["has_logo"], d["has_letterhead"], d["accent_color"], d["report_left_label"]), (False, False, "#1f3d2f", "Class teacher"))

    # ---------- settings ----------
    def test_accent_colour_must_be_a_readable_hex(self):
        c = self.admin_client()
        for bad in ["green", "#12", "#ffffff", "#ffee00", "123456"]:
            self.assertEqual(c.patch("/api/v1/branding/", {"accent_color": bad}, format="json").status_code, 400, bad)
        r = c.patch("/api/v1/branding/", {"accent_color": "#7A1F2B"}, format="json")
        self.assertEqual((r.status_code, r.data["accent_color"]), (200, "#7a1f2b"))

    def test_footer_notes_and_signature_labels_print_on_the_documents(self):
        c = self.admin_client()
        c.patch("/api/v1/branding/", {"receipt_footer_note": "Fees are not refundable.", "receipt_signature_label": "Bursar",
                                      "report_footer_note": "Next term opens 1 June.", "report_left_label": "Form teacher", "report_right_label": "Headmistress"}, format="json")
        pay = self.pay()
        t = pdf_text(c.get(f"/api/v1/payments/{pay.id}/receipt-pdf/"))
        self.assertIn("Fees are not refundable.", t); self.assertIn("Bursar:", t); self.assertNotIn("Received by", t)
        t2 = pdf_text(c.get("/api/v1/branding/preview/report-card/"))
        for expected in ["Next term opens 1 June.", "Form teacher:", "Headmistress:"]:
            self.assertIn(expected, t2)
        self.assertEqual(c.patch("/api/v1/branding/", {"report_left_label": "  "}, format="json").status_code, 400)

    def test_markup_in_notes_is_printed_literally(self):
        c = self.admin_client()
        c.patch("/api/v1/branding/", {"receipt_footer_note": "Pay <b>early</b> & save"}, format="json")
        self.assertIn("Pay <b>early</b> & save", pdf_text(c.get(f"/api/v1/payments/{self.pay().id}/receipt-pdf/")))

    # ---------- uploads ----------
    def test_logo_upload_is_stored_served_and_drawn_on_receipts_and_parent_copies(self):
        c = self.admin_client(); pay = self.pay()
        before = self.images_on_first_page(c.get(f"/api/v1/payments/{pay.id}/receipt-pdf/"))
        r = c.post("/api/v1/branding/logo/", upload("logo.png", png()), format="multipart")
        self.assertEqual((r.status_code, r.data["has_logo"]), (200, True), r.content)
        img = c.get("/api/v1/branding/logo/")
        self.assertEqual((img.status_code, img["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.images_on_first_page(c.get(f"/api/v1/payments/{pay.id}/receipt-pdf/")), before + 1)
        self.assertEqual(self.images_on_first_page(self.parent.get(f"/api/v1/parent/children/{self.amina.id}/receipts/{pay.id}/pdf/")), before + 1)
        d = c.delete("/api/v1/branding/logo/")
        self.assertEqual(d.data["has_logo"], False)
        self.assertEqual(c.get("/api/v1/branding/logo/").status_code, 404)

    def test_letterhead_banner_replaces_the_printed_header(self):
        c = self.admin_client()
        text_before = pdf_text(c.get("/api/v1/branding/preview/receipt/"))
        c.post("/api/v1/branding/letterhead/", upload("banner.png", png(1600, 240)), format="multipart")
        r = c.get("/api/v1/branding/preview/receipt/")
        self.assertEqual(self.images_on_first_page(r), 1)
        # school name now only appears in the footer line, not as the heading
        self.assertEqual(pdf_text(r).count("Kampala Junior School"), text_before.count("Kampala Junior School") - 1)

    def test_uploads_that_are_not_safe_pictures_are_refused(self):
        c = self.admin_client()
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        gif = io.BytesIO(); Image.new("RGB", (50, 50)).save(gif, "GIF")
        big_pixels = io.BytesIO(); Image.new("1", (6000, 6000)).save(big_pixels, "PNG")  # tiny file, 36M pixels
        cases = {
            "svg": upload("logo.svg", svg, "image/svg+xml"),
            "text renamed png": upload("logo.png", b"this is not an image at all"),
            "gif": upload("logo.png", gif.getvalue()),
            "empty": upload("logo.png", b""),
            "too many pixels": upload("logo.png", big_pixels.getvalue()),
            "too large": upload("logo.png", png(1200, 1200, compress_level=0) + b"0" * (2 * 1024 * 1024)),
            "tiny": upload("logo.png", png(4, 4)),
        }
        for label, files in cases.items():
            r = c.post("/api/v1/branding/logo/", files, format="multipart")
            self.assertEqual(r.status_code, 400, f"{label}: {r.status_code} {r.content[:120]}")
        self.assertFalse(SchoolBranding.objects.filter(school=self.school, logo_data__isnull=False).exists())
        self.assertEqual(c.post("/api/v1/branding/banner/", upload("x.png", png()), format="multipart").status_code, 404)

    def test_stored_image_is_reencoded_downscaled_and_stripped_of_metadata(self):
        from PIL.PngImagePlugin import PngInfo
        meta = PngInfo(); meta.add_text("Comment", "secret-gps-and-author")
        buf = io.BytesIO(); Image.new("RGB", (1500, 900), (10, 90, 40)).save(buf, "PNG", pnginfo=meta)
        c = self.admin_client()
        self.assertEqual(c.post("/api/v1/branding/logo/", upload("l.png", buf.getvalue()), format="multipart").status_code, 200)
        stored = c.get("/api/v1/branding/logo/").content
        self.assertNotIn(b"secret-gps-and-author", stored)
        self.assertEqual(max(Image.open(io.BytesIO(stored)).size), 600)

    def test_changes_are_audited_without_storing_the_picture(self):
        c = self.admin_client()
        c.post("/api/v1/branding/logo/", upload("l.png", png()), format="multipart")
        c.patch("/api/v1/branding/", {"accent_color": "#102030"}, format="json")
        _set_tenant(str(self.school.id))
        rows = list(AuditLog.objects.filter(table_name="school_branding").values_list("new_value", flat=True))
        self.assertTrue(any("uploaded" in str(v) for v in rows))
        self.assertTrue(any("#102030" in str(v) for v in rows))
        self.assertFalse(any("PNG" in str(v) for v in rows))

    # ---------- preview ----------
    def test_previews_are_watermarked_samples_and_never_real_data(self):
        c = self.admin_client()
        for doc, marker in [("receipt", "OFFICIAL RECEIPT"), ("report-card", "PUPIL REPORT CARD")]:
            r = c.get(f"/api/v1/branding/preview/{doc}/")
            t = pdf_text(r)
            self.assertIn(marker, t); self.assertIn("Sample Pupil", t); self.assertNotIn("Amina", t)
            self.assertIn("SAMPLE", t)
        self.assertEqual(c.get("/api/v1/branding/preview/transcript/").status_code, 404)

    # ---------- isolation ----------
    def test_one_schools_branding_is_invisible_to_another(self):
        self.admin_client().patch("/api/v1/branding/", {"accent_color": "#102030"}, format="json")
        _set_tenant(str(self.other.id))
        self.assertEqual(SchoolBranding.objects.count(), 0)
        _set_tenant(str(self.school.id))
        self.assertEqual(SchoolBranding.objects.count(), 1)
