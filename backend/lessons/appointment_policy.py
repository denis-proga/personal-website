"""Existing self-service actions share the same 24-hour boundary."""
from datetime import timedelta, timezone as utc_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime


def can_change_appointment(start, now=None):
    if start is None:
        return True
    now = now or timezone.now()
    # Compare real elapsed hours, including Barcelona's DST changeover.
    return start.astimezone(utc_timezone.utc) - now.astimezone(utc_timezone.utc) >= timedelta(hours=24)


def matches_expected_slot(data, slot):
    """Old clients omit the token; current dialogs must match what was shown."""
    if 'expectedStart' not in data:
        return True
    expected = data.get('expectedStart','')
    duration = data.get('expectedDuration','')
    if not slot:
        return expected == '' and duration == ''
    try:
        return parse_datetime(expected) == slot.start and int(duration) == slot.duration
    except (TypeError, ValueError, OverflowError):
        return False
