"""
Part 9: PostgreSQL Row-Level Security as the database-level backstop
behind application-level tenant scoping.

CRITICAL DETAIL: `ENABLE ROW LEVEL SECURITY` alone is NOT enough —
PostgreSQL exempts the table owner from RLS by default, and the
Django DB role is the table owner (it ran the CREATE TABLE). Without
`FORCE ROW LEVEL SECURITY`, every policy below would be silently
skipped for our own application connection, and the isolation test
suite in tests/test_rls_isolation.py would be testing nothing. This is
exactly the kind of RLS misconfiguration flagged as a release-blocking
risk in the blueprint's Risks & Mitigations table (Part 19).

`core_auditlog` policy: ordinary tenant connections see only their own
school's entries. Rows with `school_id IS NULL` (platform-level /
cross-tenant actions) are invisible to every ordinary tenant
connection — that data is for the Platform Super Administrator's
separate privileged connection only, which is expected to use a
distinct DB role with BYPASSRLS (provisioned outside Django's
migrations — see ops runbook, Part 19 checklist).
"""

from django.db import migrations

SQL = """
ALTER TABLE core_auditlog ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_auditlog FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_core_auditlog ON core_auditlog
    USING (
        school_id IS NOT NULL
        AND school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id IS NOT NULL
        AND school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_core_auditlog ON core_auditlog;
ALTER TABLE core_auditlog NO FORCE ROW LEVEL SECURITY;
ALTER TABLE core_auditlog DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
