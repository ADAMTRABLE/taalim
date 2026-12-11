"""Every enrollment names its class, even when it also names a stream ("P7 - Blue" = class P7 + stream Blue)."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("pupils", "0005_rls_profile_photo"),
        ("academics_structure", "0006_clean_stream_names"),
    ]
    operations = [
        migrations.RunSQL(
            sql="""
ALTER TABLE pupils_enrollment NO FORCE ROW LEVEL SECURITY;
UPDATE pupils_enrollment e SET class_level_id = s.class_level_id
  FROM academics_structure_stream s WHERE e.stream_id = s.id AND e.class_level_id IS NULL;
ALTER TABLE pupils_enrollment FORCE ROW LEVEL SECURITY;
""",
            reverse_sql=migrations.RunSQL.noop,
        )
    ]
