from django.db import migrations

TABLE = "branding_schoolbranding"

ENABLE = f"""
ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_{TABLE} ON {TABLE}
    USING (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid)
    WITH CHECK (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid);
"""
DISABLE = f"""
DROP POLICY IF EXISTS tenant_isolation_{TABLE} ON {TABLE};
ALTER TABLE {TABLE} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {TABLE} DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("branding", "0001_initial")]
    operations = [migrations.RunSQL(sql=ENABLE, reverse_sql=DISABLE)]
