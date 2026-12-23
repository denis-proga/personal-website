"""Existing self-service actions share the same 24-hour boundary."""
from datetime import timedelta, timezone as utc_timezone

from django.utils import timezone


def can_change_appointment(start, now=None):
    if start is None:
        return True
    now = now or timezone.now()
    # Compare real elapsed hours, including Barcelona's DST changeover.
    return start.astimezone(utc_timezone.utc) - now.astimezone(utc_timezone.utc) >= timedelta(hours=24)
