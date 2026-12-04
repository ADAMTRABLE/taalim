"""Phase 35: the platform administrator provisions schools (with their first administrator) and can open any school."""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.models import AuditLog, PlatformAuditLog
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.tenancy.models import Campus, School

PW = "StrongPass123!"
HOST = {"HTTP_HOST": "localhost"}


def _tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


def _no_tenant():
    clear_tenant_context()
    sync_db_session_tenant(None)


def _rows(response):
    data = response.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


def _login(school_code, username, password):
    """A real sign-in, as the browser does it; returns the client and the token response."""
    c = APIClient()
    body = {"username_or_phone": username, "password": password}
    if school_code:
        body["school"] = school_code
    r = c.post("/api/v1/auth/login/", body, format="json", **HOST)
    assert r.status_code == 200, r.content
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", **HOST)
    return c, r.data


class PlatformSchoolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _no_tenant()
        cls.alpha = School.objects.create(name="Alpha Primary", short_code="alpha")
        cls.beta = School.objects.create(name="Beta Primary", short_code="beta")
        cls.root = UserAccount.objects.create_user(username_or_phone="root", password=PW, role="platform_super_admin")
        for school, name in ((cls.alpha, "Alpha main"), (cls.beta, "Beta main")):
            _tenant(str(school.id))
            Campus.objects.create(school=school, name=name, address="Kampala", is_main_campus=True)
            UserAccount.objects.create_user(username_or_phone="sadm", password=PW, school=school, role="school_admin")
        _no_tenant()

    def setUp(self):
        cache.clear()
        _no_tenant()

    def tearDown(self):
        cache.clear()

    # ---- creating a school -------------------------------------------------------------------------------------

    def test_platform_admin_creates_a_school_with_its_first_administrator(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/schools/", {"name": "Gamma Primary", "short_code": "gamma", "admin": {"username_or_phone": "head1"}}, format="json", **HOST)
        self.assertEqual(r.status_code, 201, r.content)
        temp = r.data["first_admin"]["temporary_password"]
        self.assertTrue(temp)
        self.assertNotIn("admin", r.data)  # write-only input is never echoed
        # the new administrator can sign in at once, and is a School Administrator of that school only
        _no_tenant()
        c, tokens = _login("gamma", "head1", temp)
        me = c.get("/api/v1/schools/me/", **HOST)
        self.assertEqual((me.status_code, me.data["short_code"]), (200, "gamma"))
        _no_tenant()
        self.assertEqual(AccessToken(tokens["access"])["role"], "school_admin")
        self.assertTrue(PlatformAuditLog.objects.filter(action="create_school", school__short_code="gamma").exists())

    def test_a_chosen_password_is_kept_and_never_returned(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/schools/", {"name": "Delta", "short_code": "delta", "admin": {"username_or_phone": "d1", "password": "Chosen-Pass-77!"}}, format="json", **HOST)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsNone(r.data["first_admin"]["temporary_password"])
        _no_tenant()
        _login("delta", "d1", "Chosen-Pass-77!")

    def test_a_weak_password_creates_nothing(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/schools/", {"name": "Eps", "short_code": "eps", "admin": {"username_or_phone": "e1", "password": "123"}}, format="json", **HOST)
        self.assertEqual(r.status_code, 400, r.content)
        _no_tenant()
        self.assertFalse(School.objects.filter(short_code="eps").exists())  # the school is rolled back with its account

    def test_a_school_code_can_only_be_used_once(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/schools/", {"name": "Another Alpha", "short_code": "alpha"}, format="json", **HOST)
        self.assertEqual(r.status_code, 400, r.content)

    def test_a_school_can_still_be_created_without_an_administrator(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/schools/", {"name": "Zeta", "short_code": "zeta"}, format="json", **HOST)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertNotIn("first_admin", r.data)

    def test_a_school_administrator_cannot_create_a_school(self):
        c, _ = _login("alpha", "sadm", PW)
        r = c.post("/api/v1/schools/", {"name": "Rogue", "short_code": "rogue"}, format="json", **HOST)
        self.assertEqual(r.status_code, 403)

    # ---- opening a school --------------------------------------------------------------------------------------

    def _open(self, school):
        root, _ = _login("", "root", PW)
        r = root.post(f"/api/v1/platform/schools/{school.id}/open/", {"reason": "helping with set-up"}, format="json", **HOST)
        self.assertEqual(r.status_code, 200, r.content)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", **HOST)
        return c, r.data

    def test_opening_a_school_gives_a_token_bound_to_that_school(self):
        _, data = self._open(self.alpha)
        claims = AccessToken(data["access"])
        self.assertEqual((claims["school_id"], claims["role"], claims["support_session"]), (str(self.alpha.id), "platform_super_admin", True))
        self.assertEqual(data["school"]["name"], "Alpha Primary")
        self.assertNotIn("refresh", data)

    def test_inside_an_opened_school_only_that_schools_data_is_visible(self):
        c, _ = self._open(self.alpha)
        me = c.get("/api/v1/schools/me/", **HOST)
        self.assertEqual((me.status_code, me.data["short_code"]), (200, "alpha"))
        names = [row["name"] for row in _rows(c.get("/api/v1/schools/campuses/", **HOST))]
        self.assertEqual(names, ["Alpha main"])  # Beta's campus is hidden by row-level security
        c2, _ = self._open(self.beta)
        self.assertEqual([row["name"] for row in _rows(c2.get("/api/v1/schools/campuses/", **HOST))], ["Beta main"])

    def test_the_platform_admin_may_do_what_a_school_admin_may_inside_the_school(self):
        c, _ = self._open(self.alpha)
        r = c.post("/api/v1/schools/campuses/", {"name": "Alpha annex", "address": "Entebbe", "is_main_campus": False}, format="json", **HOST)
        self.assertEqual(r.status_code, 201, r.content)
        _no_tenant()
        _tenant(str(self.alpha.id))
        self.assertTrue(Campus.objects.filter(name="Alpha annex", school=self.alpha).exists())
        self.assertFalse(Campus.objects.filter(name="Alpha annex", school=self.beta).exists())
        _no_tenant()

    def test_opening_a_school_is_recorded_for_the_platform_and_for_the_school(self):
        self._open(self.alpha)
        _no_tenant()
        self.assertTrue(PlatformAuditLog.objects.filter(action="open_school", school=self.alpha, note="helping with set-up").exists())
        _tenant(str(self.alpha.id))
        entry = AuditLog.objects.filter(action="open_school").first()
        _no_tenant()
        self.assertIsNotNone(entry)
        self.assertTrue(entry.new_value.get("by_platform"))

    def test_only_the_platform_admin_can_open_a_school(self):
        c, _ = _login("alpha", "sadm", PW)
        r = c.post(f"/api/v1/platform/schools/{self.beta.id}/open/", {}, format="json", **HOST)
        self.assertEqual(r.status_code, 403)

    def test_opening_a_school_that_does_not_exist_is_a_404(self):
        root, _ = _login("", "root", PW)
        r = root.post("/api/v1/platform/schools/00000000-0000-0000-0000-000000000000/open/", {}, format="json", **HOST)
        self.assertEqual(r.status_code, 404)

    def test_without_opening_a_school_the_platform_admin_has_no_school(self):
        root, _ = _login("", "root", PW)
        self.assertEqual(root.get("/api/v1/schools/me/", **HOST).status_code, 400)
        self.assertEqual(root.get("/api/v1/schools/me/setup-status/", **HOST).status_code, 400)
        c, _ = self._open(self.alpha)
        self.assertEqual(c.get("/api/v1/schools/me/setup-status/", **HOST).status_code, 200)

    # ---- the token cannot be abused ----------------------------------------------------------------------------

    def test_a_support_claim_on_a_school_admins_token_is_refused(self):
        """Even a validly signed token is refused when its account is not the platform administrator."""
        _tenant(str(self.alpha.id))
        sadm = UserAccount.objects.get(school=self.alpha, username_or_phone="sadm")
        _no_tenant()
        token = AccessToken.for_user(sadm)
        token["school_id"] = str(self.beta.id)
        token["role"] = "school_admin"
        token["support_session"] = True
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", **HOST)
        self.assertEqual(c.get("/api/v1/schools/me/", **HOST).status_code, 401)

    def test_a_support_session_never_writes_its_borrowed_school_to_the_account(self):
        root = UserAccount.objects.get(username_or_phone="root", school__isnull=True)
        root._support_school_id = str(self.alpha.id)
        root.school_id = self.alpha.id
        with self.assertRaises(RuntimeError):
            root.save()
        _no_tenant()
        self.assertIsNone(UserAccount.objects.get(username_or_phone="root", school__isnull=True).school_id)
