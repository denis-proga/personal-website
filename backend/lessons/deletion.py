"""Cleanup for deliberate deletions (including the Django admin collector).

The public booking API never deletes appointments. Admin writers take the
calendar lock before collecting dependencies. Signals also cover cascades
through the standard ORM, without sending cancellation emails.
"""
from django.db.models import QuerySet
from django.db.models.signals import pre_delete, post_delete
from django.dispatch import receiver

from itdesk.models import Inquiry, ClientReview
from .models import Booking, CalendarSlot, Notification, Review, ClientUpdate, Newsletter, Subscription
from .schedule import policy


def stop_mail(rows, reason='record_removed'):
    from .notifications import retire
    retire(rows, reason)
    # A transport request already started cannot be recalled. Do not retry
    # it or claim it was never sent. Keep attempts for the provider budget.
    rows.filter(state='sending').update(state='attention', reason='record_removed_in_flight',
                                         payload={}, lease_until=None)


@receiver(pre_delete, sender=Inquiry)
@receiver(pre_delete, sender=Booking)
def retire_appointment_mail(sender, instance, **kwargs):
    policy(lock=True)
    scope = 'it' if sender is Inquiry else 'lessons'
    stop_mail(Notification.objects.filter(scope=scope, reference=str(instance.pk)).exclude(event='newsletter'))


@receiver(pre_delete, sender=ClientReview)
@receiver(pre_delete, sender=Review)
def retire_review_mail(sender, instance, **kwargs):
    policy(lock=True)
    scope, reference = ('it', instance.inquiry_id) if sender is ClientReview else ('lessons', instance.booking_id)
    stop_mail(Notification.objects.filter(scope=scope, reference=str(reference), event='review'))
    ClientUpdate.objects.filter(scope=scope, event='review', **{('inquiry_id' if scope=='it' else 'booking_id'):reference}).delete()


@receiver(post_delete, sender=Inquiry)
@receiver(post_delete, sender=Booking)
def release_automatic_slot(sender, instance, origin, **kwargs):
    if not instance.slot_id:
        return
    # When deleting the slot itself the collector owns its removal.
    if isinstance(origin, CalendarSlot) or (isinstance(origin, QuerySet) and origin.model is CalendarSlot):
        return
    CalendarSlot.objects.filter(pk=instance.slot_id, auto_reserved=True,
                                inquiry__isnull=True, bookings__isnull=True).delete()


@receiver(pre_delete, sender=Newsletter)
@receiver(pre_delete, sender=Subscription)
def retire_newsletter_mail(sender, instance, **kwargs):
    policy(lock=True)
    filters = {'reference':str(instance.pk)} if sender is Newsletter else {'subscription_id':instance.pk}
    stop_mail(Notification.objects.filter(event='newsletter', **filters))


@receiver(post_delete, sender=CalendarSlot)
def join_previous_neighbors(sender, instance, **kwargs):
    from itdesk.rerouting import slot_changed
    slot_changed(instance, None)
