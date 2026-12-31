"""Lessons booked by clients share calendar, trips, limits and mail with IT."""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
import json
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from itdesk import rerouting, routing
from itdesk.models import Service
from itdesk.tmb_routing import TMBPlanner

from . import day_plan
from .models import (Booking, BookingRules, CalendarSlot, Direction, LessonClientProfile, Notification,
                     TransferEvent, TravelPolicy)
from .notifications import current_payload, mail_policy
from .schedule import MADRID, parse_start, policy
from .test_clients import TestCase

DAY = '2030-01-09'
HOME = 'Casa Test 1, Ciudad Uno, España'
ADDRESS = dict(province='Barcelona', city='Ciudad Tres', street='Calle A', street_number='1', address_kind='house')


def person(name='София', age=6, level='A1'):
    return dict(name=name, age=age, level=level)


class LessonCase(TestCase):
    def setUp(self):
        cache.clear()
        self.now = parse_start('2030-01-07 10:00')
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start(); self.addCleanup(clock.stop)
        self.user = get_user_model().objects.create_user('lesson:book', email='client@example.test')
        self.client.force_login(self.user)
        self.admin = get_user_model().objects.create_superuser('owner', 'owner@example.test', 'test')
        BookingRules.objects.filter(pk=1).update(new_daily=100, new_active=100, all_new_daily=100, all_new_active=100,
                                                 new_moves=100, trusted_moves=100)
        rerouting._session.__dict__.clear()

    @contextmanager
    def commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            yield

    def post(self, clock='17:00', day=DAY, people=None, **kw):
        fields = dict(source='ru', target='en', duration=90, preferred=f'{day} {clock}', who='child',
            participants=json.dumps([person()] if people is None else people), contact_name='Ольга', contact_relation='mother',
            guardian_confirmed='true', phone='+34 612 345 678', consultation_mode='online', language='ru',
            wishes='Любит динозавров', request_key=uuid4()) | kw
        with self.commit():
            return self.client.post('/api/lessons/reserve/', fields)

    def book(self, *args, **kw):
        result = self.post(*args, **kw)
        self.assertEqual(result.status_code, 201, result.content)
        return Booking.objects.select_related('slot').get(pk=result.json()['reference'])

    def errors(self, *args, status=400, **kw):
        count = Booking.objects.count(), CalendarSlot.objects.count()
        result = self.post(*args, **kw)
        self.assertEqual(result.status_code, status, result.content)
        self.assertEqual((Booking.objects.count(), CalendarSlot.objects.count()), count)
        return result.json().get('errors')


class LessonBookingTests(LessonCase):
    # Form -----------------------------------------------------------------

    def test_child_is_booked_at_once_by_a_parent(self):
        b = self.book()
        self.assertEqual((b.slot.service, b.slot.duration, b.slot.open, b.slot.auto_reserved), ('lesson', 90, False, True))
        self.assertEqual((b.learner, b.child, b.participants), ('София', True, [person()]))
        self.assertEqual((b.contact_name, b.contact_relation, b.guardian_confirmed), ('Ольга', 'mother', True))
        self.assertEqual((b.direction.source, b.direction.target), ('ru', 'en'))
        mails = Notification.objects.filter(scope='lessons', reference=str(b.pk), event='confirmed')
        self.assertEqual(sorted(mails.values_list('staff', flat=True)), [False, True])

    def test_every_pair_of_the_five_languages_is_open(self):
        self.assertEqual(self.client.get('/api/lessons/').json()['closedPairs'], [])
        self.assertEqual(self.book(source='es', target='en').direction.source, 'es')

    def test_adult_and_family(self):
        b = self.book(who='me', people=[person('Ivan', 34, 'unknown')], contact_name='Injected', contact_relation='father')
        self.assertEqual((b.contact_name, b.contact_relation, b.guardian_confirmed, b.child), ('Ivan', '', False, False))
        people = [person('Ольга', 38, 'A2'), person('София', 6, 'A0'), person('Марк', 11, 'A1'), person('Ева', 14, 'B1')]
        b = self.book('10:00', who='family', people=people)
        self.assertEqual((b.participants, b.learner, b.contact_relation), (people, 'Ольга, София, Марк, Ева', ''))
        adults = [person('A', 30), person('B', 31)]
        self.assertFalse(self.book('13:00', who='family', people=adults, guardian_confirmed='').guardian_confirmed)

    def test_every_missing_or_wrong_field_is_named(self):
        cases = (
            (dict(phone=''), {'phone': 'required'}), (dict(phone='612345678'), {'phone': 'phone'}),
            (dict(contact_name=''), {'contact_name': 'required'}), (dict(contact_relation=''), {'contact_relation': 'required'}),
            (dict(guardian_confirmed=''), {'guardian_confirmed': 'required'}),
            (dict(people=[person('', '', '')]), {'person-0-name': 'required', 'person-0-age': 'required', 'person-0-level': 'required'}),
            (dict(people=[person(age=2)]), {'person-0-age': 'age'}), (dict(people=[person(age=True)]), {'person-0-age': 'age'}),
            (dict(people=[person(age=30)]), {'person-0-age': 'childAge'}),
            (dict(who='me', people=[person(age=13)]), {'person-0-age': 'askParent'}),
            (dict(who='family'), {'participants': 'familySize'}),
            (dict(who='family', people=[person()] * 5), {'participants': 'invalid'}),
            (dict(people=[person()] * 2), {'participants': 'invalid'}),
            (dict(target='ru'), {'target': 'invalid'}), (dict(duration=30), {'duration': 'invalid'}),
            (dict(preferred=''), {'preferred': 'chooseTime'}), (dict(preferred='2029-01-01 10:00'), {'preferred': 'futureTime'}),
            (dict(consultation_mode='home'), {k: 'required' for k in ADDRESS}),
            (dict(ADDRESS, consultation_mode='home', province='Madrid'), {'province': 'provinceNotServed'}),
        )
        for fields, expected in cases:
            with self.subTest(fields=fields):
                self.assertEqual(self.errors(**fields), expected)
        for raw in ('', '{}', '[1]', 'null', '[]', '[[]]', 'x'):
            self.assertIn('participants', self.errors(participants=raw), raw)

    def test_online_lesson_never_keeps_an_address(self):
        b = self.book(**ADDRESS)
        self.assertEqual((b.city, b.street, b.province), ('', '', ''))

    def test_access_and_repeated_submission(self):
        key = uuid4()
        first = self.book(request_key=key)
        again = self.post(request_key=key)
        self.assertEqual((again.status_code, again.json()['reference']), (200, first.pk))
        self.assertEqual(Booking.objects.count(), 1)
        self.client.force_login(get_user_model().objects.create_user('lesson:other', email='other@example.test'))
        self.assertEqual(self.post(request_key=key).status_code, 409)
        self.assertEqual(self.client.get('/api/lessons/cabinet/').json()['items'], [])
        self.client.logout()
        self.assertEqual(self.post().status_code, 401)

    def test_language_pair_opens_on_first_use_unless_hidden(self):
        Direction.objects.all().delete()
        self.book()
        self.assertTrue(Direction.objects.get().visible)
        Direction.objects.update(visible=False)
        self.assertEqual(self.client.get('/api/lessons/').json()['closedPairs'], [['ru', 'en']])
        self.assertEqual(self.errors('10:00', status=409), {'target': 'unavailable'})

    def test_contact_is_remembered_only_when_asked(self):
        self.book()
        self.assertFalse(LessonClientProfile.objects.exists())
        self.book('10:00', rememberProfile='true')
        profile = LessonClientProfile.objects.get()
        self.assertEqual((profile.name, profile.phone, profile.language), ('Ольга', '+34 612 345 678', 'ru'))

    # Calendar -------------------------------------------------------------

    def month(self, place='online', duration=60, status=200):
        result = self.client.get('/api/lessons/availability/', dict(month='2030-01', place=place, duration=duration))
        self.assertEqual(result.status_code, status)
        return result.json()

    def test_offered_times_follow_length_place_and_other_bookings(self):
        self.book('12:00', duration=60)
        for duration, last_before in ((60, '10:45'), (90, '10:15'), (120, '09:45')):
            data = self.month(duration=duration)
            times = data['days'][DAY]
            self.assertEqual(data['duration'], duration)
            self.assertEqual(max(t for t in times if t < '12:00'), last_before)
            self.assertEqual(min(t for t in times if t > '12:00'), '13:15')
            self.assertEqual(max(times), {60: '23:00', 90: '22:30', 120: '22:00'}[duration])
        # Three hours ahead online, from the next day at home.
        self.assertEqual(min(self.month()['days']['2030-01-07']), '13:00')
        self.assertEqual(self.month('home')['days']['2030-01-07'], [])
        self.assertEqual(min(self.month('home')['days']['2030-01-08']), '07:00')
        for place, duration in (('', 60), ('online', 30), ('online', 45), ('x', 60), ('home', '')):
            self.month(place, duration, status=400)

    def test_every_offered_edge_is_accepted_and_the_next_one_is_not(self):
        self.book('12:00', duration=60)
        self.assertEqual(self.errors('10:30', status=409), {'preferred': 'timeUnavailable'})
        self.book('10:15')
        self.assertEqual(self.errors('13:00', status=409), {'preferred': 'timeUnavailable'})
        self.book('13:15', duration=120)
        self.assertEqual(self.errors('12:45', day='2030-01-07', status=409), {'preferred': 'timeUnavailable'})

    def test_it_and_lessons_see_each_other(self):
        self.book('12:00')
        fields = dict(service=Service.objects.first().pk, mode='advice', consultation_mode='online', name='T', email=self.user.email,
                      details='T', language='es', request_key=uuid4())
        busy = self.client.post('/api/it/request-v4/', fields | dict(preferred=f'{DAY} 13:00'))
        self.assertEqual(busy.status_code, 409)
        self.assertEqual(self.client.post('/api/it/request-v4/', fields | dict(preferred=f'{DAY} 13:45')).status_code, 201)
        self.assertEqual(self.errors('14:00', status=409), {'preferred': 'timeUnavailable'})

    def test_limits_apply(self):
        BookingRules.objects.filter(pk=1).update(new_daily=1)
        self.book()
        result = self.post('10:00')
        self.assertEqual((result.status_code, result.json()['code']), (429, 'bookingDaily'))

    # Cancel and move ------------------------------------------------------

    def manage(self, booking, status=200, **kw):
        with self.commit():
            result = self.client.post(f'/api/lessons/bookings/{booking.pk}/', dict(
                expectedStart=booking.slot.start.isoformat(), expectedDuration=booking.slot.duration) | kw)
        self.assertEqual(result.status_code, status, result.content)
        return result

    def test_cancelling_frees_the_time_and_keeps_history(self):
        b = self.book()
        start = b.slot.start
        self.manage(b, action='cancel')
        self.assertFalse(CalendarSlot.objects.exists())
        b.refresh_from_db()
        self.assertEqual((b.cancelled, b.slot, b.appointment_start, b.appointment_duration), (True, None, start, 90))
        self.assertTrue(Notification.objects.filter(scope='lessons', event='cancelled', staff=True).exists())
        item = self.client.get('/api/lessons/cabinet/').json()['items'][0]
        self.assertEqual((item['status'], item['canMove'], item['canCancel']), ('cancelled', False, False))
        self.assertEqual(len(self.client.get('/api/lessons/session/').json()['bookings']), 1)
        self.book()
        self.client.force_login(self.admin)
        for name in ('changelist', 'change'):
            url = reverse('admin:lessons_booking_' + name, args=[b.pk] if name == 'change' else [])
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_owner_cancels_and_deletes_in_the_admin(self):
        b, other = self.book(), self.book('10:00')
        self.client.force_login(self.admin)
        with self.commit():
            result = self.client.post(reverse('admin:lessons_booking_change', args=[b.pk]), dict(notes='', cancelled='on'))
        self.assertEqual(result.status_code, 302)
        self.assertEqual(CalendarSlot.objects.get().pk, other.slot_id)
        with self.commit():
            self.client.post(reverse('admin:lessons_booking_delete', args=[other.pk]), dict(post='yes'))
        self.assertFalse(CalendarSlot.objects.exists())
        self.assertEqual(Booking.objects.get().pk, b.pk)

    def move(self, booking, clock, status=200, day=DAY):
        with self.commit():
            result = self.client.post(f'/api/lessons/move/{booking.pk}/', dict(preferred=f'{day} {clock}',
                expectedStart=booking.slot.start.isoformat(), expectedDuration=booking.slot.duration))
        self.assertEqual(result.status_code, status, result.content)
        booking.refresh_from_db()
        return result

    def test_client_moves_a_lesson(self):
        b = self.book()
        other = self.book('10:00')
        item = next(i for i in self.client.get('/api/lessons/cabinet/').json()['items'] if i['id'] == str(b.pk))
        self.assertTrue(item['moveSupported'] and item['canMove'])
        times = self.client.get(f'/api/lessons/move/{b.pk}/availability/', dict(month='2030-01')).json()
        self.assertEqual(times['duration'], 90)
        self.assertNotIn('17:00', times['days'][DAY])
        self.assertIn('17:15', times['days'][DAY])
        self.assertNotIn('11:30', times['days'][DAY])
        self.move(b, '11:30', status=409)
        self.move(b, '11:45')
        b = Booking.objects.select_related('slot').get(pk=b.pk)
        self.assertEqual(b.slot.start, parse_start(f'{DAY} 11:45'))
        self.assertEqual(sorted(b.slot.units.values_list('instant', flat=True)), b.slot.ticks())
        self.assertEqual(TransferEvent.objects.get().kind, 'lesson')
        self.assertEqual(b.direction, other.direction)
        # The old way of moving between open slots would leave the time taken.
        self.manage(b, action='move', slot=other.slot_id, status=409)
        self.client.force_login(get_user_model().objects.create_user('lesson:other', email='other@example.test'))
        self.move(b, '20:00', status=404)

    def test_changes_close_a_day_before(self):
        b = self.book()
        self.now = b.slot.start - timedelta(hours=23)
        self.manage(b, action='cancel', status=409)
        self.assertEqual(self.move(b, '20:00', status=409).json()['code'], 'changeTooLate')

    # Owner views and mail -------------------------------------------------

    def test_mail_never_contains_learners(self):
        b = self.book(**ADDRESS, consultation_mode='home')
        for row in Notification.objects.filter(reference=str(b.pk), event='confirmed'):
            with override_settings(MAIL_ADMIN_EMAIL='owner@example.test'):
                payload, reason = current_payload(row, mail_policy(), self.now)
            self.assertTrue(payload, reason)
            text = payload['text'] + payload['html']
            self.assertIn('Ольга', text)
            self.assertIn('Ciudad Tres', text)
            for private in ('София', 'динозавров', 'Calle A', '612'):
                self.assertNotIn(private, text)

    def test_owner_sees_the_lesson_in_my_day_and_calendar(self):
        self.book(**ADDRESS, consultation_mode='home')
        self.client.force_login(self.admin)
        page = self.client.get(reverse('my_day'), dict(day=DAY)).content.decode()
        for text in ('Урок на дому', 'София, 6 лет, A1', 'Calle A 1, Ciudad Tres', 'Ольга (мама)', '+34 612 345 678',
                     'Любит динозавров', 'google.com/maps'):
            self.assertIn(text, page)
        data = self.client.get(reverse('admin:lessons_calendarslot_calendar_data'), dict(week=DAY)).json()
        event = data['events'][0]
        self.assertEqual((event['kind'], event['title'], event['duration']), ('lesson', 'София', 90))
        self.assertIn('На дому', event['detail'])


@override_settings(TRANSIT_ROUTE_PROVIDER='tmb', TMB_APP_ID='x', TMB_APP_KEY='x', GEOAPIFY_API_KEY='x',
                   TMB_ROUTE_DAY_LIMIT=500, TMB_ROUTE_MONTH_LIMIT=600)
class LessonTravelTests(LessonBookingTests):
    """The same behaviour with real trips switched on, plus trips themselves."""
    TRAVEL = {('H', 'A'): 90, ('H', 'B'): 90, ('A', 'B'): 15}

    def setUp(self):
        super().setUp()
        cfg = TravelPolicy.objects.get(pk=1)
        cfg.enabled, cfg.home_address, cfg.home_city = True, HOME, 'Ciudad Uno'
        cfg.save()
        self.broken = False
        fake = patch.object(TMBPlanner, 'seconds', autospec=True, side_effect=self.seconds)
        fake.start(); self.addCleanup(fake.stop)

    def seconds(self, planner, origin, destination, instant, *, arrival):
        a, b = ('H' if x == HOME else x.split()[1] for x in (origin, destination))
        if self.broken:
            raise routing.UnknownRoute
        return Decimal(60 * self.TRAVEL.get((a, b), self.TRAVEL.get((b, a), 0)))

    def test_offered_times_follow_length_place_and_other_bookings(self):
        self.assertTrue(self.month('home')['routing'])

    def at_home(self, clock, street='Calle A', **kw):
        return self.book(clock, **(ADDRESS | dict(street=street)), consultation_mode='home', **kw)

    def test_trips_of_lessons_and_their_neighbors(self):
        a = self.at_home('10:00')
        self.assertEqual((a.slot.travel_pair, a.slot.routing_state), ((105, 105), 'computed'))
        b = self.at_home('13:00', 'Calle B')
        a.slot.refresh_from_db()
        self.assertEqual((a.slot.travel_pair, b.slot.travel_pair), ((105, 30), (30, 105)))
        # Online work is possible while waiting near the next client.
        self.assertEqual(self.errors('12:00', duration=60, status=409), {'preferred': 'timeUnavailable'})
        self.manage(b, action='cancel')
        a.slot.refresh_from_db()
        self.assertEqual((a.slot.travel_pair, a.slot.routing_state), ((105, 105), 'computed'))

    def test_it_visit_and_lesson_are_neighbors(self):
        lesson = self.at_home('10:00')
        fields = dict(service=Service.objects.first().pk, mode='visit', name='T', email=self.user.email, details='T',
                      language='es', request_key=uuid4(), preferred=f'{DAY} 13:00', **(ADDRESS | dict(street='Calle B')))
        with self.commit():
            self.assertEqual(self.client.post('/api/it/request-v4/', fields).status_code, 201)
        lesson.slot.refresh_from_db()
        self.assertEqual(lesson.slot.travel_pair, (105, 30))
        visit = CalendarSlot.objects.get(service='it')
        self.move(lesson, '18:00')
        visit.refresh_from_db()
        slot = CalendarSlot.objects.get(service='lesson')
        self.assertEqual((visit.travel_pair, slot.travel_pair), ((105, 30), (30, 105)))

    def test_unknown_trip_reserves_time_and_tells_the_owner(self):
        self.broken = True
        b = self.at_home('12:00')
        self.assertEqual((b.slot.travel_pair, b.slot.routing_state), ((90, 90), 'fallback'))
        row = Notification.objects.get(scope='lessons', event='route')
        with override_settings(MAIL_ADMIN_EMAIL='owner@example.test'):
            payload, reason = current_payload(row, mail_policy(), self.now)
        self.assertTrue(payload, reason)
        self.assertIn('90', payload['text'])

    def test_too_far(self):
        with patch.dict(self.TRAVEL, {('H', 'A'): 170}):
            self.assertEqual(self.errors('12:00', status=409, consultation_mode='home', **ADDRESS), {'preferred': 'routeTooFar'})

    def test_random_days_stay_possible(self):
        import random
        for seed in range(12):
            rnd = random.Random(seed)
            Booking.objects.all().delete(); CalendarSlot.objects.all().delete(); cache.clear()
            for _ in range(14):
                active = list(Booking.objects.filter(cancelled=False).select_related('slot'))
                action = rnd.random()
                clock = f'{rnd.randrange(7, 23):02d}:{rnd.choice(("00", "15", "30", "45"))}'
                cache.clear()
                if active and action < .2:
                    self.manage(rnd.choice(active), action='cancel')
                elif active and action < .4:
                    b = rnd.choice(active)
                    with self.commit():
                        self.assertIn(self.client.post(f'/api/lessons/move/{b.pk}/', dict(preferred=f'{DAY} {clock}',
                            expectedStart=b.slot.start.isoformat(), expectedDuration=b.slot.duration)).status_code, (200, 409))
                else:
                    home = rnd.random() < .6
                    kw = dict(ADDRESS, street='Calle ' + rnd.choice('AB'), consultation_mode='home') if home else {}
                    self.assertIn(self.post(clock, duration=rnd.choice((60, 90, 120)), **kw).status_code, (201, 409))
                events = [day_plan.event(s) for s in CalendarSlot.objects.all()]
                self.assertEqual(day_plan.shortages(events, policy(), strict=False), {}, seed)
                self.assertEqual(CalendarSlot.objects.count(), Booking.objects.filter(cancelled=False).count())
