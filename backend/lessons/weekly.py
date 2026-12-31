"""The same lesson every week, for clients the owner has marked as trusted.

A series keeps four weekly dates booked ahead. Every date is tried exactly once:
a busy week is skipped and shown to the client, a cancelled or deleted lesson is
never booked again. Trips, opening hours and gaps follow the ordinary booking.
"""
from datetime import timedelta
import logging
from time import monotonic

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from itdesk import rerouting, routing
from itdesk.views import book_fits

from .appointment_policy import matches_expected_slot
from .booking_protection import error
from .client_auth import owner
from .models import Booking, CalendarSlot, WeeklySeries
from .schedule import MADRID, booking_paused, eligible, end_of, fits, intervals, parse_start, policy, spec

logger = logging.getLogger(__name__)
WEEK = timedelta(days=7)
AHEAD = 4
COPIED = ('who', 'participants', 'contact_name', 'contact_relation', 'guardian_confirmed', 'phone', 'wishes',
          'consultation_mode', 'language', 'child', 'learner', 'province', 'city', 'street', 'street_number',
          'postal_code', 'address_kind', 'block', 'staircase', 'floor', 'door', 'address_extra')


def allowed(identity):
    return bool(identity and identity.status == 'trusted')


def first_after(day, weekday):
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def stop(rows, reason):
    """No new lessons; the booked ones stay until somebody cancels them."""
    return rows.filter(active=True).update(active=False, stopped=timezone.now(), stop_reason=reason)


def stop_untrusted():
    """After the owner changed the status of a client."""
    return stop(WeeklySeries.objects.exclude(client_identity__status='trusted'), 'owner')


def due(series, now):
    """The next date to book, or None while four dates lie ahead."""
    today = now.astimezone(MADRID).date()
    nearest = first_after(max(today, series.first_day), series.weekday)
    day = max(series.next_day, first_after(today, series.weekday))
    return day if day < nearest + AHEAD * WEEK else None


def hold(booking, start, duration, travel, plan, context):
    """Take the time of an automatic lesson. Call under the schedule lock."""
    slot = CalendarSlot(start=start, duration=duration, service='lesson', open=False,
        auto_reserved=True, travel_minutes=travel,
        travel_before_minutes=plan.before if plan else None,
        travel_after_minutes=plan.after if plan else None,
        routing_state=plan.state if plan else '',
        **(rerouting.home_reserves(context, plan) if plan else {}))
    slot.trips_planned = True
    slot.save()
    booking.slot = slot
    return slot


def ready(series):
    if not series or not series.active:
        return False
    if not (allowed(series.client_identity) and series.owner.is_active and series.direction.visible):
        stop(WeeklySeries.objects.filter(pk=series.pk), 'owner')
        return False
    return True


def locked(pk):
    return (WeeklySeries.objects.select_for_update(of=('self',)).select_related('client_identity', 'owner', 'direction')
            .filter(pk=pk).first())


def book_day(pk, day):
    """Try one weekly date. The date is left behind whatever the result is."""
    context = plan = None
    skipped = False
    with transaction.atomic():
        settings = policy(lock=True)
        series = locked(pk)
        if not ready(series) or due(series, timezone.now()) != day:
            return False
        booking = Booking(owner=series.owner, client_identity=series.client_identity, direction=series.direction,
                          series=series, weekly=True, **series.details)
        duration, travel, next_day = spec('lesson', booking.consultation_mode, series.duration)
        visit = routing.home_visit(booking)
        try:
            start = parse_start(f'{day} {series.clock:%H:%M}')
        except ValueError:
            skipped = True  # This hour does not exist on the day the clocks change.
        else:
            if visit:
                context = routing.capture(booking, start, duration)
                skipped = bool(context) and not fits(start, duration, 0, intervals(start, end_of(start, duration)),
                                                     settings, visit=True, provisional=True)
    if context and not skipped:
        try:
            # Requests to the route provider stay outside database locks.
            plan = routing.calculate(context, series.owner.email)
        except routing.TooFar:
            skipped = True
    with transaction.atomic():
        settings = policy(lock=True)
        now = timezone.now()
        series = locked(pk)
        if not ready(series) or due(series, now) != day:
            return False
        if not skipped and visit and routing.capture(booking, start, duration) != context:
            return False  # The calendar changed meanwhile: the next run tries this date again.
        reserve = plan[:2] if plan else travel
        if not skipped and eligible(start, duration, reserve, next_day, settings, now) \
                and book_fits(start, duration, reserve, settings, visit, plan, context):
            try:
                with transaction.atomic():
                    if plan:
                        rerouting.book_neighbors(context, plan)
                    slot = hold(booking, start, duration, travel, plan, context)
                    booking.created = now
                    booking.save()
                    announce(booking, slot, now)
            except (ValidationError, IntegrityError):
                skipped = True
        else:
            skipped = True
        if skipped:
            series.skipped = [d for d in series.skipped if d >= str(now.astimezone(MADRID).date())] + [str(day)]
        series.next_day = day + WEEK
        series.save(update_fields=['next_day', 'skipped'])
    return True


def announce(booking, slot, now):
    """Quiet: a mark in the account and the usual reminder, no mail per lesson."""
    from .client_updates import record_update
    from .notifications import add_reminder, mail_policy, queue_event
    record_update('lessons', booking, 'confirmed')
    add_reminder('lessons', booking, mail_policy(), now)
    if slot.routing_state == 'fallback':
        queue_event('lessons', booking, 'route', staff=True, client=False)


def extend(series, budget=20):
    """Book the missing dates; a slow route provider leaves the rest for later."""
    finish = monotonic() + budget
    for _ in range(AHEAD + 1):
        if booking_paused() or monotonic() > finish:
            return
        fresh = WeeklySeries.objects.filter(pk=series.pk, active=True).first()
        day = due(fresh, timezone.now()) if fresh else None
        if not day or not book_day(series.pk, day):
            return


def extend_due(rows=None, budget=20):
    """Called by the regular mail job and by the client's own account."""
    finish = monotonic() + budget
    now = timezone.now()
    for series in (WeeklySeries.objects.all() if rows is None else rows).filter(active=True):
        if monotonic() > finish:
            return
        if due(series, now):
            try:
                extend(series, finish - monotonic())
            except Exception:
                # One broken series must not stop the others or the mail job.
                logger.exception('Weekly lessons were not extended: %s', series.pk)


def notify(booking, event):
    from .notifications import queue_event
    queue_event('lessons', booking, event, staff=True, client=False)


@require_POST
def start(request, pk):
    if not owner(request):
        return error('bookingAuth')
    with transaction.atomic():
        policy(lock=True)
        booking = (Booking.objects.select_for_update(of=('self',)).select_related('slot', 'client_identity', 'direction', 'series')
                   .filter(pk=pk, owner=request.user, cancelled=False, completed=False).first())
        slot = booking.slot if booking else None
        now = timezone.now()
        if (not booking or not slot.auto_reserved or slot.start <= now or not booking.direction.visible
                or not matches_expected_slot(request.POST, slot)):
            return JsonResponse({'code': 'appointmentChanged'}, status=409)
        if booking_paused(now):
            return error('bookingPaused')
        if not allowed(booking.client_identity):
            return JsonResponse({'code': 'weeklyTrusted'}, status=403)
        series = booking.series
        if not (series and series.active):
            local = slot.start.astimezone(MADRID)
            day = local.date()
            following = day + WEEK
            if series:
                # Switched on again: weeks that were already handled stay as they are.
                handled = series.next_day - timedelta(days=series.next_day.weekday())
                following = first_after(max(following, handled), day.weekday())
            series = series or WeeklySeries(owner=request.user)
            series.client_identity, series.direction = booking.client_identity, booking.direction
            series.weekday, series.clock, series.duration = day.weekday(), local.time(), slot.duration
            series.first_day, series.next_day = day, following
            series.details = {field: getattr(booking, field) for field in COPIED}
            series.active, series.stopped, series.stop_reason = True, None, ''
            series.save()
            Booking.objects.filter(pk=booking.pk).update(series=series)
            notify(booking, 'weekly')
    extend(series)
    return JsonResponse({'ok': True})


@require_POST
@transaction.atomic
def finish(request, pk):
    if not owner(request):
        return error('bookingAuth')
    policy(lock=True)
    rows = WeeklySeries.objects.filter(pk=pk, owner=request.user)
    if not rows.exists():
        return JsonResponse({'code': 'appointmentChanged'}, status=404)
    if stop(rows, 'client'):
        last = Booking.objects.filter(series_id=pk, cancelled=False).order_by('-slot__start').first()
        if last:
            notify(last, 'weeklyEnd')
    return JsonResponse({'ok': True})


def cancel_future(rows):
    """The owner stops the series and frees all its future lessons."""
    from .notifications import queue_event
    count = 0
    for series in rows:
        stop(WeeklySeries.objects.filter(pk=series.pk), 'owner')
        for booking in Booking.objects.select_related('slot').filter(series=series, cancelled=False, completed=False,
                                                                     slot__start__gt=timezone.now()):
            booking.cancelled = True
            booking.save(update_fields=['cancelled'])
            queue_event('lessons', booking, 'cancelled')
            count += 1
    return count


def summary(user, now):
    today = str(now.astimezone(MADRID).date())
    return [dict(id=s.pk, active=s.active, weekday=s.weekday, clock=f'{s.clock:%H:%M}', duration=s.duration,
                 source=s.direction.source, target=s.direction.target, learner=s.details.get('learner', ''),
                 skipped=[d for d in s.skipped if d >= today] if s.active else [])
            for s in WeeklySeries.objects.filter(owner=user).select_related('direction').order_by('pk')]
