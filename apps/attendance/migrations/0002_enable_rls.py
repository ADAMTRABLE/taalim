from django.db import migrations

SQL = """
ALTER TABLE attendance_pupilattendance ENABLE ROW LEVEL SECURITY;
ALTER TABLE attendance_pupilattendance FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_attendance_pupilattendance ON attendance_pupilattendance
    USING (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    )
    WITH CHECK (
        school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid
    );
"""

REVERSE_SQL = """
DROP POLICY IF EXISTS tenant_isolation_attendance_pupilattendance ON attendance_pupilattendance;
ALTER TABLE attendance_pupilattendance NO FORCE ROW LEVEL SECURITY;
ALTER TABLE attendance_pupilattendance DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("attendance", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=SQL, reverse_sql=REVERSE_SQL),
    ]
