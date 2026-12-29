"""TMB Planner v1, with exact Geoapify geocoding and bounded external work.

Only building addresses are sent to Geoapify; TMB receives coordinates and
local timetable time. No provider URLs, credentials, or payloads are stored.
The planner is request-local: at most three unique geocodes and two routes.
"""
from datetime import timedelta
from decimal import Decimal
import json
import math
import re
import time

import requests
from django.conf import settings
from django.utils import timezone
from lessons.schedule import MADRID
from .location_search import canonical_province, province_name
from .routing import UnknownRoute, take_credit

GEOCODE_URL = 'https://api.geoapify.com/v1/geocode/search'
PLAN_URL = 'https://api.tmb.cat/v1/planner/plan'
MAX_RESPONSE = 512 * 1024
MAX_GEOCODE_RESPONSE = 32 * 1024
MAX_BUDGET_SECONDS = 10
TRANSIT_MODES = frozenset(('WALK', 'TRANSIT', 'BUS', 'RAIL', 'SUBWAY', 'TRAM',
                           'FERRY', 'FUNICULAR', 'GONDOLA', 'CABLE_CAR', 'COACH'))


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Invalid number')
    return value


def coordinates(lat, lon):
    lat, lon = number(lat), number(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Invalid coordinates')
    return lat, lon


def geocoded(payload, province=''):
    """Accept only unambiguous building-level matches in Spain.

    A search by fields does not send the province, so a building found in a
    different one (a town with the same name) is rejected here.
    """
    results = payload['results']
    if not isinstance(results, list) or not results:
        raise UnknownRoute
    candidates = []
    for result in results[:3]:
        rank = result['rank']
        if (result.get('country_code') != 'es' or result.get('result_type') != 'building'
                or rank.get('match_type') != 'full_match' or not result.get('street')
                or not result.get('housenumber') or number(rank.get('confidence')) < .9
                or number(rank.get('confidence_building_level', rank.get('confidence'))) < .9):
            continue
        found = province_name(result) if province else ''
        if found and canonical_province(found) != canonical_province(province):
            continue
        candidates.append(coordinates(result['lat'], result['lon']))
    if not candidates:
        raise UnknownRoute
    # Duplicated data sources can describe one building. Do not select among
    # geographically distinct high-confidence matches arbitrarily.
    first = candidates[0]
    if any(abs(p[0]-first[0]) > .0005 or abs(p[1]-first[1]) > .0005 for p in candidates[1:]):
        raise UnknownRoute
    return first


def matching_endpoint(value, expected):
    actual = coordinates(value['lat'], value['lon'])
    # Planner may snap to a nearby pedestrian edge, not to another town.
    return abs(actual[0]-expected[0]) <= .003 and abs(actual[1]-expected[1]) <= .004


def elapsed(payload, origin, destination, instant, arrival):
    if (payload.get('debugOutput') or {}).get('timedOut') or (payload.get('error') or {}).get('noPath'):
        raise UnknownRoute
    plan = payload['plan']
    if not matching_endpoint(plan['from'], origin) or not matching_endpoint(plan['to'], destination):
        raise UnknownRoute
    target = round(instant.timestamp()*1000)
    results = []
    for item in plan['itineraries'][:16]:
        try:
            if item.get('walkLimitExceeded'):
                continue
            modes = [leg['mode'] for leg in item['legs']]
            if not modes or any(mode not in TRANSIT_MODES for mode in modes):
                continue
            start, end = number(item['startTime']), number(item['endTime'])
            duration = number(item['duration'])
            if duration < 0 or start > end or start <= 0 or end <= 0:
                continue
            # Arrival: include any time between actual arrival and requested
            # arrival. Departure: include waiting until the first departure.
            if arrival and end <= target:
                ms = target-start
            elif not arrival and start >= target:
                ms = end-target
            else:
                continue
            seconds = max(Decimal(str(duration)), Decimal(str(ms))/1000)
            if seconds <= 86400:
                results.append(seconds)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            continue
    if not results:
        raise UnknownRoute
    return min(results)


class TMBPlanner:
    def __init__(self, email):
        self.email = email
        self.deadline = time.monotonic() + MAX_BUDGET_SECONDS
        self.points = {}
        self.places = {}

    def describe(self, *places):
        """Remember separate address fields of client buildings."""
        self.places.update({p.address: p for p in places if p.address and p.street and p.number and p.city})

    def get(self, url, params, limit):
        remaining = self.deadline-time.monotonic()
        if remaining <= .25 or not take_credit(self.email):
            raise UnknownRoute
        try:
            with requests.get(url, params=params, timeout=(min(1.5, remaining), min(3, remaining)),
                              allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    raise UnknownRoute
                raw = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    raw.extend(chunk)
                    if len(raw) > limit or time.monotonic() > self.deadline:
                        raise UnknownRoute
                return json.loads(raw)
        except (requests.RequestException, ValueError, TypeError, OverflowError):
            raise UnknownRoute from None

    def point(self, address):
        if not address:
            raise UnknownRoute
        if address not in self.points:
            # Record failed attempts too: never retry a failed lookup for the
            # same building on the second leg of this booking.
            self.points[address] = None
            try:
                # Explicit coordinates are allowed only for owner-entered
                # addresses. The client's composed building format cannot
                # match this syntax. Used when a verified entrance is absent
                # from Geoapify; never infer coordinates from approximate data.
                match = re.fullmatch(r'geo:(-?\d{1,2}\.\d{1,8}),\s*(-?\d{1,3}\.\d{1,8})', address)
                if match:
                    self.points[address] = coordinates(*map(float, match.groups()))
                else:
                    # One free-text line lowers the overall confidence of a
                    # correctly found building; separate fields do not.
                    place = self.places.get(address)
                    query = {'text':address} if place is None else {
                        'housenumber':place.number, 'street':place.street, 'city':place.city, 'country':'Spain',
                        **({'postcode':place.postcode} if place.postcode else {})}
                    data = self.get(GEOCODE_URL, {**query, 'filter':'countrycode:es',
                        'format':'json', 'limit':3, 'lang':'es', 'apiKey':settings.GEOAPIFY_API_KEY}, MAX_GEOCODE_RESPONSE)
                    self.points[address] = geocoded(data, place.province if place else '')
            except (UnknownRoute, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                raise UnknownRoute from None
        point = self.points[address]
        if point is None:
            raise UnknownRoute
        return point

    def seconds(self, origin, destination, instant, *, arrival):
        now = timezone.now()
        if (not settings.TMB_APP_ID or not settings.TMB_APP_KEY or not settings.GEOAPIFY_API_KEY
                or instant <= now or instant > now + timedelta(days=99)
                or not origin or not destination):
            raise UnknownRoute
        try:
            first, last = self.point(origin), self.point(destination)
            local = instant.astimezone(MADRID)
            data = self.get(PLAN_URL, {
                'app_id':settings.TMB_APP_ID, 'app_key':settings.TMB_APP_KEY,
                'fromPlace':f'{first[0]:.7f},{first[1]:.7f}', 'toPlace':f'{last[0]:.7f},{last[1]:.7f}',
                'date':local.strftime('%m-%d-%Y'), 'time':local.strftime('%I:%M%p').lower(),
                'arriveBy':'true' if arrival else 'false', 'mode':'TRANSIT,WALK',
                'maxWalkDistance':2000, 'showIntermediateStops':'false'}, MAX_RESPONSE)
            return elapsed(data, first, last, instant, arrival)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
            raise UnknownRoute from None
