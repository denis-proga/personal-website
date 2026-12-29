from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from itdesk.models import Inquiry
from .models import Booking, CalendarSlot, CalendarUnit, Direction
from .schedule import MADRID, parse_start


class AdminCalendarTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser('calendar-admin', 'admin@example.test', 'test')
        self.client.force_login(self.admin)
        today = timezone.localtime(timezone.now(), MADRID).date()
        self.monday = today + timedelta(days=7-today.weekday())
        self.page = reverse('admin:lessons_calendarslot_calendar')
        self.data = reverse('admin:lessons_calendarslot_calendar_data')
        self.mutate = reverse('admin:lessons_calendarslot_calendar_mutate')

    def request(self, **kwargs):
        payload = dict(action='create', dates=[self.monday.isoformat()], kind='work',
                       start=480, end=720, weeks=1, label='Private title')
        payload.update(kwargs)
        return self.client.post(self.mutate, payload, content_type='application/json')

    def test_staff_boundary_and_csrf(self):
        self.assertContains(self.client.get(self.page), 'Календарь расписания')
        self.assertContains(self.client.get(reverse('admin:lessons_calendarslot_changelist')), self.page)
        self.client.logout()
        self.assertEqual(self.client.get(self.data).status_code, 302)
        self.assertEqual(self.request().status_code, 302)
        staff = get_user_model().objects.create_user('ordinary-staff', is_staff=True)
        self.client.force_login(staff)
        for url in (self.page, self.data):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.request().status_code, 403)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin)
        payload = dict(action='create', dates=[self.monday.isoformat()],
                       kind='private', start=720, end=750, travel=0, weeks=1)
        self.assertEqual(strict.post(self.mutate, payload, content_type='application/json').status_code, 403)
        strict.get(self.page)
        token = strict.cookies['csrftoken'].value
        self.assertEqual(strict.post(self.mutate, payload, content_type='application/json',
                                     HTTP_X_CSRFTOKEN=token).status_code, 200)
        self.assertEqual(strict.get(self.mutate).status_code, 405)

    def test_multi_day_repetition_travel_and_public_privacy(self):
        tue = self.monday + timedelta(days=1)
        response = self.request(dates=[self.monday.isoformat(), tue.isoformat()], weeks=2)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['count'], 4)
        self.assertEqual(CalendarSlot.objects.count(), 4)
        self.assertEqual(len(set(CalendarSlot.objects.values_list('series', flat=True))), 1)
        self.assertEqual(set(CalendarSlot.objects.values_list('travel_minutes', flat=True)), {30})
        self.assertEqual(CalendarUnit.objects.count(), 4*16)
        response = self.request(kind='college', start=900, end=1230, label='Study')
        self.assertEqual(response.status_code, 200, response.content)
        college = CalendarSlot.objects.get(category='college')
        self.assertEqual(college.travel_minutes, 60)
        # Exact boundary (12:00 + 30 min) is legal, one half-hour too early is not.
        self.assertEqual(self.request(kind='private', start=720, end=750).status_code, 409)
        self.assertEqual(self.request(kind='private', start=750, end=780).status_code, 200)
        data = self.client.get(self.data, {'week': self.monday.isoformat()}).json()
        self.assertEqual(data['weekStart'], self.monday.isoformat())
        self.assertTrue(any(event['title']=='Study' for event in data['events']))
        self.assertTrue(all(event['editable'] for event in data['events']))
        public = self.client.get('/api/it/schedule/', {'week':1}).json()
        self.assertEqual(public['days'][0]['busy'], [[450,750],[750,780],[840,1290]])
        self.assertNotIn('Private title', str(public))
        self.assertNotIn('Study', str(public))
        self.assertNotIn('category', str(public))
        self.assertNotIn(420, public['days'][0]['starts'])

    def test_conflict_rolls_back_full_series_and_units(self):
        later = self.monday + timedelta(weeks=1)
        other = CalendarSlot.objects.create(start=parse_start(f'{later} 12:30'),
                                            service='it', duration=60, travel_minutes=60)
        response = self.request(weeks=2)
        self.assertEqual(response.status_code, 409)
        self.assertIn(later.strftime('%d.%m.%Y'), response.json()['error'])
        self.assertEqual(list(CalendarSlot.objects.values_list('id', flat=True)), [other.pk])
        self.assertEqual(CalendarUnit.objects.count(), 4)

    def test_edit_delete_series_and_midnight(self):
        self.assertEqual(self.request(kind='private', start=1380, end=1440, weeks=3).status_code, 200)
        first = CalendarSlot.objects.order_by('start').first()
        series = first.series
        self.assertEqual(self.request(action='edit', id=first.pk, kind='private',
                                      start=1320, end=1440, label='Updated').status_code, 200)
        first.refresh_from_db()
        self.assertEqual(first.duration, 120)
        self.assertEqual(first.admin_label, 'Updated')
        self.assertEqual(first.series, series)
        old = CalendarSlot.objects.create(start=parse_start(f'{self.monday-timedelta(days=14)} 08:00'),
                                         service='blocked', category='private', duration=60,
                                         open=False, series=series)
        response = self.request(action='delete_series', id=first.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['count'], 3)
        self.assertEqual(CalendarSlot.objects.count(), 1)
        self.assertTrue(CalendarSlot.objects.filter(pk=old.pk).exists())
        self.assertEqual(CalendarUnit.objects.count(), 4)
        self.assertEqual(self.request(action='delete', id=old.pk).status_code, 409)
        self.assertEqual(self.request(kind='college', start=1380, end=1440).status_code, 400)

    def test_protect_client_bookings_and_manual_lesson_not_publicly_open(self):
        slot = CalendarSlot.objects.create(start=parse_start(f'{self.monday} 10:00'),
                                            service='it', open=False, duration=60, auto_reserved=True)
        inquiry = Inquiry.objects.create(name='Client name', email='client@example.test', mode='advice',
                                         consultation_mode='online', status='confirmed',
                                         language='ru', details='Private request', slot=slot)
        lesson = CalendarSlot.objects.create(start=parse_start(f'{self.monday} 12:00'),
                                              service='lesson', duration=60)
        Booking.objects.create(owner=self.admin, direction=Direction.objects.first(),
                               learner='Student name', slot=lesson)
        for ident in (slot.pk, lesson.pk):
            self.assertEqual(self.request(action='delete', id=ident).status_code, 409)
            self.assertEqual(self.request(action='edit', id=ident).status_code, 409)
        events = self.client.get(self.data, {'week': self.monday.isoformat()}).json()['events']
        self.assertEqual(events[0]['title'], 'Client name')
        self.assertEqual(events[0]['link'], reverse('admin:itdesk_inquiry_change', args=[inquiry.pk]))
        self.assertTrue(events[0]['extend'])
        self.assertFalse(events[0]['editable'])
        self.assertEqual(events[1]['title'], 'Student name')
        self.assertFalse(events[1]['editable'])
        self.assertEqual(self.request(kind='lesson', start=840, end=900).status_code, 200)
        manual = CalendarSlot.objects.get(service='lesson', open=False)
        self.assertNotIn(manual.pk, [s['id'] for s in self.client.get('/api/lessons/').json()['slots']])
        public = self.client.get('/api/it/schedule/', {'week':1}).json()
        self.assertNotIn('Client name', str(public))
        self.assertNotIn('Student name', str(public))

    def test_asymmetric_travel_is_saved_and_blocks_both_sides(self):
        # Common 30, explicit inbound 0, explicit outbound 90: all three
        # values must survive saving, loading and the public anonymous view.
        result = self.request(travel=30, travelBefore=0, travelAfter=90)
        self.assertEqual(result.status_code, 200, result.content)
        slot = CalendarSlot.objects.get()
        self.assertEqual(slot.travel_pair, (0, 90))
        self.assertEqual(slot.travel_minutes, 30)
        event = self.client.get(self.data, {'week': self.monday.isoformat()}).json()['events'][0]
        self.assertEqual((event['travel'], event['travelBefore'], event['travelAfter']), (30, 0, 90))
        public = self.client.get('/api/it/schedule/', {'week':1}).json()['days'][0]
        self.assertEqual(public['busy'], [[480,810]])
        # No travel before it, but a client appointment still ends 15 minutes earlier.
        self.assertNotIn(420, public['starts'])
        self.assertIn(390, public['starts'])
        self.assertNotIn(780, public['starts'])
        self.assertIn(810, public['starts'])
        self.assertNotIn('travelAfter', str(public))
        # Previous and next appointments: use only their adjacent sides.
        self.assertEqual(self.request(kind='it', start=420, end=480).status_code, 200)
        self.assertEqual(self.request(kind='private', start=780, end=810).status_code, 409)
        self.assertEqual(self.request(kind='private', start=810, end=870, travel=60,
                                      travelBefore=30, travelAfter=120).status_code, 200)
        # Later appointment's incoming 30 does not add to the earlier 90.
        # Increasing the earlier outgoing buffer must reject the entire edit.
        failed = self.request(action='edit', id=slot.pk, travel=30, travelBefore=0, travelAfter=120)
        self.assertEqual(failed.status_code, 409)
        slot.refresh_from_db()
        self.assertEqual(slot.travel_pair, (0,90))
        # Clear one side to inherit common; preserve the other explicit zero.
        self.assertEqual(self.request(action='edit', id=slot.pk, travel=30,
                                      travelBefore=0, travelAfter=None).status_code, 200)
        slot.refresh_from_db()
        self.assertEqual(slot.travel_pair, (0,30))
        self.assertIsNone(slot.travel_after_minutes)

    def test_manual_choices_defaults_and_day_boundaries(self):
        # Every manual category accepts all five common choices. Explicit 0
        # must never be silently changed back to work/college defaults.
        for i, kind in enumerate(('work','college','it','lesson','private')):
            day = self.monday + timedelta(days=i)
            for value in (0,30,60,90,120):
                result = self.request(kind=kind, dates=[day.isoformat()],
                                      start=480, end=720, travel=value)
                self.assertEqual(result.status_code, 200, result.content)
                slot = CalendarSlot.objects.get()
                self.assertEqual(slot.travel_pair,(value,value))
                slot.delete()
        for value in (15, 45, 150, -30, True, '60'):
            self.assertEqual(self.request(travelAfter=value).status_code,400)
        self.assertEqual(self.request(start=360, end=420, travelBefore=30).status_code,400)
        self.assertEqual(self.request(start=1320, end=1410, travelAfter=60).status_code,400)
        self.assertEqual(self.request(start=360, end=420, travel=120,
                                      travelBefore=0).status_code,200)
        self.assertEqual(self.request(start=1320, end=1440, travel=120,
                                      travelAfter=0).status_code,200)

    def test_asymmetric_repetition_and_existing_symmetric_records(self):
        legacy = CalendarSlot.objects.create(start=parse_start(f'{self.monday} 10:00'),
            service='blocked', category='college', duration=60, travel_minutes=60)
        self.assertEqual(legacy.travel_pair, (60, 60))
        self.assertIsNone(legacy.travel_before_minutes)
        response = self.request(kind='work', dates=[(self.monday+timedelta(days=1)).isoformat()],
            travel=90, travelBefore=30, travelAfter=120,weeks=2)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual([s.travel_pair for s in CalendarSlot.objects.filter(category='work')],
                         [(30,120),(30,120)])


    def test_private_route_address_create_edit_and_access(self):
        addr='Synthetic place 123, Test City'
        r=self.request(kind='private',routeAddress=addr)
        self.assertEqual(r.status_code,200,r.content)
        slot=CalendarSlot.objects.get()
        self.assertEqual(slot.route_address,addr)
        self.assertContains(self.client.get(self.data,{'week':self.monday.isoformat()}),addr)
        self.assertNotContains(self.client.get('/api/it/schedule/',{'week':1}),addr)
        from django.contrib.auth.models import Permission
        staff=get_user_model().objects.create_user('route-address-staff',is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_calendarslot'))
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(reverse('admin:lessons_calendarslot_change',args=[slot.pk])),addr)
        self.assertEqual(self.client.get(self.data).status_code,403)
        self.assertEqual(self.client.get(reverse('admin:lessons_calendarslot_changelist'),{'route_address__startswith':'Synthetic'}).status_code,400)
        self.client.force_login(self.admin)
        # Editing using an earlier browser payload preserves the address.
        self.assertEqual(self.request(action='edit',id=slot.pk,kind='private').status_code,200)
        slot.refresh_from_db()
        self.assertEqual(slot.route_address,addr)
        self.assertEqual(self.request(action='edit',id=slot.pk,kind='private',routeAddress='').status_code,200)
        slot.refresh_from_db()
        self.assertEqual(slot.route_address,'')
        self.assertEqual(self.request(kind='it',routeAddress=addr).status_code,400)
