"""Phase 24 - parent account: forgot password, temporary password, contact changes, emergency contacts, statement, report comments."""
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.assessments.models import ReportCard
from apps.guardians.models import Guardian, ParentRequest, PupilGuardian
from tests import test_phase8_parent_portal as P8
from tests.test_phase8_parent_portal import _login, _set_tenant

HOST = {"HTTP_HOST": "localhost"}


class ParentAccountTests(P8.ParentPortalTests):
    def staff(self):
        return _login(APIClient(), "kjs", "admin", "StrongPass123!")

    def forgot(self, school="kjs", phone="0700111222"):
        return APIClient().post("/api/v1/parent/forgot-password/", {"school": school, "phone": phone}, format="json", **HOST)

    def open_requests(self):
        _set_tenant(str(self.school.id))
        return ParentRequest.objects.filter(status="open")

    # --- forgot password
    def test_forgot_password_answers_the_same_for_known_and_unknown_numbers(self):
        a, b, c = self.forgot(), self.forgot(phone="0799999999"), self.forgot(school="nope")
        self.assertEqual((a.status_code, b.status_code, c.status_code), (202, 202, 202))
        self.assertEqual(a.data, b.data)
        self.assertEqual(a.data, c.data)

    def test_one_open_request_per_parent_and_phone_format_is_forgiven(self):
        self.forgot(); self.forgot(phone="+256 700 111 222"); self.forgot(phone="0700-111-222")
        reqs = self.open_requests()
        self.assertEqual(reqs.count(), 1)
        self.assertEqual(reqs.first().guardian_id, self.mother.id)

    # --- staff resolves, temporary password is one-time and must be replaced
    def test_temporary_password_flow(self):
        self.forgot()
        s = self.staff()
        listing = s.get("/api/v1/guardians/requests/?status=open").data["results"]
        self.assertEqual((len(listing), listing[0]["guardian_name"], listing[0]["children"]), (1, "Rose Namuli", "Amina Namuli"))
        r = s.post(f"/api/v1/guardians/requests/{listing[0]['id']}/resolve/", {"approve": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        temp = r.data["password"]
        self.assertTrue(temp)
        self.assertEqual(s.post(f"/api/v1/guardians/requests/{listing[0]['id']}/resolve/", {"approve": True}, format="json").status_code, 400)
        # the old password no longer works
        bad = APIClient().post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "0700111222", "password": "MumPass12345!"}, format="json", **HOST)
        self.assertEqual(bad.status_code, 401)
        p = _login(APIClient(), "kjs", "0700111222", temp)
        blocked = p.get("/api/v1/parent/children/")
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("own password", blocked.data["detail"])
        self.assertEqual(p.post(f"/api/v1/parent/children/{self.amina.id}/pay/", {"amount": 1000}, format="json").status_code, 403)
        me = p.get("/api/v1/parent/me/").data
        self.assertTrue(me["must_change_password"])
        same = p.post("/api/v1/parent/change-password/", {"current_password": temp, "new_password": temp}, format="json")
        self.assertEqual(same.status_code, 400)
        ok = p.post("/api/v1/parent/change-password/", {"current_password": temp, "new_password": "MyOwnPass2026!"}, format="json")
        self.assertEqual(ok.status_code, 204)
        self.assertEqual(p.get("/api/v1/parent/children/").status_code, 200)
        self.assertFalse(p.get("/api/v1/parent/me/").data["must_change_password"])

    def test_decline_needs_a_reason_and_does_not_touch_the_password(self):
        self.forgot()
        s = self.staff()
        rid = s.get("/api/v1/guardians/requests/?status=open").data["results"][0]["id"]
        self.assertEqual(s.post(f"/api/v1/guardians/requests/{rid}/resolve/", {"approve": False}, format="json").status_code, 400)
        self.assertEqual(s.post(f"/api/v1/guardians/requests/{rid}/resolve/", {"approve": False, "note": "Not the account holder"}, format="json").status_code, 200)
        _login(APIClient(), "kjs", "0700111222", "MumPass12345!")

    def test_staff_can_reset_directly_but_only_if_an_account_exists(self):
        s = self.staff()
        r = s.post(f"/api/v1/guardians/{self.mother.id}/reset-portal-password/", {}, format="json")
        self.assertEqual(r.status_code, 200)
        _login(APIClient(), "kjs", "0700111222", r.data["password"])
        _set_tenant(str(self.school.id))
        g = Guardian.objects.create(school=self.school, first_name="No", last_name="Account", phone="0700888999")
        self.assertEqual(s.post(f"/api/v1/guardians/{g.id}/reset-portal-password/", {}, format="json").status_code, 400)

    def test_only_staff_with_guardian_edit_can_resolve(self):
        self.forgot()
        rid = self.staff().get("/api/v1/guardians/requests/").data["results"][0]["id"]
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="teach", password="StrongPass123!", school=self.school, role=UserAccount.Role.TEACHER)
        t = _login(APIClient(), "kjs", "teach", "StrongPass123!")
        self.assertEqual(t.post(f"/api/v1/guardians/requests/{rid}/resolve/", {"approve": True}, format="json").status_code, 403)
        self.assertEqual(self.parent.get("/api/v1/guardians/requests/").status_code, 403)

    # --- contacts
    def test_parent_edits_own_email(self):
        r = self.parent.patch("/api/v1/parent/me/", {"email": "rose@example.com"}, format="json")
        self.assertEqual((r.status_code, r.data["email"]), (200, "rose@example.com"))
        self.assertEqual(self.parent.patch("/api/v1/parent/me/", {"email": "not-an-email"}, format="json").status_code, 400)
        self.assertEqual(self.parent.get("/api/v1/parent/me/").data["phone"], "0700111222")

    def test_phone_change_needs_staff_approval_and_moves_the_login(self):
        r = self.parent.post("/api/v1/parent/me/phone-change/", {"new_phone": "0700555111"}, format="json")
        self.assertEqual((r.status_code, r.data["pending_phone_change"]), (201, "0700555111"))
        self.assertEqual(self.parent.post("/api/v1/parent/me/phone-change/", {"new_phone": "0700555222"}, format="json").status_code, 400)
        # nothing changes until staff approve: the old number still signs in
        _login(APIClient(), "kjs", "0700111222", "MumPass12345!")
        s = self.staff()
        rid = s.get("/api/v1/guardians/requests/?kind=phone_change").data["results"][0]["id"]
        self.assertEqual(s.post(f"/api/v1/guardians/requests/{rid}/resolve/", {"approve": True}, format="json").status_code, 200)
        _login(APIClient(), "kjs", "0700555111", "MumPass12345!")
        old = APIClient().post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "0700111222", "password": "MumPass12345!"}, format="json", **HOST)
        self.assertEqual(old.status_code, 401)

    def test_phone_change_to_a_number_someone_else_uses_is_refused_at_approval(self):
        self.parent.post("/api/v1/parent/me/phone-change/", {"new_phone": "0700333444"}, format="json")  # Grace's number
        s = self.staff()
        rid = s.get("/api/v1/guardians/requests/?kind=phone_change").data["results"][0]["id"]
        r = s.post(f"/api/v1/guardians/requests/{rid}/resolve/", {"approve": True}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.parent.post("/api/v1/parent/me/phone-change/", {"new_phone": "12"}, format="json").status_code, 400)

    # --- emergency contacts
    def test_parent_updates_childs_emergency_contacts(self):
        url = f"/api/v1/parent/children/{self.amina.id}/emergency/"
        r = self.parent.patch(url, {"emergency_name": "Aunt Jane", "emergency_phone": "0701234567", "emergency_relationship": "Aunt"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["emergency"]["emergency_name"], "Aunt Jane")
        self.assertEqual(self.parent.patch(url, {"emergency_phone": "12"}, format="json").status_code, 400)
        staff_view = self.staff().get(f"/api/v1/pupils/{self.amina.id}/profile/").data
        self.assertEqual(staff_view["emergency_phone"], "0701234567")
        # only emergency fields are accepted, whatever else is sent
        self.parent.patch(url, {"district": "Hacked", "first_name": "Zed"}, format="json")
        again = self.staff().get(f"/api/v1/pupils/{self.amina.id}/profile/").data
        self.assertEqual((again["district"], again["first_name"]), ("", "Amina"))

    def test_emergency_update_respects_ownership_and_permission(self):
        self.assertEqual(self.parent.patch(f"/api/v1/parent/children/{self.brian.id}/emergency/", {"emergency_name": "X"}, format="json").status_code, 404)
        _set_tenant(str(self.school.id))
        PupilGuardian.objects.filter(pupil=self.amina).update(permission_level="view_only")
        self.assertEqual(self.parent.patch(f"/api/v1/parent/children/{self.amina.id}/emergency/", {"emergency_name": "X"}, format="json").status_code, 403)

    # --- statement and report comments
    def test_statement_pdf_for_own_child_only(self):
        r = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/statement/pdf/")
        self.assertEqual((r.status_code, r.content[:4]), (200, b"%PDF"))
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(self.parent.get(f"/api/v1/parent/children/{self.brian.id}/statement/pdf/").status_code, 404)

    def test_report_card_comments_reach_the_parent(self):
        _set_tenant(str(self.school.id))
        ReportCard.objects.create(school=self.school, pupil=self.amina, term=self.term, class_teacher_comment="Works hard.", head_teacher_comment="Keep going.",
                                  conduct="Excellent", next_term_begins="2026-09-01", promotion_decision="promote")
        t = self.parent.get(f"/api/v1/parent/children/{self.amina.id}/").data["results"][0]
        self.assertEqual((t["class_teacher_comment"], t["head_teacher_comment"], t["conduct"], t["next_term_begins"], t["promotion_decision"]),
                         ("Works hard.", "Keep going.", "Excellent", "2026-09-01", "promote"))


for _n in [n for n in dir(P8.ParentPortalTests) if n.startswith("test_")]:
    setattr(ParentAccountTests, _n, None)
