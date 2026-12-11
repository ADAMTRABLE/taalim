from django.db import migrations

SQL = """
ALTER TABLE staff_staff ENABLE ROW LEVEL SECURITY;
ALTER TABLE staff_staff FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_staff_staff ON staff_staff
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_staff_staff ON staff_staff;
ALTER TABLE staff_staff NO FORCE ROW LEVEL SECURITY;
ALTER TABLE staff_staff DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("staff", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
