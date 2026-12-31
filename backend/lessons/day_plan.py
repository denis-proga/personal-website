"""Whole-day travel rules, independent of Django models and route providers.

A day is a chain of real places. Visits (IT and lessons at home) and personal
blocks have a place; online appointments and lessons do not, so they may be held at home, near the
next client or in a workspace. Rules:

* the trip between two consecutive places, buffer included, must fit into ONE
  uninterrupted gap;
* between two places the trip comes first and online work follows on the spot;
* online work before the first visit is held at home, the trip comes after it;
* every client appointment keeps 15 free minutes on both sides;
* the owner's own reserves around personal blocks are always respected.

`strict` applies the order above to new bookings. The lenient form only asks
whether the day is physically possible, for example after a cancellation.
"""
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

MADRID = ZoneInfo('Europe/Madrid')
BUFFER = 15
ONLINE, VISIT, BLOCK, UNKNOWN = 'online', 'visit', 'block', 'unknown'


@dataclass(frozen=True)
class Event:
    key: object
    start: datetime
    end: datetime
    kind: str
    before: int = 0
    after: int = 0
    client: bool = False   # automatically reserved by a client
    fixed: bool = False    # reserve chosen by the owner; never reduced

    @property
    def placed(self):
        return self.kind != ONLINE


@dataclass(frozen=True)
class Shortage:
    key: tuple
    need: int
    have: int
    first: object   # Event or None (home)
    second: object  # Event or None (home)

    @property
    def missing(self):
        return self.need - self.have


def event(slot):
    """Read only the slot itself: safe for long lists, no extra queries."""
    before, after = slot.travel_pair
    client = slot.auto_reserved and slot.service in ('it', 'lesson')
    visit = client and bool(slot.travel_minutes)
    if visit:
        kind = VISIT
    elif slot.service != 'blocked' and not (slot.travel_minutes or before or after):
        kind = ONLINE
    elif slot.service == 'blocked' and (slot.route_address.strip() or slot.category in ('work', 'college')):
        kind = BLOCK
    else:
        kind = UNKNOWN
    return Event(slot.pk, slot.start, slot.start + timedelta(minutes=slot.duration), kind, before, after,
                 client=client,
                 # Visits saved while routing was off keep their original reserve.
                 fixed=not visit or slot.routing_state not in ('computed', 'fallback'))


def day_of(instant):
    return instant.astimezone(MADRID).date()


def last_day(item):
    # An event ending exactly at midnight still belongs to the previous day.
    return day_of(item.end - timedelta(microseconds=1))


def edge(day, minutes):
    return datetime.combine(day, time(), tzinfo=MADRID) + timedelta(minutes=minutes)


def minutes(first, second):
    zone = ZoneInfo('UTC')
    return int((second.astimezone(zone) - first.astimezone(zone)).total_seconds() // 60)


def neighbors(events, start, end):
    """Nearest places on the same Madrid day; online work is transparent."""
    prior = [e for e in events if e.placed and e.end <= start and last_day(e) == day_of(start)]
    later = [e for e in events if e.placed and e.start >= end and day_of(e.start) == day_of(end - timedelta(microseconds=1))]
    return (max(prior, key=lambda e: e.end) if prior else None,
            min(later, key=lambda e: e.start) if later else None)


def leg(first, second):
    return max(first.after, second.before)


def shortages(events, settings, *, strict=True):
    """Every place where the day does not work, keyed for comparison."""
    line = sorted(events, key=lambda e: (e.start, e.end))
    found = {}

    def need(key, required, have, first, second):
        if have < required:
            found[key] = Shortage(key, required, have, first, second)

    for a, b in zip(line, line[1:]):
        required = BUFFER if a.client or b.client else 0
        # Owner-defined reserves protect every neighbor, online included.
        if a.placed and a.kind != VISIT:
            required = max(required, a.after)
        if b.placed and b.kind != VISIT:
            required = max(required, b.before)
        need(('gap', a.key, b.key), required, minutes(a.end, b.start), a, b)

    def gaps(points):
        return [minutes(a, b) for a, b in zip(points[::2], points[1::2])]

    def between(items, left, right):
        points = [left]
        for item in items:
            points += [item.start, item.end]
        return gaps(points + [right])

    places = [i for i, e in enumerate(line) if e.placed]
    for position, index in enumerate(places):
        place = line[index]
        following = places[position + 1] if position + 1 < len(places) else None
        previous = places[position - 1] if position else None
        # Incoming trip from home: nothing earlier with a place on this day.
        if place.kind == VISIT and (previous is None or last_day(line[previous]) != day_of(place.start)):
            start = edge(day_of(place.start), settings.opens)
            items = [e for e in line[(previous + 1 if previous is not None else 0):index] if e.end > start]
            spaces = between(items, start, place.start)
            need(('from-home', place.key), place.before, spaces[-1] if strict else max(spaces), None, place)
        if following is not None and day_of(line[following].start) == last_day(place):
            second = line[following]
            if VISIT not in (place.kind, second.kind):
                continue
            spaces = between(line[index + 1:following], place.end, second.start)
            # Without a known place the owner may already be anywhere.
            have = spaces[0] if strict and place.kind != UNKNOWN else max(spaces)
            need(('trip', place.key, second.key), leg(place, second), have, place, second)
        elif place.kind == VISIT:
            finish = edge(day_of(place.start), settings.closes)
            items = [e for e in line[index + 1:following] if e.start < finish]
            need(('to-home', place.key), place.after, max(between(items, place.end, finish)), place, None)
    return found


def worse(before, after):
    """New or enlarged problems only: an old one never blocks other changes."""
    return [item for key, item in after.items()
            if key not in before or item.missing > before[key].missing]


def nearby(events, start, end):
    """Two neighboring days are enough: a reservation is at most 24 hours."""
    low, high = start - timedelta(days=2), end + timedelta(days=2)
    return [e for e in events if e.start < high and e.end > low]


def provisional(events, start, end, *, before=BUFFER, after=BUFFER):
    """Events around a visit whose real trips are not calculated yet.

    Client reserves that would be replaced are reduced to the smallest legal
    value; everything selected by the owner stays exactly as it is.
    """
    first, second = neighbors(events, start, end)
    changed = {}
    if first and not first.fixed:
        changed[first.key] = replace(first, after=before)
    if second and not second.fixed:
        changed[second.key] = replace(second, before=after)
    return [changed.get(e.key, e) for e in events]


def accepts(events, candidate, settings, *, adjusted=None, base=None):
    """May this candidate be added without creating or worsening a problem?"""
    if base is None:
        base = shortages(events, settings)
    return not worse(base, shortages([*(events if adjusted is None else adjusted), candidate], settings))
