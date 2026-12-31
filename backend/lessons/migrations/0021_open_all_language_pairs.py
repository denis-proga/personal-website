from django.db import migrations


def open_pairs(apps, schema_editor):
    # Explanations in Spanish and Ukrainian were seeded as closed. All five
    # languages are taught now; the owner can still close a pair in the admin.
    apps.get_model('lessons', 'Direction').objects.filter(source__in=['es', 'uk'], visible=False).update(visible=True)


class Migration(migrations.Migration):

    dependencies = [('lessons', '0020_weekly_series')]

    operations = [migrations.RunPython(open_pairs, migrations.RunPython.noop)]
