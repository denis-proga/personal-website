from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from lessons.test_clients import Client, TestCase
from django.utils import timezone
from itdesk.models import Inquiry, Service
from .models import Booking, BookingRules, BrowserActivity, CalendarSlot, ClientIdentity, Direction
from .schedule import MADRID, parse_start


class BookingProtectionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = datetime(2030, 1, 7, 9, tzinfo=MADRID)
        clock = patch('django.utils.timezone.now', side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.fields = dict(service=Service.objects.get(order=0).pk, mode='advice', consultation_mode='online',
                           name='Test', email='forged@example.test', details='Test', language='en',
                           preferred='2030-01-08 10:00')
        self.slot = CalendarSlot.objects.create(start=parse_start('2030-01-08 12:00'),
                                                service='lesson', duration=60)
        self.direction = Direction.objects.first()

    def login(self, email, client=None):
        client = client or self.client
        user, _ = get_user_model().objects.get_or_create(username='lesson:'+email, defaults={'email':email})
        client.force_login(user)

    def send(self, **changes):
        return self.client.post('/api/it/request-v4/', dict(self.fields, request_key=uuid4(), **changes))

    def lesson(self):
        return self.client.post('/api/lessons/bookings/', dict(learner='Test', direction=self.direction.pk, slot=self.slot.pk))

    def assert_code(self, response, code):
        self.assertEqual(response.json().get('code'), code, response.content)

    def test_guest_all_versions_are_protected(self):
        for suffix in ('','-v2','-v3','-v4'):
            response=self.client.post('/api/it/request'+suffix+'/', self.fields)
            self.assertEqual(response.status_code,401)
            self.assert_code(response,'bookingAuth')
        self.assertEqual(Inquiry.objects.count(),0)
        self.assertEqual(CalendarSlot.objects.count(),1)

    def test_alias_shared_daily_and_active_limits_and_cancellation(self):
        self.login('a.b+it@gmail.com')
        resp=self.send(preferred='2030-01-09 10:00')
        self.assertEqual(resp.status_code,201,resp.content)
        inquiry=Inquiry.objects.get()
        self.assertEqual(inquiry.email,'a.b+it@gmail.com')
        self.assertTrue(inquiry.email_verified)
        self.login('ab@googlemail.com')
        self.assert_code(self.lesson(),'bookingDaily')
        self.assertEqual(self.client.get('/api/it/mine/').json()['items'],[])
        self.now+=timedelta(days=1)
        self.assert_code(self.lesson(),'bookingActive')
        self.login('a.b+it@gmail.com')
        self.assertEqual(self.client.post(f'/api/it/cancel/{inquiry.ref}/').status_code,200)
        self.assertEqual(self.lesson().status_code,201)
        self.assertEqual(Booking.objects.count(),1)
        self.assert_code(self.send(preferred='2030-01-09 10:00'),'bookingDaily')
        self.assertEqual(ClientIdentity.objects.count(),1)

    def test_same_idempotency_key_does_not_consume_quota(self):
        self.login('client@example.test')
        fields=dict(self.fields,request_key=uuid4())
        first=self.client.post('/api/it/request-v4/',fields)
        repeated=self.client.post('/api/it/request-v4/',fields)
        self.assertEqual(first.status_code,201)
        self.assertEqual(repeated.status_code,200)
        self.assertEqual(first.json(),repeated.json())
        self.assertEqual(Inquiry.objects.count(),1)

    def test_browser_review_never_reserves_and_can_be_approved(self):
        self.login('one@example.test')
        self.assertEqual(self.send().status_code,201)
        self.client.post('/api/lessons/logout/')
        self.login('two@example.test')
        self.assertEqual(self.send(preferred='2030-01-08 14:00').status_code,201)
        self.client.post('/api/lessons/logout/')
        self.login('three@example.test')
        self.assert_code(self.send(preferred='2030-01-08 16:00'),'bookingReview')
        self.assertEqual(Inquiry.objects.count(),2)
        self.assertFalse(CalendarSlot.objects.filter(start=parse_start('2030-01-08 16:00')).exists())
        identity=ClientIdentity.objects.get(email='three@example.test')
        self.assertTrue(identity.review_required)
        # New browser does not evade the account-level review.
        self.client.cookies.pop('dc_booking_browser',None)
        self.assert_code(self.lesson(),'bookingReview')
        identity.review_required=False
        identity.review_approved_until=self.now+timedelta(days=1)
        identity.save()
        self.assertEqual(self.lesson().status_code,201)
        self.assertEqual(Booking.objects.count(),1)
        self.assertTrue(BrowserActivity.objects.exists())

    def test_trust_manual_limits_and_block(self):
        self.login('trusted@example.test')
        self.assertEqual(self.send().status_code,201)
        inquiry=Inquiry.objects.get()
        inquiry.status='done'
        inquiry.save()
        identity=ClientIdentity.objects.get()
        self.assertEqual(identity.status,'trusted')
        self.assertEqual(self.lesson().status_code,201)
        self.assert_code(self.send(preferred='2030-01-08 15:00'),'bookingDaily')
        identity.daily_override=3
        identity.active_override=1
        identity.save()
        self.assert_code(self.send(preferred='2030-01-08 15:00'),'bookingActive')
        identity.active_override=2
        identity.save()
        self.assertEqual(self.send(preferred='2030-01-08 15:00').status_code,201)
        identity.status='blocked'
        identity.save()
        self.assert_code(self.send(preferred='2030-01-08 17:00'),'bookingBlocked')
        self.assertEqual(CalendarSlot.objects.count(),3)

    def test_cancellation_same_day_does_not_reset_daily_quota(self):
        self.login('client@example.test')
        self.assertEqual(self.send().status_code,201)
        row=Inquiry.objects.get()
        self.assertEqual(self.client.post(f'/api/it/cancel/{row.ref}/').status_code,200)
        self.assert_code(self.lesson(),'bookingDaily')
        self.assertFalse(CalendarSlot.objects.filter(auto_reserved=True).exists())

    def test_global_capacity_across_unrelated_browsers(self):
        BookingRules.objects.filter(pk=1).update(all_new_active=1)
        self.login('first@example.test')
        self.assertEqual(self.send().status_code,201)
        first = self.client
        self.client = Client()
        self.login('unrelated@example.test')
        self.assert_code(self.send(preferred='2030-01-08 16:00'),'bookingReview')
        self.assertEqual(ClientIdentity.objects.get(email='unrelated@example.test').review_reason,'capacity')
        self.assertEqual(Inquiry.objects.count(),1)
        self.assertEqual(BrowserActivity.objects.count(),2)
        self.client = first

    def test_staff_can_configure_and_approve_without_making_reservation(self):
        admin = Client()
        staff = get_user_model().objects.create_superuser('booking-admin','admin@example.test','test')
        admin.force_login(staff)
        self.login('review@example.test')
        BookingRules.objects.filter(pk=1).update(all_new_daily=0)
        self.assert_code(self.send(),'bookingReview')
        identity = ClientIdentity.objects.get(email='review@example.test')
        rules_url = '/admin/lessons/bookingrules/1/change/'
        self.assertEqual(admin.get(rules_url).status_code,200)
        list_url = '/admin/lessons/clientidentity/'
        self.assertContains(admin.get(list_url),'review@example.test')
        response = admin.post(list_url,{'action':'approve_review','_selected_action':str(identity.pk)})
        self.assertEqual(response.status_code,302)
        identity.refresh_from_db()
        self.assertFalse(identity.review_required)
        self.assertEqual(identity.status,'new')
        self.assertEqual(Inquiry.objects.count(),0)
        self.assertEqual(self.send().status_code,201)
        self.assertEqual(Inquiry.objects.count(),1)
        self.assertEqual(self.client.get(list_url).status_code,302)
