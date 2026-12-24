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


def mark_route_review(*starts, exclude=None):
    """Existing reservations stay intact; changed daily plans need owner review."""
    from .models import CalendarSlot
    dates = {start.astimezone(MADRID).date() for start in starts if start}
    for day in dates:
        first = datetime.combine(day, time(), tzinfo=MADRID)
        last = first + timedelta(days=1)
        CalendarSlot.objects.filter(start__gte=first, start__lt=last,
            start__gt=timezone.now(), routing_state='computed').exclude(pk=exclude).update(routing_state='fallback')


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


def spec(mode, method=''):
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


def fits(start, duration, travel, others):
    start = start.astimezone(UTC)
    end = end_of(start, duration)
    before, after = travel_pair(travel)
    for other in others:
        other_before, other_after = other.travel_pair
        other_end = end_of(other.start, other.duration)
        # One shared transit interval, not two journeys added together.
        # Only the outgoing side of the earlier appointment and incoming
        # side of the later one matter, including when one side is zero.
        if end <= other.start:
            if end + timedelta(minutes=max(after, other_before)) > other.start:
                return False
        elif other_end <= start:
            if other_end + timedelta(minutes=max(other_after, before)) > start:
                return False
        else:
            return False
    return True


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


def validate_slot(slot, settings):
    start = slot.start
    if slot.auto_reserved and not within_hours(start, slot.duration, slot.travel_pair, settings):
        raise ValidationError('Встреча и дорога должны помещаться в рабочий день.')
    if not fits(start, slot.duration, slot.travel_pair,
                intervals(start, end_of(start, slot.duration), slot.pk)):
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


def month_availability(first, until, mode, method, settings, now=None, *, existing=None, routing=False):
    now = now or timezone.now()
    duration, travel, next_day = spec(mode, method)
    if existing is not None:
        duration, travel = existing.duration, existing.travel_pair
    if routing:
        # Candidate times are provisional: the authenticated final write
        # calculates actual transit and revalidates the calendar.
        travel = 0
    others = intervals(datetime.combine(first, time(), tzinfo=MADRID),
                       datetime.combine(until, time(), tzinfo=MADRID),
                       exclude=existing.pk if existing is not None else None)
    days = {}
    day = first
    while day < until:
        bounds = window(day, settings, travel)
        times = []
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
                        and fits(start, duration, travel, others)):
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


def public_week(offset, settings, now=None):
    if not 0 <= offset < PUBLIC_WEEKS:
        raise ValueError('Week outside the public booking view')
    now = now or timezone.now()
    today = now.astimezone(MADRID).date()
    first = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    midnight = datetime.combine(first, time(), tzinfo=MADRID)
    other_slots = intervals(midnight.astimezone(UTC),
                            (midnight + timedelta(days=7)).astimezone(UTC))
    # Include the existing appointment's travel buffer on either side.
    # Candidate-specific duration, lead time and additional travel are checked
    # separately by the authoritative availability and submission endpoints.
    occupied = [(slot.start - timedelta(minutes=slot.travel_pair[0]),
                 end_of(slot.start, slot.duration) + timedelta(minutes=slot.travel_pair[1]))
                for slot in other_slots]
    # Preserve the occupied union, but give each consecutive appointment a
    # visible boundary. Shared transit is allocated once, to the earlier
    # event where possible; neither actual meeting is cut in half.
    divisions = []
    for left, right in zip(other_slots, other_slots[1:]):
        left_end = end_of(left.start, left.duration)
        right_start = right.start
        left_busy_end = left_end + timedelta(minutes=left.travel_pair[1])
        right_busy_start = right_start - timedelta(minutes=right.travel_pair[0])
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
            for minute in range(DISPLAY_OPEN, DISPLAY_CLOSE - duration + 1, 30):
                start = (local_midnight + timedelta(minutes=minute)).astimezone(UTC)
                if (eligible(start, duration, travel, next_day, settings, now)
                        and fits(start, duration, travel, other_slots)):
                    starts.append(minute)
        days.append({'date': day.isoformat(), 'busy': merged, 'starts': starts})
    return {'version': 1, 'week': offset, 'weekStart': first.isoformat(),
            'now': now.astimezone(UTC).isoformat(), 'today': today.isoformat(),
            'scheduleRevision': 2,
            'opens': DISPLAY_OPEN, 'closes': DISPLAY_CLOSE, 'days': days, 'bookingPaused':booking_paused(now)}
