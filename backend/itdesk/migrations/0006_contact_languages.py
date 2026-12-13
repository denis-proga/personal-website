from django.db import migrations


def seed(apps,schema_editor):
    model = apps.get_model('itdesk','ContactLanguage')
    for code in ('es','uk','ru','en','de'):
        model.objects.create(code=code, visible=code!='de')


class Migration(migrations.Migration):
    dependencies = [('itdesk','0005_contactlanguage')]
    operations = [migrations.RunPython(seed,migrations.RunPython.noop)]
