"""
Same RLS pattern as Phase 1 (see tenancy/migrations/0002_enable_rls.py
for the full rationale) applied to every tenant-scoped table this app
introduces.
"""

from django.db import migrations

TENANT_SCOPED_TABLES = [
    "academics_structure_academicyear",
    "academics_structure_term",
    "academics_structure_classlevel",
    "academics_structure_stream",
    "academics_structure_subject",
    "academics_structure_classsubject",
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
        ("academics_structure", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=_enable_sql(table), reverse_sql=_disable_sql(table))
        for table in TENANT_SCOPED_TABLES
    ]
