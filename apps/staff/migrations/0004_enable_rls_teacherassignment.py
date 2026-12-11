from django.db import migrations

SQL = """
ALTER TABLE staff_teacherassignment ENABLE ROW LEVEL SECURITY;
ALTER TABLE staff_teacherassignment FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_staff_teacherassignment ON staff_teacherassignment
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_staff_teacherassignment ON staff_teacherassignment;
ALTER TABLE staff_teacherassignment NO FORCE ROW LEVEL SECURITY;
ALTER TABLE staff_teacherassignment DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("staff", "0003_teacherassignment"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
