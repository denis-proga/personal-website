"""Whole-day rules on synthetic days, including every short combination."""
from datetime import timedelta
from itertools import product
from types import SimpleNamespace

from django.test import SimpleTestCase

from . import day_plan
from .day_plan import BLOCK, ONLINE, UNKNOWN, VISIT, Event, accepts, provisional, shortages
from .schedule import parse_start, shown_reserves

HOURS = SimpleNamespace(opens=360, closes=1440)
# Minutes between synthetic places, 15-minute buffer included.
TRIPS = {frozenset(('home','near')): 45, frozenset(('home','city')): 105, frozenset(('home','far')): 180,
         frozenset(('near','city')): 105, frozenset(('near','far')): 180, frozenset(('city','far')): 120}


def at(clock, day='2030-01-09'):
    return parse_start(f'{day} {clock}')


def trip(a, b):
    return 15 if a == b else TRIPS[frozenset((a, b))]


def item(key, clock, length, kind, before=0, after=0, client=True, fixed=False, day='2030-01-09'):
    start = at(clock, day)
    return Event(key, start, start + timedelta(minutes=length), kind, before, after, client, fixed)


class DayPlanTests(SimpleTestCase):
    def day(self, *events, strict=True):
        return set(shortages(events, HOURS, strict=strict))

    def test_online_while_waiting_near_the_next_client(self):
        # The owner's own example: 45 + 15 minutes of travel, then waiting.
        day = [item('a','10:00',120,VISIT,105,60), item('b','15:00',120,VISIT,60,105)]
        for clock, allowed in (('12:15',False),('12:45',False),('13:00',True),('13:45',True),('14:00',False)):
            with self.subTest(clock=clock):
                self.assertIs(accepts(day, item('c',clock,60,ONLINE), HOURS), allowed)
        for clock in ('12:15','13:00','13:15'):
            self.assertFalse(accepts(day, item('c',clock,120,ONLINE), HOURS))

    def test_online_before_first_and_after_last_visit(self):
        day = [item('a','12:00',120,VISIT,105,105)]
        for clock, allowed in (('09:00',True),('09:15',True),('09:30',False),('10:45',False),
                               ('14:00',False),('14:15',True),('15:45',True)):
            with self.subTest(clock=clock):
                self.assertIs(accepts(day, item('c',clock,60,ONLINE), HOURS), allowed)
        # The way home must still fit before midnight.
        late = [item('a','19:30',120,VISIT,105,105)]
        self.assertTrue(accepts(late, item('c','21:45',30,ONLINE), HOURS))
        self.assertFalse(accepts(late, item('c','21:45',60,ONLINE), HOURS))

    def test_client_buffer_and_owner_blocks(self):
        online = [item('a','10:00',60,ONLINE)]
        self.assertFalse(accepts(online, item('b','11:00',60,ONLINE), HOURS))
        self.assertTrue(accepts(online, item('b','11:15',60,ONLINE), HOURS))
        work = [item('w','08:00',240,BLOCK,30,30,client=False,fixed=True)]
        self.assertFalse(accepts(work, item('b','12:15',60,ONLINE), HOURS))
        self.assertTrue(accepts(work, item('b','12:30',60,ONLINE), HOURS))
        # Consecutive personal events remain the owner's own decision.
        self.assertFalse(self.day(*work, item('p','12:30',60,UNKNOWN,client=False,fixed=True),
                                  item('q','13:30',60,UNKNOWN,client=False,fixed=True)))

    def test_midnight_belongs_to_previous_day(self):
        night = item('n','22:00',480,BLOCK,0,30,client=False,fixed=True,day='2030-01-08')
        self.assertEqual(self.day(night, item('a','06:30',120,VISIT,30,60)), set())
        self.assertEqual(self.day(night, item('a','06:30',120,VISIT,45,60)), {('trip','n','a')})
        evening = item('n','22:00',120,BLOCK,0,0,client=False,fixed=True,day='2030-01-08')
        self.assertEqual(self.day(evening, item('a','06:30',120,VISIT,45,60)), {('from-home','a')})

    def test_daylight_saving_day_uses_real_minutes(self):
        # 31 March 2030: 02:00 becomes 03:00, the working day is unchanged.
        self.assertEqual(self.day(item('a','07:45',120,VISIT,105,105,day='2030-03-31')), set())
        self.assertEqual(self.day(item('a','07:30',120,VISIT,105,105,day='2030-03-31')), {('from-home','a')})

    def test_old_problem_does_not_block_unrelated_changes(self):
        old = [item('a','10:00',60,ONLINE), item('b','11:00',60,ONLINE)]
        self.assertTrue(self.day(*old))
        self.assertTrue(accepts(old, item('c','18:00',60,ONLINE), HOURS))
        self.assertFalse(accepts(old, item('c','12:00',60,ONLINE), HOURS))

    def test_provisional_time_ignores_only_replaceable_reserves(self):
        def allowed(fixed, clock='12:15'):
            day = [item('a','10:00',120,VISIT,105,105,fixed=fixed)]
            candidate = item('c',clock,120,VISIT,15,15)
            return accepts(day, candidate, HOURS, adjusted=provisional(day, candidate.start, candidate.end))
        self.assertTrue(allowed(False))
        self.assertFalse(allowed(True))
        self.assertTrue(allowed(True, '13:45'))

    def test_shown_travel_leaves_waiting_time_open(self):
        day = [item('a','10:00',120,VISIT,105,60), item('c','13:00',60,ONLINE), item('b','15:00',120,VISIT,60,105)]
        self.assertEqual(shown_reserves(day), [(105,60),(0,0),(15,105)])

    def test_every_day_of_three_bookings_and_any_cancellation(self):
        """Independent check: walk through the day and look for a late arrival."""
        kinds = ('home','near','city','far')

        def build(plan):
            chain = sorted(plan, key=lambda p: p[1])
            places = [p for p in chain if p[0] != 'home']
            events = []
            for place, minute in chain:
                before = after = 0
                if place != 'home':
                    n = places.index((place, minute))
                    before = trip(places[n-1][0] if n else 'home', place)
                    after = trip(place, places[n+1][0] if n+1 < len(places) else 'home')
                start = at('00:00') + timedelta(minutes=minute)
                events.append(Event((place, minute), start, start + timedelta(minutes=60 if place == 'home' else 120),
                                    ONLINE if place == 'home' else VISIT, before, after, True))
            return events

        def late(plan):
            here, free, spent = 'home', 360, 0
            chain = sorted(plan, key=lambda p: p[1])
            longest = 0
            for place, minute in [*chain, ('end', 1440)]:
                gap = minute - free
                if gap < (0 if free == 360 or place == 'end' else 15):
                    return True
                longest = max(longest, gap)
                if place == 'home':
                    free = minute + 60
                    continue
                target = 'home' if place == 'end' else place
                if target != here or place != 'end':
                    if here != 'home' or place != 'end':
                        if longest < trip(here, target):
                            return True
                here, free, longest = target, minute + 120, 0
            return False

        checked = 0
        grid = range(360, 1381, 60)
        singles = [((k, m),) for k in kinds for m in grid if not self.day(*build(((k, m),)))]
        options = [s[0] for s in singles]
        pairs = [p for p in product(options, repeat=2) if p[0] < p[1] and not self.day(*build(p))]
        for pair in pairs:
            self.assertFalse(late(pair), pair)
            for extra in options:
                plan = (*pair, extra)
                if extra in pair or self.day(*build(plan)):
                    continue
                checked += 1
                self.assertFalse(late(plan), plan)
                for gone in plan:
                    rest = tuple(p for p in plan if p != gone)
                    self.assertEqual(self.day(*build(rest), strict=False), set(), (plan, gone))
        self.assertGreater(checked, 5000)
