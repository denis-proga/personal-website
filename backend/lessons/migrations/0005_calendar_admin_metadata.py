from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('lessons', '0004_schedulepolicy_calendarslot_auto_reserved_and_more')]

    operations = [
        migrations.AddField(
            model_name='calendarslot', name='admin_label',
            field=models.CharField('Личное название события', max_length=120, blank=True),
        ),
        migrations.AddField(
            model_name='calendarslot', name='series',
            field=models.UUIDField(null=True, blank=True, editable=False, db_index=True),
        ),
    ]
