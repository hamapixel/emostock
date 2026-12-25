from django.db import migrations

def seed(apps,schema_editor):
    apps.get_model("core","Warehouse").objects.get_or_create(name="Dépôt principal")

class Migration(migrations.Migration):
    dependencies=[("core","0005_employeeprofile_all_warehouses_stockdocument_and_more")]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
