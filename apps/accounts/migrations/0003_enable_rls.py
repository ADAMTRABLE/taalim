"""
RLS for accounts_useraccount — the one table with a genuinely
two-branch policy, because it holds both ordinary tenant-scoped rows
AND the small number of Platform Super Administrator rows (school IS
NULL, Part 9's narrowly-scoped exception).

  - Ordinary row (school_id IS NOT NULL): visible only when the
    session's tenant matches.
  - Platform-admin row (school_id IS NULL): visible only when NO
    tenant is set in the session — i.e. only during a platform-admin
    login (see apps.accounts.serializers) or a genuinely tenant-less
    context. This is deliberately narrow: platform-admin rows are
    invisible during any ordinary tenant-scoped request, so a
    compromised or buggy tenant request can't enumerate platform
    accounts even indirectly.

Same FORCE ROW LEVEL SECURITY requirement as the other RLS migrations
in this project — see core/migrations/0002_enable_rls.py for why.
"""

from django.db import migrations

SQL = """
ALTER TABLE accounts_useraccount ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts_useraccount FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_accounts_useraccount ON accounts_useraccount
    USING (
        (
            school_id IS NOT NULL
            AND school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
        )
        OR (
            school_id IS NULL
            AND NULLIF(current_setting('app.current_school_id', true), '') IS NULL
        )
    )
    WITH CHECK (
        (
            school_id IS NOT NULL
            AND school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
        )
        OR (
            school_id IS NULL
            AND NULLIF(current_setting('app.current_school_id', true), '') IS NULL
        )
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_accounts_useraccount ON accounts_useraccount;
ALTER TABLE accounts_useraccount NO FORCE ROW LEVEL SECURITY;
ALTER TABLE accounts_useraccount DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
