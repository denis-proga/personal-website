from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def snapshot_existing(apps, schema_editor):
    Booking = apps.get_model('lessons', 'Booking')
    Slot = apps.get_model('lessons', 'CalendarSlot')
    slot = Slot.objects.using(schema_editor.connection.alias).filter(pk=OuterRef('slot_id'))
    # For older cancelled appointments, the current slot is the best
    # available historical information; past admin changes cannot be undone.
    Booking.objects.using(schema_editor.connection.alias).filter(cancelled=True).update(
        cancelled_start=Subquery(slot.values('start')[:1]),
        cancelled_duration=Subquery(slot.values('duration')[:1]),
    )


class Migration(migrations.Migration):
    dependencies = [('lessons', '0008_bookingrules_clientidentity_booking_created_and_more')]
    operations = [
        migrations.AddField(model_name='booking', name='cancelled_start',
                            field=models.DateTimeField(null=True, blank=True, editable=False)),
        migrations.AddField(model_name='booking', name='cancelled_duration',
                            field=models.PositiveSmallIntegerField(null=True, blank=True, editable=False)),
        migrations.RunPython(snapshot_existing, migrations.RunPython.noop),
    ]
