"""Keep trips between neighbors correct when the calendar changes.

A change is handled in two steps. Inside its own transaction the affected
trip immediately receives a known value or a conservative one, so nobody can
book time that may be needed for travel. The real route is requested only
after the commit, outside database locks, and is saved if the same two events
are still neighbors. Clients are never moved or cancelled automatically: the
owner receives an email when a day is no longer possible.
"""
from datetime import timedelta
import logging
import threading
import time

from django.db import transaction
from django.utils import timezone

from lessons import day_plan
from lessons.models import Booking, CalendarSlot
from lessons.schedule import MADRID, MAX_TRAVEL, end_of, intervals, policy

from . import routing
from .models import Inquiry
from .service_area import default_reserve

logger = logging.getLogger(__name__)
ROUTED = ('computed', 'fallback', 'manual')
# One web request may trigger several trips; the rest stay marked for review.
MAX_REQUEST_SECONDS = 15
MAX_ADDRESS_TRIPS = 12
_session = threading.local()


def visit(slot):
    return bool(slot and slot.routing_state in ROUTED and day_plan.event(slot).kind == day_plan.VISIT)


def current_trip(first, second):
    return max(first.travel_pair[1] if first else 0, second.travel_pair[0] if second else 0)


def change(slot, **values):
    # Neighbor reserves are not a new appointment: bypass save() on purpose.
    CalendarSlot.objects.filter(pk=slot.pk).update(**values)
    for name, value in values.items():
        setattr(slot, name, value)


def set_side(slot, side, minutes, known, *, home=False):
    """Store one trip on a client visit. Owner values are never reduced."""
    if not visit(slot):
        return
    values = {f'travel_{side}_minutes': minutes}
    if slot.routing_state == 'manual':
        values = {f'travel_{side}_minutes': max(minutes, slot.travel_pair[side == 'after'])}
    elif not known and slot.routing_state == 'computed':
        values['routing_state'] = 'fallback'
    if home and known:
        values[f'home_{side}_minutes'] = minutes
    change(slot, **values)


def set_trip(first, second, minutes, known):
    set_side(first, 'after', minutes, known, home=second is None)
    set_side(second, 'before', minutes, known, home=first is None)


def book_neighbors(context, plan, *, moved=False):
    """The two trips of a new or moved visit also belong to its neighbors.

    For a moved visit the neighbor may still store the trip to its old place,
    which must not be remembered as a trip home.
    """
    for neighbor, side, minutes, known, was_home in (
            (context.previous, 'after', plan.before, plan.before_known, context.following is None),
            (context.following, 'before', plan.after, plan.after_known, context.previous is None)):
        slot = CalendarSlot.objects.filter(pk=neighbor.pk).first() if neighbor else None
        if not visit(slot):
            continue
        # Until now this was the first or last place of the day.
        if was_home and not moved and slot.routing_state == 'computed' and getattr(slot, f'home_{side}_minutes') is None:
            change(slot, **{f'home_{side}_minutes': slot.travel_pair[side == 'after']})
        set_side(slot, side, minutes, known)


def planned(slots, context, plan):
    """Calendar rows as they will be after book_neighbors(), not saved."""
    for slot in slots:
        for neighbor, side, minutes in ((context.previous, 'after', plan.before), (context.following, 'before', plan.after)):
            if neighbor and neighbor.pk == slot.pk and visit(slot):
                if slot.routing_state == 'manual':
                    minutes = max(minutes, slot.travel_pair[side == 'after'])
                setattr(slot, f'travel_{side}_minutes', minutes)
    return slots


def home_reserves(context, plan):
    """Values to remember on the booked slot itself."""
    return {'home_before_minutes': plan.before if plan.before_known and context.previous is None else None,
            'home_after_minutes': plan.after if plan.after_known and context.following is None else None}


def slot_changed(old, new):
    """Called for every created, edited or deleted slot under the lock."""
    cfg = routing.policy_snapshot()
    if not cfg:
        if old and new and new.routing_state == 'computed' and (old.start, old.duration) != (new.start, new.duration):
            change(new, routing_state='fallback')
        return
    was = old if old and day_plan.event(old).placed else None
    now = new if new and day_plan.event(new).placed else None
    if old and new:
        def position(slot):
            return slot.start, slot.duration, slot.service, slot.category, slot.route_address
        if position(old) == position(new):
            return  # Only reserves were edited; both sides are compared anyway.
        if visit(now):
            # A trip is timetabled: another start or end needs a new one.
            stale = {}
            if old.start != new.start:
                stale['home_before_minutes'] = None
            if end_of(old.start, old.duration) != end_of(new.start, new.duration):
                stale['home_after_minutes'] = None
            change(now, **stale)
    around_old = routing.neighbor_slots(was.start, end_of(was.start, was.duration), exclude=was.pk) if was else None
    around_new = routing.neighbor_slots(now.start, end_of(now.start, now.duration), now.pk) if now else None
    same = bool(was and now and [getattr(s, 'pk', None) for s in around_old] == [getattr(s, 'pk', None) for s in around_new]
                and (was.service, was.category, was.route_address) == (now.service, now.category, now.route_address))
    if now:
        previous, following = around_new
        if not (same and was.start == now.start):
            prepare(previous, now, cfg, keep=same)
        # Reload: the first trip may have changed this very slot.
        prepare(now, following, cfg, keep=same)
    if was and not same:
        join(*around_old, cfg)


def join(first, second, cfg=None):
    """Connect the neighbors of a removed or moved event with each other."""
    cfg = cfg or routing.policy_snapshot()
    if not cfg or not adjacent(first, second):
        return
    # The caller may hold rows read before other updates in this transaction.
    prepare(*(CalendarSlot.objects.get(pk=s.pk) if s else None for s in (first, second)), cfg)


def adjacent(first, second):
    """Are these two events (None means home) still direct neighbors?"""
    if not first and not second:
        return False
    if first:
        _, following = routing.neighbor_slots(first.start, end_of(first.start, first.duration), first.pk)
        return getattr(following, 'pk', None) == getattr(second, 'pk', None)
    previous, _ = routing.neighbor_slots(second.start, end_of(second.start, second.duration), second.pk)
    return previous is None


def prepare(first, second, cfg, *, keep=False):
    """Safe value now, real route after the commit."""
    moment = second.start if second else end_of(first.start, first.duration) if first else None
    if moment is None or moment <= timezone.now() or not (visit(first) or visit(second)):
        return
    # Trips still to verify before a visit may be called calculated again.
    restore = {slot.pk: 1 for slot in (first, second) if visit(slot) and slot.routing_state == 'computed'}
    known = None
    if first is None:
        known = second.home_before_minutes
    elif second is None:
        known = first.home_after_minutes
    if known is not None:
        set_trip(first, second, known, True)
        review_day(first, second)
        return
    minutes = current_trip(first, second)
    if not keep:
        places = [routing.location_for(s, cfg) if s else routing.home_place(cfg) for s in (first, second)]
        minutes = max(minutes, default_reserve(*places))
    set_trip(first, second, min(minutes, MAX_TRAVEL), False)
    keys = [slot.pk if slot else None for slot in (first, second)]
    transaction.on_commit(lambda: recalculate(*keys, restore))


def load(keys):
    slots = [CalendarSlot.objects.filter(pk=key).first() if key else None for key in keys]
    if any(key and not slot for key, slot in zip(keys, slots)) or not adjacent(*slots):
        return None
    return slots


def recalculate(first_key, second_key, restore):
    """After the commit; a failure keeps the safe value and tells the owner."""
    try:
        _recalculate([first_key, second_key], restore)
    except Exception:
        # The original change is already saved. Never expose addresses in logs.
        logger.warning('Trip recalculation deferred; the reserve is marked for review.')


def snapshot(slots, cfg):
    return [(s.pk, s.start, s.duration, routing.location_for(s, cfg)) if s else routing.home_place(cfg) for s in slots]


def _recalculate(keys, restore):
    with transaction.atomic():
        policy(lock=True)
        cfg, slots = routing.policy_snapshot(), load(keys)
        if not cfg or not slots:
            return
        before = snapshot(slots, cfg)
    first, second = slots
    places = [item if slot is None else item[3] for item, slot in zip(before, slots)]
    minutes, known = None, False
    try:
        minutes = within_budget(lambda: routing.TripPlanner().reserve(*places,
            end_of(first.start, first.duration) if first else second.start - timedelta(minutes=day_plan.BUFFER),
            arrival=first is None))
        known = True
    except routing.TooFar:
        minutes = MAX_TRAVEL
    except routing.UnknownRoute:
        pass
    with transaction.atomic():
        policy(lock=True)
        cfg, slots = routing.policy_snapshot(), load(keys)
        if not cfg or not slots or snapshot(slots, cfg) != before:
            return
        if minutes is not None:
            set_trip(*slots, minutes, known)
        for slot in slots:
            if not visit(slot) or slot.routing_state == 'manual':
                continue
            if known and restore.get(slot.pk):
                restore[slot.pk] -= 1
                if not restore[slot.pk]:
                    change(slot, routing_state='computed')
            elif not known:
                restore.pop(slot.pk, None)
                change(slot, routing_state='fallback')
        if known:
            review_day(*slots)
        else:
            notify(*slots)


def within_budget(work):
    """Several trips of one request share a single time limit."""
    now = time.monotonic()
    if now - getattr(_session, 'started', -3600) > 60:
        _session.started, _session.spent = now, 0
    if _session.spent > MAX_REQUEST_SECONDS:
        raise routing.UnknownRoute
    try:
        return work()
    finally:
        _session.spent += time.monotonic() - now


def problems(slot):
    """Physically impossible trips of this appointment, if any."""
    events = [day_plan.event(s) for s in intervals(slot.start, end_of(slot.start, slot.duration))]
    found = day_plan.shortages(events, policy(), strict=False)
    return [item for item in found.values() if slot.pk in item.key and item.key[0] != 'gap']


def review_day(first, second):
    for slot in (second, first):
        if visit(slot) and problems(slot):
            return notify(first, second)


def notify(first, second):
    """One private email per trip, to the later visit where possible."""
    slot = second if visit(second) else first
    if not slot:
        return
    if slot.service == 'lesson':
        scope, item = 'lessons', Booking.objects.select_related('slot', 'direction').filter(slot_id=slot.pk, cancelled=False).first()
    else:
        scope, item = 'it', Inquiry.objects.select_related('slot').filter(slot_id=slot.pk, status='confirmed').first()
    if item:
        from lessons.notifications import queue_event
        queue_event(scope, item, 'route', staff=True, client=False)


def route_message(inquiry):
    """Current text for the owner, without names and addresses."""
    slot = inquiry.slot
    if not slot:
        return ''

    def label(item, moment):
        return 'дом' if item is None else f'{getattr(item, moment).astimezone(MADRID):%H:%M}'
    late = [f'{label(p.first, "end")} → {label(p.second, "start")}: нужно {p.need} мин, есть {max(0, p.have)} мин.'
            for p in problems(slot)]
    if late:
        return '\n'.join(['После изменения в расписании ты можешь не успеть. Дорога вместе с запасом:', *late,
                          'Запись не изменена: договорись с клиентом или поправь расписание.'])
    if slot.routing_state != 'fallback':
        return ''
    before, after = slot.travel_pair
    return (f'Дорогу не удалось рассчитать автоматически. Поставлен запас: {before} мин туда, {after} мин обратно. '
            'Проверь маршрут и при необходимости поправь время в админке.')


def addresses_changed(old, new):
    """Owner's home, work or college changed: review all future visits."""
    future = CalendarSlot.objects.filter(start__gt=timezone.now(), auto_reserved=True, service__in=('it', 'lesson'))
    computed = set(future.filter(routing_state='computed').values_list('pk', flat=True))
    future.filter(pk__in=computed).update(routing_state='fallback')
    if old['home_address'] != new['home_address']:
        future.filter(routing_state__in=ROUTED).update(home_before_minutes=None, home_after_minutes=None)
    if not routing.policy_snapshot():
        return
    seen = []
    for slot in future.filter(routing_state__in=ROUTED).order_by('start'):
        previous, following = routing.neighbor_slots(slot.start, end_of(slot.start, slot.duration), slot.pk)
        for pair in ((previous, slot), (slot, following)):
            keys = tuple(s.pk if s else None for s in pair)
            other = pair[0] if pair[1] is slot else pair[1]
            # Trips between two clients do not depend on the owner's places.
            if keys not in seen and not visit(other):
                seen.append(keys)
    # Visits beyond the limit keep a pending trip and so stay marked.
    restore = {key: sum(key in keys for keys in seen) for key in computed}
    for keys in seen[:MAX_ADDRESS_TRIPS]:
        transaction.on_commit(lambda keys=keys: recalculate(*keys, restore))
