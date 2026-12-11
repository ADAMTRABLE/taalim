"""Seeds the permission flags for the new Approvals module (same 'seed the full module x action grid' pattern as 0005/0006)."""

from django.db import migrations

ACTIONS = ["view", "create", "edit", "approve", "delete", "export"]


def seed(apps, schema_editor):
    PermissionFlag = apps.get_model("core", "PermissionFlag")
    PermissionFlag.objects.bulk_create([PermissionFlag(module="approvals", action=a) for a in ACTIONS], ignore_conflicts=True)


def unseed(apps, schema_editor):
    apps.get_model("core", "PermissionFlag").objects.filter(module="approvals").delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0008_alter_permissionflag_module_platformrole_and_more")]
    operations = [migrations.RunPython(seed, reverse_code=unseed)]
