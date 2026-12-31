"""Private transit planning; no provider calls during calendar reads or DB locks.

Only the application reservation (with safety margin, not raw ETA) is stored.
Home is the default when no neighboring location is scheduled. Direct legs
connect consecutive places; existing calendar buffers remain protected.
"""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from typing import NamedTuple
import json
import re
import time

import requests
from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from lessons.client_auth import digest, email_identity
from lessons.models import Booking, RouteQuota, TravelPolicy
from lessons import day_plan
from lessons.schedule import UTC, MAX_TRAVEL, end_of, intervals
from .models import Inquiry
from .service_area import default_reserve

URL = 'https://routes.googleapis.com/directions/v2:computeRoutes'
MASK = 'routes.duration,geocodingResults.origin,geocodingResults.destination'
MARGIN = 15 * 60
# The three-hour ceiling includes the safety margin.
MAX_SECONDS = MAX_TRAVEL * 60 - MARGIN
MAX_CLIENT_DAY = 12
EXACT_TYPES = {'street_address', 'premise', 'subpremise'}


class TooFar(Exception):
    pass


class UnknownRoute(Exception):
    pass


def policy_snapshot():
    cfg = TravelPolicy.objects.get(pk=1)
    return cfg if cfg.enabled else None


def home_visit(inquiry):
    return inquiry.mode == 'visit' or (inquiry.mode in ('advice', 'project', 'lesson') and inquiry.consultation_mode == 'home')


def address(inquiry):
    if not all((inquiry.street, inquiry.street_number, inquiry.city, inquiry.province)):
        return ''
    # Building only; no apartment/floor/door, client name, email or task data.
    return ', '.join(part for part in (
        f'{inquiry.street} {inquiry.street_number}', inquiry.postal_code,
        inquiry.city, inquiry.province, 'España') if part)


@dataclass(frozen=True)
class Place:
    """Building address plus the city used only for a conservative reserve."""
    address: str = ''
    city: str = ''
    province: str = ''
    # Client addresses only: exact form fields for the building search.
    street: str = ''
    number: str = ''
    postcode: str = ''


def home_place(cfg):
    return Place(cfg.home_address, cfg.home_city)


def client_place(inquiry):
    return Place(address(inquiry), inquiry.city, inquiry.province,
                 inquiry.street, inquiry.street_number, inquiry.postal_code)


def location_for(slot, cfg):
    if slot.service == 'it':
        inquiry = Inquiry.objects.filter(slot_id=slot.pk).first()
        if inquiry:
            return client_place(inquiry) if home_visit(inquiry) else home_place(cfg)
        return Place()
    if slot.service == 'lesson' and slot.auto_reserved:
        booking = Booking.objects.filter(slot_id=slot.pk, cancelled=False).first()
        if booking:
            return client_place(booking) if home_visit(booking) else home_place(cfg)
        return Place()
    if slot.service == 'blocked' and slot.route_address.strip():
        return Place(slot.route_address.strip())
    if slot.category == 'work':
        return Place(cfg.work_address)
    if slot.category == 'college':
        return Place(cfg.college_address)
    # Personal events and manually opened lessons have unknown locations.
    return Place()


@dataclass(frozen=True)
class Neighbor:
    pk: int
    start: object
    duration: int
    travel: tuple
    place: Place

    @property
    def end(self):
        return end_of(self.start, self.duration)


@dataclass(frozen=True)
class Context:
    home: Place
    target: Place
    start: object
    duration: int
    previous: Neighbor | None
    following: Neighbor | None


class Plan(NamedTuple):
    before: int
    after: int
    state: str
    before_known: bool = False
    after_known: bool = False


def neighbor_slots(start, end, exclude=None):
    """Nearest events with a place on that day. Online work has none."""
    slots = {slot.pk: slot for slot in intervals(start, end, exclude)}
    first, second = day_plan.neighbors([day_plan.event(s) for s in slots.values()], start, end)
    return (slots[first.key] if first else None, slots[second.key] if second else None)


def neighbor_of(slot, cfg):
    return Neighbor(slot.pk, slot.start, slot.duration, slot.travel_pair, location_for(slot, cfg)) if slot else None


def capture(inquiry, start, duration, *, exclude=None):
    """Call under the schedule lock, then compare again before writing."""
    cfg = policy_snapshot()
    if not cfg or not home_visit(inquiry):
        return None
    previous, following = neighbor_slots(start, end_of(start, duration), exclude)
    return Context(home_place(cfg), client_place(inquiry), start, duration,
                   neighbor_of(previous, cfg), neighbor_of(following, cfg))


def provider():
    value = settings.TRANSIT_ROUTE_PROVIDER
    return value if value in ('google', 'tmb') else ''


def limits():
    if provider() == 'tmb':
        return settings.TMB_ROUTE_DAY_LIMIT, settings.TMB_ROUTE_MONTH_LIMIT
    return settings.GOOGLE_ROUTES_DAY_LIMIT, settings.GOOGLE_ROUTES_MONTH_LIMIT


def take_credit(email):
    """Consume before every attempt (including faults); no HTTP while locked.

    An empty email is the calendar itself recalculating existing visits: only
    the shared daily and monthly limits apply.
    """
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
            key = digest('route-quota-v1', email_identity(email.lower())) if email else ''
            used = row.clients.get(key, 0)
            day_limit, month_limit = limits()
            if (row.month_used >= month_limit
                    or row.day_used >= day_limit or (email and used >= MAX_CLIENT_DAY)):
                return False
            row.month_used += 1
            row.day_used += 1
            if email:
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


class TripPlanner:
    """One bounded calculation session with the configured free provider."""
    def __init__(self, email=''):
        self.email, self.selected, self.tmb = email, provider(), None
        if self.selected == 'tmb':
            from .tmb_routing import TMBPlanner
            self.tmb = TMBPlanner(email)

    def reserve(self, origin, destination, instant, *, arrival):
        """Trip plus 15 minutes, rounded up; TooFar above three hours."""
        if self.tmb is not None:
            self.tmb.describe(origin, destination)
            seconds = self.tmb.seconds(origin.address, destination.address, instant, arrival=arrival)
        elif self.selected == 'google':
            seconds = request_seconds(origin.address, destination.address, instant, arrival=arrival, email=self.email)
        else:
            raise UnknownRoute
        if seconds > MAX_SECONDS:
            raise TooFar
        # Keep exactly 165 minutes eligible (180 with the buffer).
        return int(((Decimal(seconds)+MARGIN)/900).to_integral_value(rounding=ROUND_CEILING))*15


def calculate(ctx, email):
    """At most two direct trips, using the planned neighboring locations."""
    if not ctx:
        return None
    planner = TripPlanner(email)

    def trip(origin, destination, instant, arrival):
        try:
            return planner.reserve(origin, destination, instant, arrival=arrival), True
        except UnknownRoute:
            return default_reserve(origin, destination), False
    # A previous appointment determines the starting place; do not make a
    # fictitious trip home first. Plan arrival at the chosen appointment,
    # leaving a 15-minute margin; the calendar enforces the prior end time.
    origin = ctx.previous.place if ctx.previous else ctx.home
    destination = ctx.following.place if ctx.following else ctx.home
    before, before_known = trip(origin, ctx.target, ctx.start-timedelta(minutes=15), True)
    after, after_known = trip(ctx.target, destination, end_of(ctx.start, ctx.duration), False)
    return Plan(before, after, 'computed' if before_known and after_known else 'fallback', before_known, after_known)
