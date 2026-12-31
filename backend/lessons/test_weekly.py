"""Weekly lessons of trusted clients, on the shared calendar."""
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from itdesk import routing
from . import weekly
from .models import Booking, BookingRules, CalendarSlot, ClientIdentity, ClientUpdate, Direction, Notification, WeeklySeries
from .schedule import MADRID, parse_start
from .test_lesson_booking import ADDRESS, LessonCase, person


def local(booking):
    return f'{timezone.localtime(booking.slot.start, MADRID):%Y-%m-%d %H:%M}'


class WeeklyTests(LessonCase):
    def trust(self, status='trusted'):
        ClientIdentity.objects.update_or_create(email='client@example.test', defaults={'status': status})

    def begin(self, booking, status=200, **kw):
        booking.slot.refresh_from_db()
        with self.commit():
            result = self.client.post(f'/api/lessons/weekly/start/{booking.pk}/',
                {'expectedStart': booking.slot.start.isoformat(), 'expectedDuration': booking.slot.duration} | kw)
        self.assertEqual(result.status_code, status, result.content)
        return WeeklySeries.objects.filter(lessons=booking).first()

    def dates(self, series):
        return [local(b) for b in series.lessons.filter(cancelled=False).select_related('slot').order_by('slot__start')]

    def series(self, *args, **kw):
        self.trust()
        return self.begin(self.book(*args, **kw))

    def cabinet(self):
        return self.client.get('/api/lessons/cabinet/').json()

    def test_four_dates_ahead_with_the_same_people(self):
        s = self.series(people=[person('Макс', 9, 'A2')])
        self.assertEqual(self.dates(s), [f'2030-01-{d} 17:00' for d in ('09', '16', '23', '30')])
        copies = s.lessons.filter(weekly=True)
        self.assertEqual(copies.count(), 3)
        for b in copies:
            self.assertEqual((b.participants, b.phone, b.contact_name, b.slot.duration, b.request_key),
                             ([person('Макс', 9, 'A2')], '+34 612 345 678', 'Ольга', 90, None))
        # The owner gets one mail about the series, the client no mail per copy.
        self.assertEqual(Notification.objects.filter(event='weekly', staff=True).count(), 1)
        rows = Notification.objects.filter(reference__in=[str(b.pk) for b in copies])
        self.assertEqual(set(rows.values_list('event', 'staff')), {('reminder', False)})
        self.assertEqual(ClientUpdate.objects.filter(booking__in=copies, event='confirmed').count(), 3)

    def test_one_new_week_after_each_lesson(self):
        s = self.series()
        weekly.extend_due(); weekly.extend_due()
        self.assertEqual(len(self.dates(s)), 4)
        self.now = parse_start('2030-01-09 23:00')
        weekly.extend_due()
        self.assertEqual(len(self.dates(s)), 4)
        self.now = parse_start('2030-01-10 09:00')
        weekly.extend_due(); weekly.extend_due()
        self.assertEqual(self.dates(s)[-1], '2030-02-06 17:00')
        self.assertEqual(len(self.dates(s)), 5)
        # A long pause of the server never books the past.
        self.now = parse_start('2030-04-01 09:00')
        weekly.extend_due()
        self.assertEqual(self.dates(s)[-4:], ['2030-04-03 17:00', '2030-04-10 17:00', '2030-04-17 17:00', '2030-04-24 17:00'])

    def test_barcelona_time_survives_the_clock_change(self):
        self.now = parse_start('2030-03-18 10:00'); self.client.force_login(self.user)
        s = self.series(day='2030-03-20')
        self.assertEqual({d[-5:] for d in self.dates(s)}, {'17:00'})
        self.assertEqual(self.dates(s)[2][:10], '2030-04-03')

    def test_busy_week_is_skipped_once_and_shown(self):
        slot = CalendarSlot.objects.create(start=parse_start('2030-01-16 18:00'), duration=60, service='blocked', category='private', open=False)
        s = self.series()
        self.assertEqual([d[8:10] for d in self.dates(s)], ['09', '23', '30'])
        self.assertEqual(self.cabinet()['series'][0]['skipped'], ['2030-01-16'])
        slot.delete(); weekly.extend_due()
        self.assertEqual(len(self.dates(s)), 3)
        self.now = parse_start('2030-01-17 09:00')
        self.assertEqual(self.cabinet()['series'][0]['skipped'], [])

    def test_cancelled_deleted_and_moved_lessons_are_not_booked_again(self):
        s = self.series()
        second, third, fourth = s.lessons.filter(weekly=True).select_related('slot').order_by('slot__start')
        with self.commit():
            self.assertEqual(self.client.post(f'/api/lessons/bookings/{second.pk}/', {'action': 'cancel'}).status_code, 200)
            third.delete()
            self.assertEqual(self.client.post(f'/api/lessons/move/{fourth.pk}/', dict(preferred='2030-01-31 11:00',
                expectedStart=fourth.slot.start.isoformat(), expectedDuration=90)).status_code, 200)
        weekly.extend_due()
        self.assertEqual(self.dates(s), ['2030-01-09 17:00', '2030-01-31 11:00'])
        self.assertTrue(WeeklySeries.objects.get().active)
        self.now = parse_start('2030-01-10 09:00'); weekly.extend_due()
        self.assertEqual(self.dates(s)[-1], '2030-02-06 17:00')

    def test_only_trusted_clients(self):
        b = self.book()
        for status in ('new', 'blocked'):
            self.trust(status)
            self.begin(b, 403)
        self.assertFalse(self.cabinet()['weeklyAllowed'])
        self.assertFalse(WeeklySeries.objects.exists())

    def test_client_stops_and_starts_again(self):
        s = self.series()
        with self.commit():
            self.assertEqual(self.client.post(f'/api/lessons/weekly/stop/{s.pk}/').status_code, 200)
            self.client.post(f'/api/lessons/weekly/stop/{s.pk}/')
        self.assertEqual(Notification.objects.filter(event='weeklyEnd').count(), 1)
        self.assertEqual(len(self.dates(s)), 4)
        self.now = parse_start('2030-01-17 09:00'); weekly.extend_due()
        self.assertEqual(len(self.dates(s)), 4)
        s.refresh_from_db(); self.assertEqual((s.active, s.stop_reason), (False, 'client'))
        again = self.begin(s.lessons.select_related('slot').order_by('slot__start')[2])
        self.assertEqual(again.pk, s.pk)
        self.assertEqual([d[5:10] for d in self.dates(s)], ['01-09', '01-16', '01-23', '01-30', '02-06', '02-13'])

    def test_blocking_stops_at_once_and_the_owner_may_free_the_time(self):
        s = self.series()
        self.client.force_login(self.admin)
        identity = ClientIdentity.objects.get(email='client@example.test')
        self.client.post(reverse('admin:lessons_clientidentity_changelist'), {'action': 'block_clients', '_selected_action': [identity.pk]})
        s.refresh_from_db(); self.assertEqual((s.active, s.stop_reason), (False, 'owner'))
        self.assertEqual(len(self.dates(s)), 4)
        page = self.client.get(reverse('admin:lessons_weeklyseries_change', args=[s.pk]))
        self.assertContains(page, '16.01 17:00')
        with self.commit():
            self.client.post(reverse('admin:lessons_weeklyseries_changelist'), {'action': 'cancel_series', '_selected_action': [s.pk]})
        self.assertEqual(self.dates(s), [])
        self.assertFalse(CalendarSlot.objects.exists())

    def test_lost_trust_or_hidden_pair_ends_the_series_without_admin_action(self):
        s = self.series()
        self.trust('new')
        self.now = parse_start('2030-01-10 09:00'); weekly.extend_due()
        s.refresh_from_db(); self.assertFalse(s.active); self.assertEqual(len(self.dates(s)), 4)
        self.trust(); s = self.begin(s.lessons.select_related('slot').order_by('slot__start')[1])
        Direction.objects.update(visible=False)
        self.now = parse_start('2030-01-24 09:00'); weekly.extend_due()
        s.refresh_from_db(); self.assertFalse(s.active)

    def test_series_counts_as_one_active_appointment(self):
        BookingRules.objects.filter(pk=1).update(trusted_daily=2, trusted_active=2)
        self.series()
        self.book('10:00', day='2030-01-10')
        self.assertEqual(self.post('10:00', day='2030-01-11').json()['code'], 'bookingDaily')
        self.now = parse_start('2030-01-08 10:00')
        self.assertEqual(self.post('10:00', day='2030-01-11').json()['code'], 'bookingActive')

    def test_private_and_exact(self):
        self.trust(); b = self.book()
        self.begin(b, 409, expectedStart='2030-01-09T10:00:00Z')
        s = self.begin(b)
        self.begin(b); self.assertEqual(WeeklySeries.objects.count(), 1); self.assertEqual(len(self.dates(s)), 4)
        other = type(self.user).objects.create_user('lesson:other', email='other@example.test')
        self.client.force_login(other)
        self.begin(b, 409)
        self.assertEqual(self.client.post(f'/api/lessons/weekly/stop/{s.pk}/').status_code, 404)
        self.assertEqual(self.cabinet()['series'], [])
        self.client.logout()
        self.assertEqual(self.client.post(f'/api/lessons/weekly/stop/{s.pk}/').status_code, 401)

    def test_night_pause_delays_but_never_skips(self):
        s = self.series()
        with override_settings(BOOKING_NIGHT_PAUSE_ENABLED=True):
            self.now = parse_start('2030-01-10 03:00'); weekly.extend_due()
            self.assertEqual(len(self.dates(s)), 4)
            self.now = parse_start('2030-01-10 08:00'); weekly.extend_due()
        self.assertEqual(self.dates(s)[-1], '2030-02-06 17:00')

    def test_home_lessons_keep_travel_time(self):
        s = self.series(consultation_mode='home', **ADDRESS)
        self.assertEqual(len(self.dates(s)), 4)
        self.assertEqual({b.slot.travel_pair for b in s.lessons.select_related('slot')}, {(60, 60)})
        self.assertEqual({b.city for b in s.lessons.all()}, {'Ciudad Tres'})

    def test_far_week_is_skipped_and_a_changed_calendar_is_retried(self):
        self.trust(); b = self.book(consultation_mode='home', **ADDRESS)
        plan = routing.Plan(45, 45, 'computed', True, True)
        with patch('lessons.weekly.routing.capture', return_value=object()), \
             patch('lessons.weekly.book_fits', return_value=True), \
             patch('lessons.weekly.rerouting.book_neighbors'), patch('lessons.weekly.rerouting.home_reserves', return_value={}), \
             patch('lessons.weekly.routing.calculate', side_effect=[plan, routing.TooFar(), plan]):
            s = self.begin(b)
        self.assertEqual([d[8:10] for d in self.dates(s)], ['09', '16', '30'])
        WeeklySeries.objects.update(next_day='2030-02-06')
        self.now = parse_start('2030-01-10 09:00')
        with patch('lessons.weekly.routing.capture', side_effect=[object(), object()]), \
             patch('lessons.weekly.routing.calculate', return_value=plan):
            weekly.extend_due()
        self.assertEqual(str(WeeklySeries.objects.get().next_day), '2030-02-06')

    def test_the_mail_job_extends_even_without_mail(self):
        s = self.series(); self.now = parse_start('2030-01-10 09:00')
        with override_settings(MAIL_JOB_TOKEN='x' * 40):
            self.client.post('/api/internal/mail-dispatch/', data='', content_type='text/plain', headers={'authorization': 'Bearer ' + 'x' * 40})
        self.assertEqual(len(self.dates(s)), 5)
