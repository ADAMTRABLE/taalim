"""Parents comment on fees/attendance/marks; the right staff see and answer."""
from tests import test_phase8_parent_portal as P8
from tests.test_phase8_parent_portal import _login, _set_tenant
from apps.accounts.models import UserAccount
from rest_framework.test import APIClient


class FeedbackTests(P8.ParentPortalTests):
    def staff(self, name, role):
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone=name, password="StrongPass123!", school=self.school, role=role)
        return _login(APIClient(), "kjs", name, "StrongPass123!")

    def test_comment_flow(self):
        pc = self.parent
        r = pc.post(f"/api/v1/parent/children/{self.amina.id}/feedback/", {"topic": "fees", "message": "Receipt missing for my payment"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        fid = r.json()["id"]
        self.assertEqual(pc.post(f"/api/v1/parent/children/{self.amina.id}/feedback/", {"topic": "xx", "message": "hi there"}, format="json").status_code, 400)
        self.assertEqual(pc.post(f"/api/v1/parent/children/{self.brian.id}/feedback/", {"topic": "fees", "message": "not my child"}, format="json").status_code, 404)
        bursar = self.staff("fb_bursar", "bursar")
        self.assertEqual(len(bursar.get("/api/v1/guardians/feedback/").json()), 1)
        teacher = self.staff("fb_teacher", "teacher")
        self.assertEqual(teacher.get("/api/v1/guardians/feedback/").json(), [])
        self.assertEqual(teacher.post(f"/api/v1/guardians/feedback/{fid}/reply/", {"reply": "x"}, format="json").status_code, 404)
        self.assertEqual(bursar.post(f"/api/v1/guardians/feedback/{fid}/reply/", {"reply": "Sorted, thanks"}, format="json").status_code, 200)
        mine = pc.get(f"/api/v1/parent/children/{self.amina.id}/feedback/").json()
        self.assertEqual(mine[0]["reply"], "Sorted, thanks")


for _n in [n for n in dir(P8.ParentPortalTests) if n.startswith("test_")]:
    setattr(FeedbackTests, _n, getattr(FeedbackTests, _n)) if _n == "test_comment_flow" else setattr(FeedbackTests, _n, None)
