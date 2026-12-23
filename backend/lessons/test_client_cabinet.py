from datetime import datetime, timedelta, timezone as utc_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from lessons.test_clients import TestCase
from django.core import mail
from django.test import override_settings
from django.core.management import call_command
from itdesk.models import Inquiry, Service
from .appointment_policy import can_change_appointment
from .models import Booking, CalendarSlot, Direction, Review
from .schedule import MADRID, parse_start


class ClientCabinetTests(TestCase):
    url = '/api/lessons/cabinet/'

    def setUp(self):
        self.now = parse_start('2030-01-07 10:00')
        self.clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.user = get_user_model().objects.create(username='lesson:owner', email='a.b+client@gmail.com')
        self.other = get_user_model().objects.create(username='lesson:other', email='ab@googlemail.com')
        self.staff = get_user_model().objects.create(username='staff', email=self.user.email, is_staff=True)
        self.service = Service.objects.first()
        self.direction = Direction.objects.first()
        self.client.force_login(self.user)

    def slot(self, start, kind, minutes=60, **kwargs):
        return CalendarSlot.objects.create(start=parse_start(start), service=kind, duration=minutes, **kwargs)

    def inquiry(self, slot=None, user=None, status=None, **kwargs):
        return Inquiry.objects.create(service=self.service, name='Client',
            email=(user or self.user).email, language='en', details='Private request',
            mode='advice', consultation_mode='online', slot=slot,
            status=status or ('confirmed' if slot else 'new'), **kwargs)

    def lesson(self, start, user=None, **kwargs):
        return Booking.objects.create(slot=self.slot(start,'lesson'), owner=user or self.user,
            direction=self.direction, learner='Private learner', **kwargs)

    def item(self, record):
        return next(i for i in self.client.get('/api/it/cabinet/' if isinstance(record, Inquiry) else self.url).json()['items']
                    if i['id'] == str(getattr(record, 'ref', record.pk)))

    def test_guest_staff_and_alias_isolation_and_no_cache(self):
        it = self.inquiry()
        lesson = self.lesson('2030-01-09 12:00')
        foreign = self.inquiry(user=self.other)
        foreign_lesson = self.lesson('2030-01-10 12:00', user=self.other)
        response = self.client.get(self.url, {'lang':'de'})
        data = response.json()
        self.assertIn('no-store', response['Cache-Control'])
        self.assertTrue(data['csrf'])
        self.assertEqual(data['email'], self.user.email)
        self.assertEqual({(i['kind'],i['id']) for i in data['items']}, {('lesson',str(lesson.pk))})
        self.assertEqual(self.client.get('/api/it/cabinet/', {'lang':'de'}).json()['items'][0]['serviceTitle'], self.service.title_de)
        self.client.force_login(self.other)
        self.assertEqual({i['id'] for i in self.client.get(self.url).json()['items']}, {str(foreign_lesson.pk)})
        self.assertEqual(self.client.get('/api/it/cabinet/').json()['items'][0]['id'],str(foreign.ref))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).json()['items'], [])
        self.client.logout()
        data = self.client.get(self.url).json()
        self.assertEqual(data['email'], '')
        self.assertEqual(data['items'], [])

    def test_history_pending_preference_and_elapsed_not_claimed_complete(self):
        requested = self.inquiry(preferred='2030-01-09 11:00')
        old = self.inquiry(slot=self.slot('2030-01-06 09:00','it'))
        done = self.inquiry(slot=self.slot('2030-01-06 11:00','it'), status='done', email_verified=True)
        cancelled = self.inquiry(status='cancelled')
        lesson = self.lesson('2030-01-06 14:00')
        Review.objects.create(booking=lesson,text='Nice')
        self.assertEqual(self.item(requested)['group'],'upcoming')
        self.assertIsNone(self.item(requested)['start'])
        self.assertEqual(self.item(requested)['preferred'],'2030-01-09 11:00')
        self.assertEqual(self.item(old)['status'],'past')
        self.assertFalse(self.item(old)['canReview'])
        self.assertEqual(self.item(done)['status'],'done')
        self.assertTrue(self.item(done)['canReview'])
        self.assertIsNone(self.item(cancelled)['start'])
        self.assertEqual(self.item(lesson)['status'],'past')
        self.assertEqual(self.item(lesson)['review'],'pending')
        self.assertEqual(self.item(lesson)['group'],'history')

    def test_it_cancellation_releases_but_retains_date_at_exact_boundary(self):
        it = self.inquiry(slot=self.slot('2030-01-08 10:00','it',120,auto_reserved=True,open=False))
        before = self.item(it)
        slot_id = it.slot_id
        self.assertTrue(before['canCancel'])
        self.now += timedelta(seconds=1)
        self.assertFalse(self.item(it)['canCancel'])
        response = self.client.post(f'/api/it/cancel/{it.ref}/')
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()['code'],'changeTooLate')
        self.assertTrue(CalendarSlot.objects.filter(pk=slot_id).exists())
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.client.post(f'/api/it/cancel/{it.ref}/').status_code,200)
        after = self.item(it)
        self.assertEqual(after['group'],'history')
        self.assertEqual(after['status'],'cancelled')
        self.assertEqual((after['start'],after['end'],after['duration']), (before['start'],before['end'],before['duration']))
        self.assertFalse(CalendarSlot.objects.filter(pk=slot_id).exists())
        self.assertFalse(after['canCancel'])

    def test_admin_cancellation_of_manual_slot_keeps_history(self):
        row = self.inquiry(slot=self.slot('2030-01-09 12:00','it'))
        before = self.item(row)
        row.status = 'cancelled'
        row.save(update_fields=['status'])
        self.assertEqual(self.item(row)['start'],before['start'])
        self.assertEqual(self.item(row)['duration'],before['duration'])
        row.refresh_from_db()
        self.assertIsNone(row.slot_id)

    def test_reopened_it_inquiry_has_no_stale_cancelled_interval(self):
        row = self.inquiry(slot=self.slot('2030-01-09 12:00','it'))
        self.client.post(f'/api/it/cancel/{row.ref}/')
        row.refresh_from_db()
        self.assertIsNotNone(row.cancelled_start)
        row.status = 'new'
        row.save(update_fields=['status'])
        self.assertIsNone(self.item(row)['start'])
        self.assertTrue(self.item(row)['canCancel'])
        self.client.post(f'/api/it/cancel/{row.ref}/')
        self.assertIsNone(self.item(row)['start'])

    @override_settings(IT_CONTACT_EMAIL='staff@example.test')
    def test_cancelled_lesson_retains_time_when_admin_edits_and_reuses_slot(self):
        lesson = self.lesson('2030-01-09 12:00')
        slot = lesson.slot
        self.assertEqual(self.client.post(f'/api/lessons/bookings/{lesson.pk}/',{'action':'cancel'}).status_code,200)
        before = self.item(lesson)
        slot.start = parse_start('2030-01-10 15:00')
        slot.duration = 90
        slot.save()
        Booking.objects.create(slot=slot, owner=self.other, direction=self.direction, learner='New client')
        after = self.item(lesson)
        self.assertEqual((before['start'],before['end'],before['duration']), (after['start'],after['end'],after['duration']))
        self.assertEqual(after['status'],'cancelled')
        legacy = self.client.get('/api/lessons/session/').json()['bookings'][0]
        self.assertEqual((legacy['start'],legacy['duration']), (before['start'],before['duration']))
        call_command('send_lesson_mail')
        self.assertIn('09.01.2030 12:00',mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].to,['staff@example.test'])

    def test_existing_cancelled_lessons_are_backfilled_from_current_slot(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        old = self.lesson('2030-01-09 12:00', cancelled=True)
        active = self.lesson('2030-01-10 12:00')
        Booking.objects.filter(pk=old.pk).update(cancelled_start=None, cancelled_duration=None)
        migration = import_module('lessons.migrations.0009_booking_cancelled_snapshot')
        migration.snapshot_existing(apps, SimpleNamespace(connection=connection))
        old.refresh_from_db()
        active.refresh_from_db()
        self.assertEqual((old.cancelled_start, old.cancelled_duration), (old.slot.start, old.slot.duration))
        self.assertIsNone(active.cancelled_start)

    def test_lesson_moves_and_cancellation_share_boundary(self):
        lesson = self.lesson('2030-01-08 10:00')
        other = self.slot('2030-01-09 10:00','lesson')
        url = f'/api/lessons/bookings/{lesson.pk}/'
        self.assertTrue(self.item(lesson)['canMove'])
        self.now += timedelta(seconds=1)
        self.assertFalse(self.item(lesson)['canMove'])
        self.assertFalse(self.item(lesson)['canCancel'])
        self.assertEqual(self.client.post(url,{'action':'move','slot':other.pk}).json()['code'],'changeTooLate')
        self.assertEqual(self.client.post(url,{'action':'cancel'}).json()['code'],'changeTooLate')
        lesson.refresh_from_db()
        self.assertNotEqual(lesson.slot_id,other.pk)
        self.assertFalse(lesson.cancelled)
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.client.post(url,{'action':'move','slot':other.pk}).status_code,200)
        self.assertEqual(self.client.post(url,{'action':'cancel'}).status_code,200)
        self.assertEqual(self.item(lesson)['status'],'cancelled')

    def test_cutoff_uses_elapsed_hours_through_dst(self):
        # Spring forward: equal local clock hours are only 23 real hours apart.
        now = datetime(2030,3,30,10,tzinfo=MADRID)
        start = datetime(2030,3,31,10,tzinfo=MADRID)
        self.assertFalse(can_change_appointment(start,now))
        self.assertTrue(can_change_appointment(start+timedelta(hours=1),now))
