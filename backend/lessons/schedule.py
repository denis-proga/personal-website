"""One scheduling policy for IT, lessons and private blocks. UTC instants;
business dates / opening hours are always Europe/Madrid."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from zoneinfo import ZoneInfo
from django.conf import settings as app_settings
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

MADRID = ZoneInfo('Europe/Madrid')
UTC = utc_timezone.utc
STEP = 15
MAX_TRAVEL = 180


def policy(lock=False):
    from .models import SchedulePolicy
    if lock:
        # A real row update serializes writers in PostgreSQL and SQLite.
        # All calendar writes take this lock BEFORE reading intervals.
        if not connection.in_atomic_block:
            raise RuntimeError('Schedule writes require an atomic transaction.')
        SchedulePolicy.objects.filter(pk=1).update(serial=1)
    return SchedulePolicy.objects.get(pk=1)


def travel_pair(travel):
    # Existing booking formats still supply one symmetric default; manual
    # blocks can supply independent before/after values.
    return (travel, travel) if isinstance(travel, int) else travel


def window(day, settings, travel=0):
    if day.weekday() not in settings.working_days:
        return None
    midnight = datetime.combine(day, time(), tzinfo=MADRID)
    before, after = travel_pair(travel)
    return (midnight + timedelta(minutes=settings.opens + before)).astimezone(UTC), (
        midnight + timedelta(minutes=settings.closes - after)).astimezone(UTC)


LESSON_LENGTHS = (60, 90, 120)


def spec(mode, method='', minutes=None):
    """Duration, default travel and whether the earliest day is tomorrow."""
    if mode == 'lesson' and method in ('online', 'home') and minutes in LESSON_LENGTHS:
        return minutes, 60 if method == 'home' else 0, method == 'home'
    if mode == 'advice' and method in ('online', 'home'):
        return 60, 60 if method == 'home' else 0, method == 'home'
    if mode == 'remote':
        return 120, 0, False
    if mode == 'visit':
        return 120, 60, True
    if mode == 'project' and method in ('online', 'home'):
        return 120, 60 if method == 'home' else 0, True
    raise ValueError('Invalid appointment format')


def end_of(start, duration):
    return start.astimezone(UTC) + timedelta(minutes=duration)


def intervals(start, end, exclude=None):
    from .models import CalendarSlot
    # Slot duration is at most 24 hours; one additional day covers travel.
    return list(CalendarSlot.objects.filter(start__gte=start-timedelta(days=2),
        start__lt=end+timedelta(days=2)).exclude(pk=exclude).order_by('start'))


def candidate_event(start, duration, travel, *, visit):
    from .day_plan import Event, ONLINE, VISIT
    before, after = travel_pair(travel)
    return Event('candidate', start.astimezone(UTC), end_of(start, duration), VISIT if visit else ONLINE,
                 before, after, client=True)


def fits(start, duration, travel, others, settings, *, visit, provisional=False):
    """May a client appointment be added to the current calendar?

    `provisional` is used before the real trips are known: only the smallest
    legal reserve is required, the final write checks calculated values.
    """
    from . import day_plan
    events = [day_plan.event(slot) for slot in others]
    if provisional:
        travel = day_plan.BUFFER
    item = candidate_event(start, duration, travel, visit=visit)
    adjusted = day_plan.provisional(events, item.start, item.end) if provisional else None
    return day_plan.accepts(events, item, settings, adjusted=adjusted)


def within_hours(start, duration, travel, settings):
    starts = start.astimezone(UTC)
    bounds = window(starts.astimezone(MADRID).date(), settings, travel)
    return bool(bounds and bounds[0] <= starts and end_of(starts, duration) <= bounds[1])


def booking_paused(now=None):
    now = now or timezone.now()
    return app_settings.BOOKING_NIGHT_PAUSE_ENABLED and now.astimezone(MADRID).hour < 6


def eligible(start, duration, travel, next_day, settings, now):
    if booking_paused(now):
        return False
    if start.minute % STEP or start.second or start.microsecond:
        return False
    if next_day:
        if start.astimezone(MADRID).date() <= now.astimezone(MADRID).date():
            return False
    elif start < now.astimezone(UTC) + timedelta(hours=3):
        return False
    return within_hours(start, duration, travel, settings)


def slot_problems(slot, settings):
    """Problems that saving this slot would add to the existing calendar."""
    from . import day_plan
    from .models import CalendarSlot
    others = [day_plan.event(s) for s in intervals(slot.start, end_of(slot.start, slot.duration), slot.pk)]
    old = CalendarSlot.objects.filter(pk=slot.pk).first() if slot.pk else None
    before = day_plan.shortages([*others, day_plan.event(old)] if old else others, settings)
    return day_plan.worse(before, day_plan.shortages([*others, day_plan.event(slot)], settings))


def validate_slot(slot, settings):
    if slot.auto_reserved and not within_hours(slot.start, slot.duration, slot.travel_pair, settings):
        raise ValidationError('Встреча и дорога должны помещаться в рабочий день.')
    if slot_problems(slot, settings):
        raise ValidationError('Недостаточно времени: пересечение с другой записью или временем на дорогу.')


def parse_start(value):
    local = datetime.strptime(value, '%Y-%m-%d %H:%M')
    start = local.replace(tzinfo=MADRID).astimezone(UTC)
    if start.astimezone(MADRID).replace(tzinfo=None) != local:
        raise ValueError('Nonexistent time')
    # A local repeated DST hour cannot be booked ambiguously.
    if local.replace(tzinfo=MADRID, fold=0).utcoffset() != local.replace(tzinfo=MADRID, fold=1).utcoffset():
        raise ValueError('Ambiguous time')
    return start


def day_bounds(day):
    midnight = datetime.combine(day, time(), tzinfo=MADRID)
    return midnight, midnight + timedelta(days=1)


def open_time(events, base, start, duration, travel, settings, visit, provisional=False):
    """Same rules as fits(), with the unchanged part of the day precomputed."""
    from . import day_plan
    item = candidate_event(start, duration, day_plan.BUFFER if provisional else travel, visit=visit)
    adjusted = day_plan.provisional(events, item.start, item.end) if provisional else None
    return day_plan.accepts(events, item, settings, adjusted=adjusted, base=base)


def month_availability(first, until, mode, method, settings, now=None, *, existing=None, routing=False, minutes=None):
    now = now or timezone.now()
    duration, travel, next_day = spec(mode, method, minutes)
    visit = bool(travel)
    if existing is not None:
        duration, travel = existing.duration, existing.travel_pair
    if routing:
        # Candidate times are provisional: the authenticated final write
        # calculates actual transit and revalidates the calendar.
        travel = 0
    others = intervals(datetime.combine(first, time(), tzinfo=MADRID),
                       datetime.combine(until, time(), tzinfo=MADRID),
                       exclude=existing.pk if existing is not None else None)
    from . import day_plan
    events = [day_plan.event(slot) for slot in others]
    days = {}
    day = first
    while day < until:
        bounds = window(day, settings, travel)
        times = []
        around = day_plan.nearby(events, *day_bounds(day))
        base = day_plan.shortages(around, settings)
        if bounds:
            start, end = bounds
            while end_of(start, duration) <= end:
                local = start.astimezone(MADRID)
                label = local.strftime('%Y-%m-%d %H:%M')
                try:
                    valid = parse_start(label) == start
                except ValueError:
                    valid = False
                if (valid and (existing is None or start != existing.start)
                        and eligible(start, duration, travel, next_day, settings, now)
                        and open_time(around, base, start, duration, travel, settings, visit, routing)):
                    times.append(local.strftime('%H:%M'))
                start += timedelta(minutes=STEP)
        days[day.isoformat()] = times
        day += timedelta(days=1)
    return {'days':days, 'duration':duration, 'travel':travel, 'today':now.astimezone(MADRID).date().isoformat(),
            'opens':settings.opens, 'closes':settings.closes, 'bookingPaused':booking_paused(now), 'routing':routing}


# Public weekly view: no identifiers, services, addresses, client names,
# appointment categories, or distinction between travel and an appointment.
DISPLAY_OPEN = 360
DISPLAY_CLOSE = 1440
PUBLIC_WEEKS = 5


def shown_reserves(events):
    """Travel minutes displayed before and after every event, in order."""
    from . import day_plan
    line = sorted((e for e in events if e.placed), key=lambda e: e.start)
    shown = {e.key: (e.before, e.after) for e in events}
    for first, second in zip(line, line[1:]):
        if (day_plan.VISIT not in (first.kind, second.kind) or day_plan.UNKNOWN == first.kind
                or day_plan.last_day(first) != day_plan.day_of(second.start)):
            continue
        shown[first.key] = (shown[first.key][0], day_plan.leg(first, second))
        if second.kind == day_plan.VISIT:
            shown[second.key] = (day_plan.BUFFER, shown[second.key][1])
    return [shown[e.key] for e in events]


def public_week(offset, settings, now=None):
    if not 0 <= offset < PUBLIC_WEEKS:
        raise ValueError('Week outside the public booking view')
    now = now or timezone.now()
    today = now.astimezone(MADRID).date()
    first = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    midnight = datetime.combine(first, time(), tzinfo=MADRID)
    other_slots = intervals(midnight.astimezone(UTC),
                            (midnight + timedelta(days=7)).astimezone(UTC))
    # Include the travel time around each appointment. Between two places the
    # trip is shown once, right after the first one, so the waiting time near
    # the next client remains visibly open for online appointments.
    from . import day_plan
    events = [day_plan.event(slot) for slot in other_slots]
    reserves = shown_reserves(events)
    occupied = [(slot.start - timedelta(minutes=before), end_of(slot.start, slot.duration) + timedelta(minutes=after))
                for slot, (before, after) in zip(other_slots, reserves)]
    # Preserve the occupied union, but give each consecutive appointment a
    # visible boundary. Shared transit is allocated once, to the earlier
    # event where possible; neither actual meeting is cut in half.
    divisions = []
    for (left, left_reserve), (right, right_reserve) in zip(zip(other_slots, reserves), zip(other_slots[1:], reserves[1:])):
        left_end = end_of(left.start, left.duration)
        right_start = right.start
        left_busy_end = left_end + timedelta(minutes=left_reserve[1])
        right_busy_start = right_start - timedelta(minutes=right_reserve[0])
        if left_end <= right_start and right_busy_start <= left_busy_end:
            divisions.append(min(left_busy_end, right_start))
    days = []
    for i in range(7):
        day = first + timedelta(days=i)
        local_midnight = datetime.combine(day, time(), tzinfo=MADRID)
        lo = (local_midnight + timedelta(minutes=DISPLAY_OPEN)).astimezone(UTC)
        hi = (local_midnight + timedelta(minutes=DISPLAY_CLOSE)).astimezone(UTC)
        bounds = window(day, settings)
        candidates = list(occupied)
        if bounds is None:
            candidates.append((lo, hi))
        else:
            candidates.extend([(lo, bounds[0]), (bounds[1], hi)])

        def minutes(instant):
            local = instant.astimezone(MADRID).replace(tzinfo=None)
            return int((local - local_midnight.replace(tzinfo=None)).total_seconds() // 60)

        ranges = sorted((minutes(max(start, lo)), minutes(min(end, hi)))
                        for start, end in candidates if max(start, lo) < min(end, hi))
        merged = []
        for start, end in ranges:
            if merged and start < merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        if bounds is not None:
            dividers = sorted({minutes(d) for d in divisions if bounds[0] < d < bounds[1] and lo < d < hi})
            segmented = []
            for start, end in merged:
                split = [start, *(d for d in dividers if start < d < end), end]
                segmented.extend([[a,b] for a,b in zip(split,split[1:])])
            merged = segmented
        # A clickable half-hour cell represents the minimum appointment:
        # one hour of online consultation. Use the same lead-time, working
        # hours and two-sided travel rules as the actual reservation.
        duration, travel, next_day = spec('advice', 'online')
        starts = []
        if bounds is not None and day >= today:
            around = day_plan.nearby(events, *day_bounds(day))
            base = day_plan.shortages(around, settings)
            for minute in range(DISPLAY_OPEN, DISPLAY_CLOSE - duration + 1, 30):
                start = (local_midnight + timedelta(minutes=minute)).astimezone(UTC)
                # The website rejects a week in which an open time overlaps an
                # occupied block, so shown travel is never offered here.
                if (not any(busy_from < minute + duration and minute < busy_to for busy_from, busy_to in merged)
                        and eligible(start, duration, travel, next_day, settings, now)
                        and open_time(around, base, start, duration, travel, settings, False)):
                    starts.append(minute)
        days.append({'date': day.isoformat(), 'busy': merged, 'starts': starts})
    return {'version': 1, 'week': offset, 'weekStart': first.isoformat(),
            'now': now.astimezone(UTC).isoformat(), 'today': today.isoformat(),
            'scheduleRevision': 2,
            'opens': DISPLAY_OPEN, 'closes': DISPLAY_CLOSE, 'days': days, 'bookingPaused':booking_paused(now)}
