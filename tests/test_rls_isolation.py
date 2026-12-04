"""
Phase 1 Definition of Done (blueprint roadmap): "A school can be
provisioned and an admin can log in, with proven tenant isolation."

This suite is deliberately adversarial: every test tries to make
cross-tenant access happen despite the application "forgetting" to
scope a query — using `.all_objects` (the unscoped escape-hatch
manager), raw SQL, and direct writes — specifically to prove that
PostgreSQL Row-Level Security, not application code discipline, is
what actually stops it. This is the release-blocking test category
called for in Part 19's risk table ("RLS misconfiguration silently
allows cross-tenant leakage").
"""

from django.db import connection
from django.db.utils import ProgrammingError
from django.test import TestCase

from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id, tenant_context
from apps.tenancy.models import Campus, GradingScale, School


def _set_tenant(school_id):
    """Test helper mirroring what TenantScopedJWTAuthentication does per-request."""
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class RLSIsolationTestCase(TestCase):
    """
    NOTE: uses TransactionTestCase-style raw assertions inside a normal
    TestCase. Django wraps each test in a transaction/savepoint, which
    is fine here — our RLS session variable is connection-scoped, not
    transaction-scoped (Assumption in core/db.py), so it persists
    correctly for the duration of a single test.
    """

    @classmethod
    def setUpTestData(cls):
        # Created via the unscoped manager, bypassing tenant context —
        # this is the one legitimate use of `all_objects`, since no
        # tenant exists yet to scope a School-creation call to.
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Baseline: ordinary scoped manager behaves correctly
    # ------------------------------------------------------------------

    def test_tenant_scoped_manager_only_returns_own_school_rows(self):
        _set_tenant(str(self.school_a.id))
        Campus.objects.create(school=self.school_a, name="Main Campus")

        _set_tenant(str(self.school_b.id))
        Campus.objects.create(school=self.school_b, name="Entebbe Campus")

        _set_tenant(str(self.school_a.id))
        names = list(Campus.objects.values_list("name", flat=True))
        self.assertEqual(names, ["Main Campus"])

    def test_no_tenant_context_returns_nothing_via_scoped_manager(self):
        _set_tenant(str(self.school_a.id))
        Campus.objects.create(school=self.school_a, name="Main Campus")

        clear_tenant_context()
        sync_db_session_tenant(None)
        self.assertEqual(list(Campus.objects.all()), [])

    # ------------------------------------------------------------------
    # Adversarial: application code "forgets" to scope — RLS must still hold
    # ------------------------------------------------------------------

    def test_unscoped_manager_is_still_blocked_by_rls(self):
        """
        `.all_objects` is an explicit escape hatch with NO application-level
        filter at all. If RLS is doing its job, tenant B's session still
        can't see tenant A's rows through it.
        """
        _set_tenant(str(self.school_a.id))
        Campus.objects.create(school=self.school_a, name="Main Campus")

        _set_tenant(str(self.school_b.id))
        # `.all_objects` issues `SELECT * FROM tenancy_campus` with NO
        # WHERE clause whatsoever — this is the worst-case "buggy code"
        # scenario the blueprint's Part 19 risk table calls out.
        rows = list(Campus.all_objects.all())
        self.assertEqual(rows, [], "RLS should have hidden tenant A's row from tenant B's session")

    def test_explicit_cross_tenant_filter_still_returns_nothing(self):
        """
        Even if code explicitly (and wrongly) filters for another
        tenant's school_id, RLS intersects with that filter and still
        yields nothing — a filter can only narrow what RLS already
        allows, never widen it.
        """
        _set_tenant(str(self.school_a.id))
        Campus.objects.create(school=self.school_a, name="Main Campus")

        _set_tenant(str(self.school_b.id))
        rows = list(Campus.all_objects.filter(school=self.school_a))
        self.assertEqual(rows, [])

    def test_raw_sql_select_is_blocked(self):
        """Bypass the ORM entirely — RLS applies at the SQL/connection level, not the ORM."""
        _set_tenant(str(self.school_a.id))
        Campus.objects.create(school=self.school_a, name="Main Campus")

        _set_tenant(str(self.school_b.id))
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, name FROM tenancy_campus")
            rows = cursor.fetchall()
        self.assertEqual(rows, [])

    def test_raw_sql_insert_for_another_tenant_is_rejected(self):
        """
        WITH CHECK enforcement: even a raw INSERT naming another
        tenant's school_id explicitly must be rejected by the policy,
        not just filtered out of subsequent reads.
        """
        from django.db import transaction

        _set_tenant(str(self.school_a.id))
        with self.assertRaises(ProgrammingError):
            with transaction.atomic():  # savepoint, so the outer test transaction survives
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO tenancy_campus "
                        "(id, school_id, name, address, is_main_campus, created_at, updated_at) "
                        "VALUES (gen_random_uuid(), %s, 'Sneaky Campus', '', false, now(), now())",
                        [str(self.school_b.id)],
                    )

    def test_orm_create_for_another_tenant_is_rejected(self):
        """Same WITH CHECK enforcement, exercised through the ORM's unscoped manager."""
        from django.db import transaction

        _set_tenant(str(self.school_a.id))
        # Postgres raises InsufficientPrivilege for a WITH CHECK violation,
        # which Django surfaces as ProgrammingError (not IntegrityError —
        # this isn't a constraint violation, it's a security policy one).
        with self.assertRaises(ProgrammingError):
            with transaction.atomic():  # savepoint, so the outer test transaction survives
                Campus.all_objects.create(school=self.school_b, name="Sneaky Campus")

    # ------------------------------------------------------------------
    # Grading scale is per-school config — confirm it's isolated too
    # ------------------------------------------------------------------

    def test_grading_scales_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        GradingScale.objects.create(school=self.school_a, name="Standard D1-F9", is_default=True)

        _set_tenant(str(self.school_b.id))
        GradingScale.objects.create(school=self.school_b, name="Percentage Bands", is_default=True)

        _set_tenant(str(self.school_a.id))
        scales = list(GradingScale.objects.values_list("name", flat=True))
        self.assertEqual(scales, ["Standard D1-F9"])

    # ------------------------------------------------------------------
    # tenant_context() context manager (used by scripts/Celery tasks)
    # ------------------------------------------------------------------

    def test_tenant_context_manager_scopes_correctly_and_resets(self):
        with tenant_context(str(self.school_a.id)):
            sync_db_session_tenant(str(self.school_a.id))
            Campus.objects.create(school=self.school_a, name="Main Campus")
            self.assertEqual(Campus.objects.count(), 1)

        # Context manager should have reset the contextvar on exit —
        # DB session var still needs an explicit reset in real request
        # handling (that's TenantContextMiddleware's job), so we do it
        # here too before asserting nothing leaks through.
        sync_db_session_tenant(None)
        self.assertEqual(list(Campus.objects.all()), [])
