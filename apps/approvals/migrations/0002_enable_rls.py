from django.db import migrations

TABLES = ["approvals_approvalpolicy", "approvals_approvalrequest", "approvals_approvaldecision"]


def _enable(table):
    return f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_{table} ON {table}
    USING (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid)
    WITH CHECK (school_id = NULLIF(current_setting('app.current_school_id', true), '')::uuid);
"""


def _disable(table):
    return f"""
DROP POLICY IF EXISTS tenant_isolation_{table} ON {table};
ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("approvals", "0001_initial")]
    operations = [migrations.RunSQL(sql=_enable(t), reverse_sql=_disable(t)) for t in TABLES]
