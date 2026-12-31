"""Private, atomic relocation of an automatically reserved appointment.

Lessons use the same code with their own Source, see lessons/lesson_booking.py.
"""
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
from . import rerouting, routing


def denial(code, status):
    return JsonResponse({'code':code}, status=status)


class Source:
    """How to find an appointment and record its move; IT by default."""
    scope = kind = 'it'

    def rows(self, request, ref):
        return Inquiry.objects.filter(ref=ref, email=request.user.email.lower())

    def find(self, request, ref, lock=False):
        rows = self.rows(request, ref)
        return (rows.select_for_update() if lock else rows.select_related('slot')).first()

    def movable(self, item, slot):
        return bool(item.status == 'confirmed' and slot and slot.auto_reserved)

    def moved(self, item, preferred):
        item.preferred = preferred
        item.save(update_fields=['preferred'])


IT = Source()


@never_cache
@require_GET
def availability(request, ref, source=IT):
    if not owner(request):
        return denial('bookingAuth', 401)
    inquiry = source.find(request, ref)
    if not inquiry:
        return denial('appointmentChanged', 404)
    if not source.movable(inquiry, inquiry.slot):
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
                                    policy(), now, existing=slot, minutes=slot.duration, routing=bool(routing.home_visit(inquiry) and routing.policy_snapshot()))
    except (ValueError, OverflowError):
        return denial('moveTimeUnavailable', 400)
    result.update(expectedStart=slot.start, expectedDuration=slot.duration)
    if result.get('routing'):
        result['routingProvider'] = routing.provider()
    return JsonResponse(result)


@never_cache
@require_POST
def move(request, ref, source=IT):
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
    # Auth, old interval, quota rules and provisional schedule before Google.
    context = plan = None
    original_reserve = original_state = None
    initial = source.find(request, ref)
    if initial and source.movable(initial, initial.slot) and routing.home_visit(initial) and initial.slot.start != new_start:
        with transaction.atomic():
            schedule = policy(lock=True)
            initial = source.find(request, ref, lock=True)
            old = initial.slot if initial else None
            if not initial or not source.movable(initial, old) or expected != old.start or int(duration) != old.duration:
                return denial('appointmentChanged', 409)
            now = timezone.now()
            if booking_paused(now):
                return denial('bookingPaused', 409)
            if not can_change_appointment(old.start, now):
                return denial('changeTooLate', 409)
            context = routing.capture(initial,new_start,old.duration,exclude=old.pk)
            original_reserve = old.travel_pair
            original_state = old.routing_state
            if context:
                _, denied = check(request, moving=True)
                if denied is not None:
                    return browser_response(request, denied)
                _, _, next_day = spec(initial.mode, initial.consultation_mode, old.duration)
                if (not eligible(new_start,old.duration,0,next_day,schedule,now)
                        or not fits(new_start,old.duration,0,intervals(new_start,end_of(new_start,old.duration),exclude=old.pk),
                                    schedule, visit=True, provisional=True)):
                    return denial('moveTimeUnavailable',409)
        try:
            plan = routing.calculate(context, request.user.email)
            if plan and original_state == 'manual':
                plan = plan._replace(before=max(plan.before,original_reserve[0]),after=max(plan.after,original_reserve[1]),
                        state='fallback' if plan.state == 'fallback' else 'manual')
        except routing.TooFar:
            return denial('routeTooFar',409)
    try:
        with transaction.atomic():
            settings = policy(lock=True)
            inquiry = source.find(request, ref, lock=True)
            if not inquiry:
                return denial('appointmentChanged', 404)
            slot = CalendarSlot.objects.select_for_update().filter(pk=inquiry.slot_id).first()
            if not source.movable(inquiry, slot):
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
            _, _, next_day = spec(inquiry.mode, inquiry.consultation_mode, slot.duration)
            if routing.home_visit(inquiry):
                if routing.capture(inquiry,new_start,slot.duration,exclude=slot.pk) != context:
                    return denial('moveTimeUnavailable',409)
                if slot.travel_pair != original_reserve or slot.routing_state != original_state:
                    return denial('appointmentChanged',409)
            travel = plan[:2] if plan else slot.travel_pair
            others = intervals(new_start, end_of(new_start, slot.duration), exclude=slot.pk)
            if plan:
                others = rerouting.planned(others, context, plan)
            if (not eligible(new_start, slot.duration, travel, next_day, settings, now)
                    or not fits(new_start, slot.duration, travel, others, settings,
                                visit=routing.home_visit(inquiry))):
                return denial('moveTimeUnavailable', 409)
            identity, denied = check(request, moving=True)
            if denied is not None:
                return browser_response(request, denied)
            previous_start = slot.start
            # The ordinary admin model deliberately disallows moving a linked
            # slot. Here only its start is changed, under the same schedule
            # lock, after validating original duration + independent travel
            # boundaries. Rebuild the unique calendar units atomically.
            old_neighbors = routing.neighbor_slots(previous_start, end_of(previous_start, slot.duration), slot.pk)
            slot.start = new_start
            if plan:
                slot.travel_before_minutes, slot.travel_after_minutes, slot.routing_state = plan[:3]
                for field, value in rerouting.home_reserves(context, plan).items():
                    setattr(slot, field, value)
                rerouting.book_neighbors(context, plan, moved=True)
            elif slot.routing_state:
                slot.routing_state = 'fallback'
                slot.home_before_minutes = slot.home_after_minutes = None
            CalendarSlot.objects.filter(pk=slot.pk).update(start=new_start,
                travel_before_minutes=slot.travel_before_minutes,travel_after_minutes=slot.travel_after_minutes,
                home_before_minutes=slot.home_before_minutes,home_after_minutes=slot.home_after_minutes,
                routing_state=slot.routing_state)
            if routing.home_visit(inquiry):
                rerouting.join(*old_neighbors)
            slot.units.all().delete()
            CalendarUnit.objects.bulk_create([CalendarUnit(slot=slot, instant=tick) for tick in slot.ticks()])
            source.moved(inquiry, request.POST['preferred'])
            record_move(identity, source.kind, ref, previous_start, new_start)
            from lessons.notifications import queue_event
            # Refresh the cached related slot after the atomic transfer.
            inquiry.slot = slot
            queue_event(source.scope, inquiry, "rescheduled", staff=True, previous=(previous_start, slot.duration))
            if plan and plan.state == 'fallback':
                queue_event(source.scope, inquiry, "route", staff=True, client=False)
    except (IntegrityError, ValueError, OverflowError):
        # The transaction rolls back every change, including the old interval,
        # audit event and notifications, on a conflicting unique calendar unit.
        return denial('moveTimeUnavailable', 409)
    return browser_response(request, JsonResponse({'ok':True,'routingState':slot.routing_state}))
