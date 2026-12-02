"""Seed the 17 Met Office regions and 7 parameters so they exist before any download."""
from django.db import migrations


def seed(apps, schema_editor):
    from climate.constants import PARAMETERS, REGIONS

    Region = apps.get_model("climate", "Region")
    Parameter = apps.get_model("climate", "Parameter")
    for order, (slug, name) in enumerate(REGIONS):
        Region.objects.update_or_create(slug=slug, defaults={"name": name, "sort_order": order})
    for order, (code, name, unit, description) in enumerate(PARAMETERS):
        Parameter.objects.update_or_create(
            code=code,
            defaults={"name": name, "unit": unit, "description": description, "sort_order": order},
        )


class Migration(migrations.Migration):
    dependencies = [("climate", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
