from django.db import migrations

def seed(apps,schema_editor):
    Unit=apps.get_model("core","Unit")
    Category=apps.get_model("core","Category")
    Category.objects.get_or_create(name="Général")
    for code,name,decimal in [("PCS","Pièce",False),("KG","Kilogramme",True),("M","Mètre",True),("L","Litre",True),("G","Gramme",True),("M²","Mètre carré",True)]:
        Unit.objects.get_or_create(code=code,defaults={"name":name,"allows_decimal":decimal})

class Migration(migrations.Migration):
    dependencies=[("core","0003_unit_category_product_packaging_catalogbarcode_and_more")]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
