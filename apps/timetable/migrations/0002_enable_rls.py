from django.db import migrations

SQL = """
ALTER TABLE timetable_timetableslot ENABLE ROW LEVEL SECURITY;
ALTER TABLE timetable_timetableslot FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_timetable_timetableslot ON timetable_timetableslot
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_timetable_timetableslot ON timetable_timetableslot;
ALTER TABLE timetable_timetableslot NO FORCE ROW LEVEL SECURITY;
ALTER TABLE timetable_timetableslot DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("timetable", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
