"""One scheduling policy for IT, lessons and private blocks. UTC instants;
business dates / opening hours are always Europe/Madrid."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

MADRID = ZoneInfo('Europe/Madrid')
UTC = utc_timezone.utc
STEP = 15
MAX_TRAVEL = 60


def policy(lock=False):
    from .models import SchedulePolicy
    if lock:
        # A real row update serializes writers in PostgreSQL and SQLite.
        # All calendar writes take this lock BEFORE reading intervals.
        if not connection.in_atomic_block:
            raise RuntimeError('Schedule writes require an atomic transaction.')
        SchedulePolicy.objects.filter(pk=1).update(serial=1)
    return SchedulePolicy.objects.get(pk=1)


def window(day, settings, travel=0):
    if day.weekday() not in settings.working_days:
        return None
    midnight = datetime.combine(day, time(), tzinfo=MADRID)
    return (midnight + timedelta(minutes=settings.opens + travel)).astimezone(UTC), (
        midnight + timedelta(minutes=settings.closes - travel)).astimezone(UTC)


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
    for other in others:
        gap = timedelta(minutes=max(travel, other.travel_minutes))
        if start < end_of(other.start, other.duration) + gap and end + gap > other.start:
            return False
    return True


def within_hours(start, duration, travel, settings):
    starts = start.astimezone(UTC)
    bounds = window(starts.astimezone(MADRID).date(), settings, travel)
    return bool(bounds and bounds[0] <= starts and end_of(starts, duration) <= bounds[1])


def eligible(start, duration, travel, next_day, settings, now):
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
    if slot.auto_reserved and not within_hours(start, slot.duration, slot.travel_minutes, settings):
        raise ValidationError('Встреча и дорога должны помещаться в рабочий день.')
    if not fits(start, slot.duration, slot.travel_minutes,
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


def month_availability(first, until, mode, method, settings, now=None):
    now = now or timezone.now()
    duration, travel, next_day = spec(mode, method)
    others = intervals(datetime.combine(first, time(), tzinfo=MADRID),
                       datetime.combine(until, time(), tzinfo=MADRID))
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
                if valid and eligible(start, duration, travel, next_day, settings, now) and fits(start, duration, travel, others):
                    times.append(local.strftime('%H:%M'))
                start += timedelta(minutes=STEP)
        days[day.isoformat()] = times
        day += timedelta(days=1)
    return {'days':days, 'duration':duration, 'travel':travel, 'today':now.astimezone(MADRID).date().isoformat()}
