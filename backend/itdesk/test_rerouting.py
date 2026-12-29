"""Neighbor trips after bookings, cancellations, transfers and owner edits."""
from contextlib import contextmanager
import os
import random
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from lessons.models import BookingRules, CalendarSlot, Notification, RouteQuota, TravelPolicy
from lessons import day_plan
from lessons.schedule import MADRID, parse_start, policy
from lessons.test_clients import TestCase, Client

from . import rerouting, routing
from .models import Inquiry, Service
from .service_area import default_reserve, province_problem
from .tmb_routing import TMBPlanner

HOME, WORK = 'Casa Test 1, Ciudad Uno, España', 'Trabajo Test 2, Ciudad Dos, España'
# Pure travel minutes; streets identify the synthetic clients.
TRAVEL = {('H','A'):90, ('H','B'):90, ('A','B'):15, ('H','W'):15, ('A','W'):75, ('B','W'):75}


@override_settings(TRANSIT_ROUTE_PROVIDER='tmb', TMB_APP_ID='x', TMB_APP_KEY='x', GEOAPIFY_API_KEY='x',
                   TMB_ROUTE_DAY_LIMIT=50, TMB_ROUTE_MONTH_LIMIT=600)
class ReroutingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = parse_start('2030-01-07 10:00')
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start(); self.addCleanup(clock.stop)
        self.user = get_user_model().objects.create_user('lesson:reroute', email='client@example.test')
        self.client.force_login(self.user)
        self.admin = get_user_model().objects.create_superuser('owner', 'owner@example.test', 'test')
        cfg = TravelPolicy.objects.get(pk=1)
        cfg.enabled, cfg.home_address, cfg.home_city, cfg.work_address = True, HOME, 'Ciudad Uno', WORK
        cfg.save()
        self.cfg = cfg
        BookingRules.objects.filter(pk=1).update(new_daily=100,new_active=100,all_new_daily=100,all_new_active=100,
            new_moves=100,trusted_moves=100)
        self.broken, self.calls = set(), []
        rerouting._session.__dict__.clear()
        fake = patch.object(TMBPlanner, 'seconds', autospec=True, side_effect=self.seconds)
        fake.start(); self.addCleanup(fake.stop)

    def seconds(self, planner, origin, destination, instant, *, arrival):
        def key(address):
            return {HOME:'H', WORK:'W'}.get(address) or address[:1]
        a, b = key(origin), key(destination)
        self.calls.append((a, b, instant.astimezone(MADRID).strftime('%H:%M'), arrival))
        if not a or not b or {a, b} & self.broken:
            raise routing.UnknownRoute
        return Decimal(60*TRAVEL.get((a, b), TRAVEL.get((b, a), 0)))

    @contextmanager
    def commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            yield

    def post(self, clock, street='A', day='2030-01-09', **kw):
        fields = dict(service=Service.objects.first().pk, mode='visit', name='Test', email=self.user.email,
            details='Task', language='es', preferred=f'{day} {clock}', city='Ciudad Tres', province='Barcelona',
            street=street, street_number='1', address_kind='house', request_key=uuid4()) | kw
        with self.commit():
            return self.client.post('/api/it/request-v4/', fields)

    def book(self, clock, street='A', **kw):
        result = self.post(clock, street, **kw)
        self.assertEqual(result.status_code, 201, result.content)
        return Inquiry.objects.get(ref=result.json()['reference'])

    def online(self, clock, **kw):
        return self.post(clock, mode='advice', consultation_mode='online', **kw)

    def state(self, inquiry):
        slot = CalendarSlot.objects.get(inquiry=inquiry)
        return (*slot.travel_pair, slot.routing_state)

    def cancel(self, inquiry):
        with self.commit():
            self.assertEqual(self.client.post(f'/api/it/cancel/{inquiry.ref}/').status_code, 200)

    def mails(self):
        return Notification.objects.filter(event='route')

    def test_neighbors_share_the_direct_trip_in_both_booking_orders(self):
        for order in (('10:30','A','13:00','B'), ('13:00','B','10:30','A')):
            with self.subTest(order=order):
                first, second = self.book(*order[:2]), self.book(*order[2:])
                early, late = sorted((first, second), key=lambda i: i.slot.start)
                self.assertEqual(self.state(early), (105,30,'computed'))
                self.assertEqual(self.state(late), (30,105,'computed'))
                self.cancel(late)
                self.assertEqual(self.state(early), (105,105,'computed'))
                self.cancel(early)
        self.assertFalse(self.mails().exists())

    def test_cancelled_previous_client_never_leaves_a_short_trip(self):
        first, second = self.book('10:00'), self.book('14:00','B')
        self.calls.clear()
        self.cancel(first)
        self.assertEqual(self.state(second), (105,105,'computed'))
        self.assertEqual(self.calls, [('H','B','13:45',True)])
        self.assertEqual(self.online('12:30').status_code, 409)
        self.assertEqual(self.online('11:15').status_code, 201)

    def test_known_home_trip_is_restored_without_provider(self):
        second = self.book('14:00','B')
        first = self.book('10:00')
        self.calls.clear()
        self.broken = {'H'}
        self.cancel(first)
        self.assertEqual(self.state(second), (105,105,'computed'))
        self.assertEqual(self.calls, [])

    def test_middle_client_is_inserted_and_removed(self):
        a, b = self.book('08:00'), self.book('18:00','B')
        self.assertEqual(self.state(a)[1], 30)
        middle = self.book('12:00', 'S', city='Ciudad Cuatro')
        self.assertEqual((self.state(a)[1], self.state(middle)[:2], self.state(b)[0]), (15,(15,15),15))
        self.cancel(middle)
        self.assertEqual((self.state(a), self.state(b)), ((105,30,'computed'),(30,105,'computed')))

    def test_online_during_waiting_and_order_of_the_trip(self):
        self.book('10:00'); self.book('15:00','B')
        self.assertEqual(self.online('12:15').status_code, 409)
        self.assertEqual(self.online('14:00').status_code, 409)
        self.assertEqual(self.post('12:30', mode='remote').status_code, 201)
        week = self.client.get('/api/it/schedule/').json()['days'][2]
        self.assertFalse([s for s in week['starts'] for lo, hi in week['busy'] if s < hi and s+60 > lo])

    def test_waiting_window_is_visible_in_the_public_week(self):
        self.book('10:00'); self.book('15:00','B')
        week = self.client.get('/api/it/schedule/').json()['days'][2]
        self.assertTrue({750,780,810} <= set(week['starts']))
        self.assertNotIn(840, week['starts'])
        month = self.client.get('/api/it/availability/',{'month':'2030-01','mode':'advice','consultation_mode':'online'}).json()
        self.assertTrue({f'{m//60:02d}:{m%60:02d}' for m in week['starts']} <= set(month['days']['2030-01-09']))

    def test_failed_recalculation_keeps_safe_value_and_informs_owner_once(self):
        first, second = self.book('10:00'), self.book('14:00','B')
        self.broken = {'H'}
        self.cancel(first)
        self.assertEqual(self.state(second), (90,105,'fallback'))
        self.assertEqual(self.mails().filter(staff=True, reference=str(second.pk)).count(), 1)
        self.assertIn('90 мин туда, 105 мин обратно', rerouting.route_message(second.__class__.objects.get(pk=second.pk)))

    def test_impossible_day_after_cancellation_is_reported_not_changed(self):
        # The second client can be reached from the first one only.
        self.book('10:00', day='2030-01-09')
        TRAVEL_FAR = {('H','F'):200, ('A','F'):30}
        with patch.dict(TRAVEL, TRAVEL_FAR):
            first = Inquiry.objects.get()
            with patch.dict(TRAVEL, {('H','F'):100}):
                far = self.book('12:45','F')
            CalendarSlot.objects.filter(pk=far.slot_id).update(home_before_minutes=None)
            self.cancel(first)
        self.assertEqual(self.state(far)[0], 180)
        self.assertEqual(self.state(far)[2], 'fallback')
        self.assertEqual(Inquiry.objects.get(pk=far.pk).status, 'confirmed')
        self.assertEqual(self.mails().filter(reference=str(far.pk)).count(), 1)

    def test_late_day_message_names_only_times(self):
        first, second = self.book('10:00'), self.book('12:30','B')
        with self.commit():
            CalendarSlot.objects.filter(pk=second.slot_id).update(travel_before_minutes=90)
        text = rerouting.route_message(Inquiry.objects.get(pk=second.pk))
        self.assertIn('12:00 → 12:30: нужно 90 мин, есть 30 мин.', text)
        self.assertNotIn('Test', text)

    def test_transfer_repairs_old_and_new_neighbors(self):
        a, b, c = self.book('08:00'), self.book('11:00','B'), self.book('18:00')
        data = dict(expectedStart=b.slot.start.isoformat(), expectedDuration=120, preferred='2030-01-10 11:00')
        with self.commit():
            result = self.client.post(f'/api/it/move/{b.ref}/', data)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.state(b), (105,105,'computed'))
        self.assertEqual((self.state(a), self.state(c)), ((105,15,'computed'),(15,105,'computed')))

    def test_transfer_within_the_same_day(self):
        a, b = self.book('08:00'), self.book('12:00','B')
        with self.commit():
            result = self.client.post(f'/api/it/move/{a.ref}/', dict(expectedStart=a.slot.start.isoformat(),
                expectedDuration=120, preferred='2030-01-09 15:00'))
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual((self.state(b), self.state(a)), ((105,30,'computed'),(30,105,'computed')))

    def test_owner_block_between_visits_and_its_removal(self):
        a, b = self.book('08:00'), self.book('18:00','B')
        with self.commit():
            work = CalendarSlot.objects.create(start=parse_start('2030-01-09 12:00'), duration=120, service='blocked',
                                               category='work', open=False)
        self.assertEqual(work.travel_pair, (30,30))
        self.assertEqual((self.state(a), self.state(b)), ((105,90,'computed'),(90,105,'computed')))
        with self.commit():
            work.delete()
        self.assertEqual((self.state(a), self.state(b)), ((105,30,'computed'),(30,105,'computed')))

    def test_manual_reserve_is_never_reduced(self):
        a = self.book('08:00')
        CalendarSlot.objects.filter(pk=a.slot_id).update(travel_after_minutes=120, routing_state='manual')
        self.assertEqual(self.post('11:45','B').status_code, 409)
        b = self.book('12:00','B')
        self.assertEqual((self.state(a), self.state(b)), ((105,120,'manual'),(30,105,'computed')))
        self.cancel(b)
        self.assertEqual(self.state(a), (105,120,'manual'))

    def test_extended_visit_and_owner_address_change(self):
        a = self.book('08:00')
        self.calls.clear()
        slot = CalendarSlot.objects.get(pk=a.slot_id)
        with self.commit():
            slot.duration = 150
            slot.save()
        self.assertEqual(self.calls, [('A','H','10:30',False)])
        self.assertEqual(self.state(a), (105,105,'computed'))
        with patch.dict(TRAVEL, {('H','A'):45}), self.commit():
            self.cfg.home_city = 'Otra'
            self.cfg.save()
            self.assertEqual(self.state(a)[0], 105)
            self.cfg.home_address = 'Hogar Nuevo 5, Otra, España'
            self.cfg.save()
        self.assertEqual(self.state(a), (60,60,'computed'))

    def test_address_change_with_one_failed_side_stays_marked(self):
        a = self.book('08:00')
        with self.commit():
            CalendarSlot.objects.create(start=parse_start('2030-01-09 14:00'), duration=60, service='blocked',
                                        category='work', open=False)
        self.assertEqual(self.state(a), (105,90,'computed'))
        self.cfg.home_address = 'Zona Desconocida 1'
        self.broken = {'Z'}
        with self.commit():
            self.cfg.save()
        self.assertEqual(self.state(a), (105,90,'fallback'))
        self.assertEqual(self.mails().count(), 1)

    def test_visit_booked_before_routing_keeps_its_reserve(self):
        self.cfg.enabled = False; self.cfg.save()
        a = self.book('08:00')
        self.assertEqual(self.state(a), (60,60,''))
        self.cfg.enabled = True; self.cfg.save()
        self.assertEqual(self.post('10:45','B').status_code, 409)
        b = self.book('11:00','B')
        self.assertEqual((self.state(a), self.state(b)), ((60,60,''),(30,105,'computed')))
        self.cancel(b)
        self.assertEqual(self.state(a), (60,60,''))

    def test_random_calendar_changes_keep_every_trip_exact(self):
        """Bookings, cancellations and transfers through the public API."""
        rng = random.Random(int(os.environ.get('ROUTE_SEED', 7)))
        place = lambda i: i.street if i.mode == 'visit' else ''
        accepted = 0
        for _ in range(int(os.environ.get('ROUTE_DAYS', 12))):
            for _ in range(9):
                live = list(Inquiry.objects.filter(status='confirmed').select_related('slot').order_by('slot__start'))
                clock = f'{rng.randrange(6,23):02d}:{rng.choice((0,15,30,45)):02d}'
                action = rng.random()
                if live and action < .2:
                    self.cancel(rng.choice(live))
                elif live and action < .4:
                    item = rng.choice(live)
                    with self.commit():
                        self.client.post(f'/api/it/move/{item.ref}/', dict(expectedStart=item.slot.start.isoformat(),
                            expectedDuration=item.slot.duration, preferred=f'2030-01-09 {clock}'))
                elif action < .55:
                    accepted += self.online(clock).status_code == 201
                else:
                    accepted += self.post(clock, rng.choice('AB')).status_code == 201
                live = list(Inquiry.objects.filter(status='confirmed').select_related('slot').order_by('slot__start'))
                events = [day_plan.event(i.slot) for i in live]
                self.assertEqual(day_plan.shortages(events, policy(), strict=False), {})
                visits = [i for i in live if place(i)]
                for n, item in enumerate(visits):
                    before = place(visits[n-1]) if n else 'H'
                    after = place(visits[n+1]) if n+1 < len(visits) else 'H'
                    reserve = lambda x: max(15, TRAVEL.get((x, item.street), TRAVEL.get((item.street, x), 0)) + 15)
                    self.assertEqual(self.state(item), (reserve(before), reserve(after), 'computed'))
                week = self.client.get('/api/it/schedule/').json()['days'][2]
                self.assertFalse([m for m in week['starts'] for lo, hi in week['busy'] if m < hi and m+60 > lo])
            Inquiry.objects.all().delete()
            RouteQuota.objects.update(day_used=0, month_used=0, clients={})
            Notification.objects.all().delete()
            cache.clear()
        self.assertGreater(accepted, 20)

    def test_calendar_recalculation_has_no_client_ceiling_but_shared_limit(self):
        for _ in range(routing.MAX_CLIENT_DAY + 3):
            self.assertTrue(routing.take_credit(''))
        row = RouteQuota.objects.get(pk=1)
        self.assertEqual((row.day_used, row.clients), (routing.MAX_CLIENT_DAY + 3, {}))
        with override_settings(TMB_ROUTE_DAY_LIMIT=row.day_used):
            self.assertFalse(routing.take_credit(''))

    def test_provinces_and_default_reserves(self):
        for value, code in (('Barcelona',''),('BARCELONA ',''),('Gerona',''),('Lérida',''),('tarragona',''),
                            ('Madrid','provinceNotServed'),('València','provinceNotServed'),('Bcn','provinceUnknown')):
            self.assertEqual(province_problem(value), code, value)
        result = self.post('12:00', province='Madrid')
        self.assertEqual((result.status_code, result.json()['errors']), (400, {'province':'provinceNotServed'}))
        self.assertEqual(self.calls, [])
        self.assertFalse(Inquiry.objects.exists())
        self.assertEqual(self.online('12:00', province='Madrid').status_code, 201)
        self.broken = {'H'}
        self.assertEqual(self.state(self.book('12:00', city='CIUDAD  Uno'.replace('  ',' '), day='2030-01-10')), (45,45,'fallback'))
        self.assertEqual(self.state(self.book('12:00', day='2030-01-11')), (90,90,'fallback'))
        self.assertEqual(self.state(self.book('12:00', province='Girona', day='2030-01-14')), (180,180,'fallback'))
        self.assertEqual(self.mails().count(), 3)
        self.assertEqual(self.post('08:00', province='Girona', day='2030-01-15').status_code, 409)
        self.broken = set()
        self.assertEqual(self.state(self.book('12:00', province='Lleida', day='2030-01-16')), (105,105,'computed'))
        with patch.dict(TRAVEL, {('H','A'):166}):
            self.assertEqual(self.post('12:00', province='Lleida', day='2030-01-17').json()['errors']['preferred'], 'routeTooFar')

    def test_coordinates_home_uses_the_separate_city(self):
        home = routing.Place('geo:41.50,2.10', 'Ciudad Uno')
        self.assertEqual(default_reserve(home, routing.Place('X 1', 'ciudad uno', 'Barcelona')), 45)
        self.assertEqual(default_reserve(routing.Place('geo:41.50,2.10'), routing.Place('X 1', 'ciudad uno', 'Barcelona')), 90)
        self.assertEqual(default_reserve(routing.Place('Calle 1, 08204 Ciudad Uno'), routing.Place('X 1', 'Ciudad Uno', 'Barcelona')), 45)

    def test_admin_calendar_reports_conflict_with_calculated_trip(self):
        a = self.book('10:00')
        client = Client(); client.force_login(self.admin)
        payload = dict(action='create', dates=['2030-01-09'], kind='private', start=780, end=840, travel=0, weeks=1)
        url = reverse('admin:lessons_calendarslot_calendar_mutate')
        result = client.post(url, payload, content_type='application/json')
        self.assertEqual(result.status_code, 409)
        self.assertIn('10:00–12:00', result.json()['error'])
        self.assertEqual(self.state(a), (105,105,'computed'))
        with self.commit():
            result = client.post(url, payload | dict(start=840, end=900), content_type='application/json')
        self.assertEqual(result.status_code, 200, result.content)
        # Unknown personal location: never a shorter trip, and an email.
        self.assertEqual(self.state(a), (105,105,'fallback'))
        self.assertEqual(self.mails().count(), 1)

    def test_owner_email_content(self):
        from lessons.models import NotificationPolicy
        from lessons.notifications import current_payload
        self.broken = {'H'}
        a = self.book('12:00')
        row = self.mails().get()
        with override_settings(MAIL_ADMIN_EMAIL='owner@example.test'):
            payload, reason = current_payload(row, NotificationPolicy.objects.get(pk=1), timezone.now())
            self.assertEqual((reason, payload['to']), ('', ['owner@example.test']))
            self.assertIn('Проверь дорогу', payload['subject'])
            self.assertIn('90 мин туда', payload['text'])
            CalendarSlot.objects.filter(pk=a.slot_id).update(routing_state='manual')
            self.assertEqual(current_payload(row, NotificationPolicy.objects.get(pk=1), timezone.now()), (None,'route_resolved'))
