"""Private phone page: access, contents, week change and departure hints."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from itdesk.models import Inquiry, Service

from .models import Booking, CalendarSlot, Direction
from .schedule import parse_start
from .test_clients import TestCase, Client


class MyDayTests(TestCase):
    def setUp(self):
        self.now = parse_start('2030-01-09 07:00')  # Wednesday
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start(); self.addCleanup(clock.stop)
        self.admin = get_user_model().objects.create_superuser('day-owner', 'owner@example.test', 'test')
        self.client.force_login(self.admin)
        self.url = reverse('my_day')

    def slot(self, at, length=120, **kw):
        slot = CalendarSlot(start=parse_start(at), duration=length, open=False, **kw)
        slot.trips_planned = True
        slot.save()
        return slot

    def visit(self, at, name, before=105, after=105, **kw):
        slot = self.slot(at, service='it', auto_reserved=True, travel_minutes=60, travel_before_minutes=before,
                         travel_after_minutes=after, routing_state='computed',
                         **{k: kw.pop(k) for k in list(kw) if k.startswith('home_')})
        return Inquiry.objects.create(slot=slot, status='confirmed', mode='visit', name=name, email='client@example.test',
            language='es', details='Broken Wi-Fi', city='Barcelona', province='Barcelona', street='Calle Ejemplo',
            street_number='12', postal_code='08001', floor='3', door='2', service=Service.objects.first(), **kw)

    def online(self, at, name, length=60):
        slot = self.slot(at, length, service='it', auto_reserved=True, travel_minutes=0)
        return Inquiry.objects.create(slot=slot, status='confirmed', mode='advice', consultation_mode='online', name=name,
            email='online@example.test', language='es', details='Question')

    def hints(self, day=''):
        items = self.client.get(self.url, {'day': day} if day else {}).context_data['items']
        return [(i['name'], i['start'], i['end'], i['hint']) for i in items]

    def test_only_the_owner(self):
        self.visit('2030-01-09 10:00', 'Secret client')
        self.assertEqual(self.url, '/admin/my-day/')
        self.assertEqual(self.client.post(self.url).status_code, 405)
        response = self.client.get(self.url)
        self.assertContains(response, 'Secret client')
        self.assertIn('no-store', response.headers['Cache-Control'])
        guest = Client()
        response = guest.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].startswith('/admin/login/?next=/admin/my-day/'))
        guest.force_login(get_user_model().objects.create_user('lesson:somebody', email='a@example.test'))
        self.assertEqual(guest.get(self.url).status_code, 302)
        staff = Client()
        staff.force_login(get_user_model().objects.create_user('helper', is_staff=True))
        response = staff.get(self.url)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b'Secret client', response.content)

    def test_clients_and_lessons_without_travel_or_private_events(self):
        self.slot('2030-01-09 07:30', 60, service='blocked', category='work', admin_label='Hidden work')
        self.slot('2030-01-09 21:00', 60, service='blocked', category='private', admin_label='Hidden private')
        self.visit('2030-01-09 11:00', 'Marta <b>', address_extra='Second bell')
        lesson = CalendarSlot.objects.create(start=parse_start('2030-01-09 17:00'), service='lesson', duration=60)
        Booking.objects.create(owner=self.admin, direction=Direction.objects.first(), learner='Pablo', slot=lesson, child=True)
        CalendarSlot.objects.create(start=parse_start('2030-01-09 19:00'), service='lesson', duration=60)
        self.slot('2030-01-09 20:00', 60, service='lesson', admin_label='Manual lesson')
        response = self.client.get(self.url)
        self.assertEqual([(i['name'], i['start'], i['end']) for i in response.context_data['items']],
            [('Marta <b>','11:00','13:00'),('Pablo','17:00','18:00'),('Manual lesson','20:00','21:00')])
        for text in ('Calle Ejemplo 12, Barcelona','этаж 3 · дверь 2','Second bell','Broken Wi-Fi','client@example.test','Marta &lt;b&gt;'):
            self.assertContains(response, text)
        self.assertContains(response, 'destination=Calle+Ejemplo+12%2C+08001%2C+Barcelona%2C+Barcelona')
        self.assertNotContains(response, 'Hidden')
        self.assertNotContains(response, 'Marta <b>')
        self.assertEqual([d['count'] for d in response.context_data['days']], [0,0,3,0,0,0,0])

    def test_hints_follow_the_calendar_rules(self):
        self.visit('2030-01-09 10:00', 'A', 105, 45)
        self.online('2030-01-09 13:00', 'Online')
        self.visit('2030-01-09 15:00', 'B', 45, 105)
        self.assertEqual([h[3] for h in self.hints()], ['Выехать не позже 08:15',
            'Сначала дорога к клиенту на 15:00: до 45 мин', 'Ты уже рядом с клиентом'])
        self.now = parse_start('2030-01-09 12:30')
        self.assertEqual(self.hints()[0][3], '')

    def test_waiting_or_three_hours_at_home(self):
        self.visit('2030-01-10 08:00', 'A', 105, 45, home_after_minutes=105)
        self.visit('2030-01-10 16:15', 'B', 45, 105, home_before_minutes=105)
        self.assertEqual(self.hints('2030-01-10')[1][3], 'Дорога до 45 мин, потом ждать около 5 ч 30 мин')
        CalendarSlot.objects.filter(inquiry__name='B').update(start=parse_start('2030-01-10 16:30'))
        self.assertEqual(self.hints('2030-01-10')[1][3], 'Успеваешь домой примерно на 3 ч')

    def test_departure_after_hidden_work_and_unchecked_route(self):
        self.slot('2030-01-09 08:00', 240, service='blocked', category='work')
        inquiry = self.visit('2030-01-09 15:00', 'A', 75)
        CalendarSlot.objects.filter(pk=inquiry.slot_id).update(routing_state='fallback')
        self.assertEqual(self.hints()[0][3], 'Выехать не позже 13:45')
        self.assertContains(self.client.get(self.url), 'Маршрут не проверен')

    def test_week_changes_on_monday_midnight_and_limits(self):
        self.online('2030-01-13 20:00', 'Sunday')
        self.online('2030-01-14 10:00', 'Monday')
        self.now = parse_start('2030-01-13 23:59')
        response = self.client.get(self.url)
        self.assertEqual(response.context_data['week'], '7 января – 13 января')
        self.assertContains(response, 'Sunday')
        self.now += timedelta(minutes=1)
        response = self.client.get(self.url)
        self.assertEqual(response.context_data['week'], '14 января – 20 января')
        self.assertContains(response, 'Monday')
        self.assertNotContains(response, 'Sunday')
        self.assertEqual(response.context_data['previous'], '')
        for bad in ('2030-01-13','2031-01-01','oops','20300115','2030-1-15'):
            self.assertRedirects(self.client.get(self.url, {'day': bad}), self.url)
        self.assertEqual(self.client.get(self.url, {'day':'2030-01-22'}).context_data['previous'], self.url)

    def test_cancelled_disappears_and_done_is_marked(self):
        done, gone = self.online('2030-01-09 08:00', 'Done'), self.online('2030-01-09 10:00', 'Gone')
        gone.status = 'cancelled'; gone.save()
        self.now = parse_start('2030-01-09 12:00')
        done.status = 'done'; done.save()
        response = self.client.get(self.url)
        self.assertContains(response, 'готово')
        self.assertNotContains(response, 'Gone')

    def test_constant_number_of_queries(self):
        for hours in ((8,), (10, 12, 14)):
            for hour in hours:
                self.online(f'2030-01-09 {hour:02d}:00', 'X')
            with self.assertNumQueries(4):
                self.client.get(self.url)
