from django.db import migrations

T = "fees_bursary"
UP = f"""
ALTER TABLE {T} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {T} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_{T} ON {T}
    USING (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid)
    WITH CHECK (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid);
"""
DOWN = f"""
DROP POLICY IF EXISTS tenant_isolation_{T} ON {T};
ALTER TABLE {T} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {T} DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("fees", "0003_bursaries")]
    operations = [migrations.RunSQL(sql=UP, reverse_sql=DOWN)]
