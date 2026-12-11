"""Streams store only their own name ("Blue"); the class prefix is added when shown ("P7 - Blue")."""
import re

from django.db import migrations


def clean(apps, schema_editor):
    # RLS is FORCEd on this table, so lift it for the one-off data fix and restore it straight after.
    schema_editor.execute('ALTER TABLE academics_structure_stream NO FORCE ROW LEVEL SECURITY')
    Stream = apps.get_model("academics_structure", "Stream")
    for s in Stream._base_manager.select_related("class_level").all():
        m = re.match(rf"^{re.escape(s.class_level.name)}\s*[-–:]?\s*(.+)$", " ".join(s.name.split()), flags=re.IGNORECASE)
        if not m:
            continue
        new = m.group(1).strip()
        taken = Stream._base_manager.filter(class_level_id=s.class_level_id, academic_year_id=s.academic_year_id, name__iexact=new).exclude(pk=s.pk).exists()
        if new and not taken:
            Stream._base_manager.filter(pk=s.pk).update(name=new)
    schema_editor.execute('ALTER TABLE academics_structure_stream FORCE ROW LEVEL SECURITY')


class Migration(migrations.Migration):
    dependencies = [("academics_structure", "0005_term_lifecycle_remarks")]
    operations = [migrations.RunPython(clean, migrations.RunPython.noop)]
