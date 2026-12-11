"""
RLS for the tenant-scoped tables owned by this app: Campus,
GradingScale, GradingBand. `School` and `SchoolConfig` are
deliberately excluded — `School` IS the tenant (no school_id column to
scope by), and access to it is controlled at the view layer instead
(apps/tenancy/views.py: platform-admin create, self-only read).

Same FORCE ROW LEVEL SECURITY requirement as core/migrations/0002 —
see that migration's docstring for why it's non-negotiable.
"""

from django.db import migrations

TENANT_SCOPED_TABLES = [
    "tenancy_campus",
    "tenancy_gradingscale",
    "tenancy_gradingband",
]


def _enable_sql(table: str) -> str:
    return f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_{table} ON {table}
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""


def _disable_sql(table: str) -> str:
    return f"""
DROP POLICY IF EXISTS tenant_isolation_{table} ON {table};
ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=_enable_sql(table), reverse_sql=_disable_sql(table))
        for table in TENANT_SCOPED_TABLES
    ]
