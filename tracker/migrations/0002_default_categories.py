from django.db import migrations


def seed(apps, schema_editor):
    from tracker.defaults import DEFAULT_CATEGORIES

    Category = apps.get_model("tracker", "Category")
    for name, icon, kind in DEFAULT_CATEGORIES:
        Category.objects.get_or_create(user=None, name=name,
                                       defaults={"icon": icon, "type": kind, "is_default": True})


class Migration(migrations.Migration):
    dependencies = [("tracker", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
