"""Phase 27: parent/pupil tokens never open staff endpoints; staff must give a school code."""
import re
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.guardians.models import Guardian
from tests import test_phase6_fees_payments as P6
from tests.test_phase8_parent_portal import _login, _set_tenant

PW = "StrongPass123!"


class PortalLockoutTests(P6.FeesAndPaymentsTestCase):
    def test_parent_token_gets_nothing_from_staff_endpoints(self):
        _set_tenant(str(self.school.id))
        UserAccount.objects.create_user(username_or_phone="0700999000", password=PW, school=self.school, role="parent")
        c = _login(APIClient(), "kjs", "0700999000", PW)
        schema = APIClient().get("/api/v1/schema/").content.decode()
        paths = sorted(set(re.findall(r"^  (/api/v1/[^\s:]*):", schema, re.M)))
        leaked = []
        for p in paths:
            if "{" in p or "/parent/" in p or "/auth/" in p or p.endswith("/schema/") or "/webhook" in p:
                continue
            r = c.get(p)
            if r.status_code not in (401, 403):
                leaked.append((p, r.status_code))
        self.assertEqual(leaked, [])

    def test_staff_login_needs_school_code(self):
        r = APIClient().post("/api/v1/auth/login/", {"username_or_phone": self.bursar.username_or_phone, "password": PW}, format="json")
        self.assertEqual(r.status_code, 401)


for _n in [n for n in dir(P6.FeesAndPaymentsTestCase) if n.startswith("test_")]:
    setattr(PortalLockoutTests, _n, None)
