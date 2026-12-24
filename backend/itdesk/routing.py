"""Private transit planning; no provider calls during calendar reads or DB locks.

Only the application reservation (with safety margin, not raw ETA) is stored.
Home is the default when no neighboring location is scheduled. Direct legs
connect consecutive places; existing calendar buffers remain protected.
"""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
import json
import re
import time

import requests
from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from lessons.client_auth import digest, email_identity
from lessons.models import CalendarSlot, RouteQuota, TravelPolicy
from lessons.schedule import MADRID, UTC, MAX_TRAVEL, end_of, intervals
from .models import Inquiry

URL = 'https://routes.googleapis.com/directions/v2:computeRoutes'
MASK = 'routes.duration,geocodingResults.origin,geocodingResults.destination'
MARGIN = 15 * 60
# The three-hour ceiling includes the safety margin.
MAX_SECONDS = MAX_TRAVEL * 60 - MARGIN
MAX_CLIENT_DAY = 12
FALLBACK = 60
EXACT_TYPES = {'street_address', 'premise', 'subpremise'}


class TooFar(Exception):
    pass


class UnknownRoute(Exception):
    pass


def policy_snapshot():
    cfg = TravelPolicy.objects.get(pk=1)
    return cfg if cfg.enabled else None


def home_visit(inquiry):
    return inquiry.mode == 'visit' or (inquiry.mode in ('advice', 'project') and inquiry.consultation_mode == 'home')


def address(inquiry):
    if not all((inquiry.street, inquiry.street_number, inquiry.city, inquiry.province)):
        return ''
    # Building only; no apartment/floor/door, client name, email or task data.
    return ', '.join(part for part in (
        f'{inquiry.street} {inquiry.street_number}', inquiry.postal_code,
        inquiry.city, inquiry.province, 'España') if part)


def location_for(slot, cfg):
    if slot.service == 'it':
        inquiry = Inquiry.objects.filter(slot_id=slot.pk).first()
        if inquiry:
            return address(inquiry) if home_visit(inquiry) else cfg.home_address
        return ''
    if slot.service == 'lesson':
        return cfg.home_address
    if slot.service == 'blocked' and slot.route_address.strip():
        return slot.route_address.strip()
    if slot.category == 'work':
        return cfg.work_address
    if slot.category == 'college':
        return cfg.college_address
    # Personal events and unlinked IT blocks have unknown locations.
    return ''


@dataclass(frozen=True)
class Neighbor:
    pk: int
    start: object
    duration: int
    travel: tuple
    address: str


@dataclass(frozen=True)
class Context:
    home: str
    work: str
    college: str
    target: str
    start: object
    duration: int
    previous: Neighbor | None
    following: Neighbor | None


def capture(inquiry, start, duration, *, exclude=None):
    """Call under the schedule lock, then compare again before writing."""
    cfg = policy_snapshot()
    if not cfg or not home_visit(inquiry):
        return None
    end = end_of(start, duration)
    day = start.astimezone(MADRID).date()
    same_day = [s for s in intervals(start, end, exclude)
                if s.start.astimezone(MADRID).date() == day]
    prior = [s for s in same_day if end_of(s.start, s.duration) <= start]
    following = [s for s in same_day if s.start >= end]
    def neighbor(slot):
        return Neighbor(slot.pk, slot.start, slot.duration, slot.travel_pair, location_for(slot, cfg))
    return Context(cfg.home_address, cfg.work_address, cfg.college_address, address(inquiry),
                   start, duration,
                   neighbor(max(prior, key=lambda s:end_of(s.start,s.duration))) if prior else None,
                   neighbor(min(following,key=lambda s:s.start)) if following else None)


def provider():
    value = settings.TRANSIT_ROUTE_PROVIDER
    return value if value in ('google', 'tmb') else ''


def limits():
    if provider() == 'tmb':
        return settings.TMB_ROUTE_DAY_LIMIT, settings.TMB_ROUTE_MONTH_LIMIT
    return settings.GOOGLE_ROUTES_DAY_LIMIT, settings.GOOGLE_ROUTES_MONTH_LIMIT


def take_credit(email):
    """Consume before every attempt (including faults); no HTTP while locked."""
    if any(not getattr(block, '_from_testcase', False) for block in connection.atomic_blocks):
        raise RuntimeError('Routing may not call a provider inside a database transaction.')
    try:
        with transaction.atomic():
            row = RouteQuota.objects.select_for_update().get(pk=1)
            day = timezone.now().astimezone(UTC).date()
            month = day.strftime('%Y-%m')
            if row.month != month:
                row.month, row.month_used = month, 0
            if row.day != day:
                row.day, row.day_used, row.clients = day, 0, {}
            key = digest('route-quota-v1', email_identity(email.lower()))
            used = row.clients.get(key, 0)
            day_limit, month_limit = limits()
            if (row.month_used >= month_limit
                    or row.day_used >= day_limit or used >= MAX_CLIENT_DAY):
                return False
            row.month_used += 1
            row.day_used += 1
            row.clients[key] = used + 1
            row.save(update_fields=['month','month_used','day','day_used','clients'])
            return True
    except DatabaseError:
        return False


def exact(waypoint):
    return (isinstance(waypoint, dict) and isinstance(waypoint.get('geocoderStatus', {}), dict)
            and waypoint.get('geocoderStatus', {}).get('code', 0) == 0
            and not waypoint.get('partialMatch', False)
            and bool(waypoint.get('placeId'))
            and isinstance(waypoint.get('type'), list)
            and any(t in EXACT_TYPES for t in waypoint['type'] if isinstance(t, str)))


def request_seconds(origin, destination, instant, *, arrival, email):
    if not origin or not destination or not settings.GOOGLE_ROUTES_API_KEY:
        raise UnknownRoute
    if instant > timezone.now() + timedelta(days=99) or instant <= timezone.now():
        raise UnknownRoute
    if not take_credit(email):
        raise UnknownRoute
    timestamp = instant.astimezone(UTC).isoformat().replace('+00:00','Z')
    body = {'origin':{'address':origin}, 'destination':{'address':destination},
            'travelMode':'TRANSIT', 'regionCode':'es', 'languageCode':'es',
            ('arrivalTime' if arrival else 'departureTime'):timestamp}
    try:
        started = time.monotonic()
        with requests.post(URL, json=body, headers={'X-Goog-Api-Key':settings.GOOGLE_ROUTES_API_KEY,
            'X-Goog-FieldMask':MASK}, timeout=(1.5, 3), allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise UnknownRoute
            raw=bytearray()
            for chunk in response.iter_content(chunk_size=4096):
                raw.extend(chunk)
                if len(raw)>32768 or time.monotonic()-started>6:
                    raise UnknownRoute
        payload=json.loads(raw)
        geo=payload['geocodingResults']
        if not exact(geo['origin']) or not exact(geo['destination']):
            raise UnknownRoute
        value=payload['routes'][0]['duration']
        if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,8}(?:\.[0-9]{1,9})?s',value):
            raise UnknownRoute
        return Decimal(value[:-1])
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise UnknownRoute from None


def calculate(ctx, email, fallback=(FALLBACK,FALLBACK)):
    """At most two direct legs, using the planned neighboring locations."""
    if not ctx:
        return None
    end=end_of(ctx.start,ctx.duration)
    uncertain=False
    selected = provider()
    if selected == 'tmb':
        from .tmb_routing import TMBPlanner
        planner = TMBPlanner(email)
    else:
        planner = None
    def leg(origin,destination,instant,arrival,old):
        nonlocal uncertain
        try:
            if planner is not None:
                seconds = planner.seconds(origin, destination, instant, arrival=arrival)
            elif selected == 'google':
                seconds = request_seconds(origin,destination,instant,arrival=arrival,email=email)
            else:
                raise UnknownRoute
        except UnknownRoute:
            uncertain=True
            return old
        if seconds > MAX_SECONDS:
            raise TooFar
        # Round *up* after adding 15 minutes. Keep exact 165 minutes eligible (180 with margin).
        return int(((Decimal(seconds)+MARGIN)/900).to_integral_value(rounding=ROUND_CEILING))*15
    # A previous appointment determines the starting place; do not make a
    # fictitious trip home first. Plan arrival at the chosen appointment,
    # leaving a 15-minute margin; the calendar enforces the prior end time.
    origin = ctx.previous.address if ctx.previous else ctx.home
    destination = ctx.following.address if ctx.following else ctx.home
    before=leg(origin,ctx.target,ctx.start-timedelta(minutes=15),True,fallback[0])
    after=leg(ctx.target,destination,end,False,fallback[1])
    return (before,after,'fallback' if uncertain else 'computed')
