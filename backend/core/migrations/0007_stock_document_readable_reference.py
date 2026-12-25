from django.db import migrations, models
from zoneinfo import ZoneInfo

PREFIXES = {"entry":"ENT", "exit":"SOR", "transfer":"TRF", "inventory":"INV"}

def readable_references(apps, schema_editor):
    Document = apps.get_model("core", "StockDocument")
    for doc in Document.objects.using(schema_editor.connection.alias).filter(reference__startswith="STK-").iterator():
        doc.legacy_reference = doc.reference
        year = doc.created_at.astimezone(ZoneInfo("Africa/Bamako")).year
        doc.reference = f"{PREFIXES[doc.kind]}-{year}-{doc.pk:06d}"
        doc.save(update_fields=["reference","legacy_reference"], using=schema_editor.connection.alias)

def restore_legacy_references(apps, schema_editor):
    Document = apps.get_model("core", "StockDocument")
    for doc in Document.objects.using(schema_editor.connection.alias).exclude(legacy_reference="").iterator():
        doc.reference = doc.legacy_reference
        doc.save(update_fields=["reference"], using=schema_editor.connection.alias)

class Migration(migrations.Migration):
    dependencies = [("core","0006_seed_warehouse")]
    operations = [
        migrations.AddField(model_name="stockdocument",name="legacy_reference",
            field=models.CharField(blank=True,default="",max_length=40)),
        migrations.RunPython(readable_references,restore_legacy_references),
    ]
