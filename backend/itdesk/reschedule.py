"""Private, atomic relocation of an automatically reserved IT appointment."""
from datetime import date, timedelta
import re

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from lessons.appointment_policy import can_change_appointment
from lessons.booking_protection import browser_response, check, record_move
from lessons.client_auth import owner
from lessons.models import CalendarSlot, CalendarUnit
from lessons.schedule import eligible, end_of, fits, intervals, month_availability, parse_start, policy, spec, booking_paused

from .models import Inquiry


def denial(code, status):
    return JsonResponse({'code':code}, status=status)


def find_inquiry(request, ref, lock=False):
    rows = Inquiry.objects.filter(ref=ref, email=request.user.email.lower())
    return (rows.select_for_update() if lock else rows.select_related('slot')).first()


def movable(inquiry, slot):
    return bool(inquiry.status == 'confirmed' and slot and slot.auto_reserved)


@never_cache
@require_GET
def availability(request, ref):
    if not owner(request):
        return denial('bookingAuth', 401)
    inquiry = find_inquiry(request, ref)
    if not inquiry:
        return denial('appointmentChanged', 404)
    if not movable(inquiry, inquiry.slot):
        return denial('appointmentChanged', 409)
    slot = inquiry.slot
    now = timezone.now()
    if not can_change_appointment(slot.start, now):
        return denial('changeTooLate', 409)
    try:
        month = request.GET.get('month','')
        if not re.fullmatch(r'\d{4}-\d{2}', month):
            raise ValueError
        first = date.fromisoformat(month+'-01')
        if not 1900 <= first.year < 9999:
            raise ValueError
        until = (first.replace(day=28)+timedelta(days=4)).replace(day=1)
        result = month_availability(first, until, inquiry.mode, inquiry.consultation_mode,
                                    policy(), now, existing=slot)
    except (ValueError, OverflowError):
        return denial('moveTimeUnavailable', 400)
    result.update(expectedStart=slot.start, expectedDuration=slot.duration)
    return JsonResponse(result)


@never_cache
@require_POST
def move(request, ref):
    if not owner(request):
        return denial('bookingAuth', 401)
    try:
        expected = parse_datetime(request.POST.get('expectedStart',''))
        duration = request.POST.get('expectedDuration','')
        new_start = parse_start(request.POST.get('preferred',''))
        if (expected is None or timezone.is_naive(expected)
                or not re.fullmatch(r'[0-9]{1,4}', duration)):
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        return denial('moveTimeUnavailable', 400)
    try:
        with transaction.atomic():
            settings = policy(lock=True)
            inquiry = find_inquiry(request, ref, lock=True)
            if not inquiry:
                return denial('appointmentChanged', 404)
            slot = CalendarSlot.objects.select_for_update().filter(pk=inquiry.slot_id).first()
            if not movable(inquiry, slot):
                return denial('appointmentChanged', 409)
            # A repeated successful request is a no-op, not another transfer.
            # Any other stale confirmation must be refreshed before a write.
            if new_start == slot.start:
                return JsonResponse({'ok':True})
            if expected != slot.start or int(duration) != slot.duration:
                return denial('appointmentChanged', 409)
            now = timezone.now()
            if booking_paused(now):
                return denial('bookingPaused', 409)
            if not can_change_appointment(slot.start, now):
                return denial('changeTooLate', 409)
            _, _, next_day = spec(inquiry.mode, inquiry.consultation_mode)
            if (not eligible(new_start, slot.duration, slot.travel_pair, next_day, settings, now)
                    or not fits(new_start, slot.duration, slot.travel_pair,
                                intervals(new_start, end_of(new_start, slot.duration), exclude=slot.pk))):
                return denial('moveTimeUnavailable', 409)
            identity, denied = check(request, moving=True)
            if denied is not None:
                return browser_response(request, denied)
            previous_start = slot.start
            # The ordinary admin model deliberately disallows moving a linked
            # slot. Here only its start is changed, under the same schedule
            # lock, after validating original duration + independent travel
            # boundaries. Rebuild the unique calendar units atomically.
            slot.start = new_start
            CalendarSlot.objects.filter(pk=slot.pk).update(start=new_start)
            slot.units.all().delete()
            CalendarUnit.objects.bulk_create([CalendarUnit(slot=slot, instant=tick) for tick in slot.ticks()])
            inquiry.preferred = request.POST['preferred']
            inquiry.save(update_fields=['preferred'])
            record_move(identity, 'it', inquiry.ref, previous_start, new_start)
            from lessons.notifications import queue_event
            # Refresh the cached related slot after the atomic transfer.
            inquiry.slot = slot
            queue_event("it", inquiry, "rescheduled", staff=True, previous=(previous_start, slot.duration))
    except (IntegrityError, ValueError, OverflowError):
        # The transaction rolls back every change, including the old interval,
        # audit event and notifications, on a conflicting unique calendar unit.
        return denial('moveTimeUnavailable', 409)
    return browser_response(request, JsonResponse({'ok':True}))
