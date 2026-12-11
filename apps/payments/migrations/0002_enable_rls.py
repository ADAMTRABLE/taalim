"""
Note: `payments_payment` is the table the webhook view writes to
outside normal JWT authentication (apps/payments/views.py). RLS still
applies uniformly — the webhook view explicitly sets tenant context
from the URL-resolved school before touching the database, same as
every other write path.
"""

from django.db import migrations

TENANT_SCOPED_TABLES = [
    "payments_payment",
    "payments_paymentallocation",
    "payments_receipt",
    "payments_receiptsequence",
    "payments_paymentreversal",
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
        ("payments", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=_enable_sql(table), reverse_sql=_disable_sql(table))
        for table in TENANT_SCOPED_TABLES
    ]
