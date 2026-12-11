"""
`core_customrole` is tenant-scoped (a school's own custom role
definitions) and gets the standard RLS treatment. `core_permissionflag`
does NOT — it's a small, system-defined, global catalog of
module/action combinations (Part 3), not tenant data, so there's
nothing to isolate there.
"""

from django.db import migrations

SQL = """
ALTER TABLE core_customrole ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_customrole FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_core_customrole ON core_customrole
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_core_customrole ON core_customrole;
ALTER TABLE core_customrole NO FORCE ROW LEVEL SECURITY;
ALTER TABLE core_customrole DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_permissionflag_customrole"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
