"""Barcelona quiet hours, all public paths and contiguous anonymous ranges."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from itdesk.models import Inquiry, Service
from .models import Booking, CalendarSlot, Notification, BookingRules, TransferEvent
from .schedule import booking_paused, parse_start, public_week, policy
from .test_clients import TestCase


@override_settings(BOOKING_NIGHT_PAUSE_ENABLED=True)
class QuietHoursTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now=parse_start('2030-01-07 23:50')
        self.clock=patch('django.utils.timezone.now',side_effect=lambda:self.now)
        self.clock.start();self.addCleanup(self.clock.stop)
        self.user=get_user_model().objects.create(username='lesson:quiet',email='quiet@example.test')
        self.client.force_login(self.user)
        self.service=Service.objects.first()
        BookingRules.objects.filter(pk=1).update(new_daily=15,new_active=15,all_new_daily=50,all_new_active=50)
        self.direction_id=1
        from .models import Direction
        self.direction_id=Direction.objects.filter(visible=True).first().pk

    def it(self,date,**extra):
        payload={'service':self.service.pk,'mode':'advice','consultation_mode':'online','name':'Synthetic Client',
            'email':self.user.email,'details':'Synthetic question','language':'en','preferred':date,'request_key':str(uuid4())}|extra
        return self.client.post('/api/it/request-v4/',payload),payload

    def test_boundaries_bookings_moves_callback_and_existing_cancellation(self):
        original,payload=self.it('2030-01-08 06:00')
        self.assertEqual(original.status_code,201,original.content)
        future,_=self.it('2030-01-11 13:00')
        self.assertEqual(future.status_code,201,future.content)
        inquiry=Inquiry.objects.get(ref=future.json()['reference'])
        lesson_slot=CalendarSlot.objects.create(start=parse_start('2030-01-09 10:00'),duration=60,service='lesson')
        lesson_post={'direction':self.direction_id,'slot':lesson_slot.pk,'learner':'Synthetic'}
        before=Notification.objects.count()
        for when in ('2030-01-08 00:00','2030-01-08 01:08','2030-01-08 05:59'):
            self.now=parse_start(when)
            r,_=self.it('2030-01-12 08:00')
            self.assertEqual((r.status_code,r.json()['code']),(409,'bookingPaused'))
            for version in ('request','request-v2','request-v3','request-v4'):
                r=self.client.post('/api/it/'+version+'/',dict(payload,mode='callback',request_key=str(uuid4())))
                self.assertEqual((r.status_code,r.json()['code']),(409,'bookingPaused'))
            self.assertEqual(self.client.post('/api/lessons/bookings/',lesson_post).json()['code'],'bookingPaused')
            move=self.client.post('/api/it/move/'+str(inquiry.ref)+'/',{'preferred':'2030-01-12 13:00','expectedStart':inquiry.slot.start.isoformat(),'expectedDuration':inquiry.slot.duration})
            self.assertEqual(move.json()['code'],'bookingPaused')
            self.assertEqual(self.client.post('/api/it/request-v4/',payload).status_code,200) # idempotent retry, not a NEW booking
            availability=self.client.get('/api/it/availability/',{'month':'2030-01','mode':'advice','consultation_mode':'online'}).json()
            self.assertTrue(availability['bookingPaused']);self.assertFalse(any(availability['days'].values()))
            weekly=self.client.get('/api/it/schedule/').json()
            self.assertEqual(weekly['scheduleRevision'],2)
            self.assertTrue(weekly['bookingPaused']);self.assertFalse(any(d['starts'] for d in weekly['days']))
            self.assertFalse(self.client.get('/api/lessons/').json()['slots'])
        self.assertEqual(Notification.objects.count(),before);self.assertEqual(Inquiry.objects.count(),2)
        self.assertFalse(TransferEvent.objects.exists());self.assertFalse(Booking.objects.exists())
        self.assertEqual(self.client.post('/api/it/cancel/'+str(inquiry.ref)+'/',{}).status_code,200)
        self.now=parse_start('2030-01-08 06:00')
        denied,_=self.it('2030-01-08 08:45');self.assertEqual(denied.status_code,409)
        allowed,_=self.it('2030-01-08 09:00');self.assertEqual(allowed.status_code,201,allowed.content)
        self.assertFalse(self.client.get('/api/it/schedule/').json()['bookingPaused'])
        self.assertEqual(self.client.post('/api/lessons/bookings/',lesson_post).status_code,201)

    def test_lesson_lead_and_night_move_and_dst(self):
        self.now=parse_start('2030-01-08 06:00')
        early=CalendarSlot.objects.create(start=parse_start('2030-01-08 08:45'),duration=15,service='lesson')
        exact=CalendarSlot.objects.create(start=parse_start('2030-01-08 09:00'),duration=60,service='lesson')
        available=self.client.get('/api/lessons/').json()['slots']
        self.assertNotIn(early.pk,[s['id'] for s in available]);self.assertIn(exact.pk,[s['id'] for s in available])
        later=CalendarSlot.objects.create(start=parse_start('2030-01-10 09:00'),duration=60,service='lesson')
        target=CalendarSlot.objects.create(start=parse_start('2030-01-11 09:00'),duration=60,service='lesson')
        self.assertEqual(self.client.post('/api/lessons/bookings/',{'direction':self.direction_id,'slot':later.pk,'learner':'Synthetic'}).status_code,201)
        b=Booking.objects.get(slot=later)
        self.now=parse_start('2030-01-09 01:00')
        self.assertEqual(self.client.post('/api/lessons/bookings/'+str(b.pk)+'/',{'action':'move','slot':target.pk}).json()['code'],'bookingPaused')
        self.assertEqual(self.client.post('/api/lessons/bookings/'+str(b.pk)+'/',{'action':'cancel'}).status_code,200)
        for date in ('2030-01-08','2030-07-08'):
            self.assertTrue(booking_paused(parse_start(date+' 00:00')))
            self.assertTrue(booking_paused(parse_start(date+' 05:59')))
            self.assertFalse(booking_paused(parse_start(date+' 06:00')))
            self.assertFalse(booking_paused(parse_start(date+' 23:59')))

    def test_touching_boundaries_and_shared_transit_do_not_create_free_start(self):
        self.now=parse_start('2030-01-07 10:00')
        for start,duration,travel in [('06:00',90,0),('07:30',90,0),('12:00',60,60),('14:00',60,60)]:
            CalendarSlot.objects.create(start=parse_start('2030-01-08 '+start),duration=duration,service='blocked',travel_minutes=travel)
        day=public_week(0,policy())['days'][1]
        self.assertEqual(day['busy'],[[360,450],[450,540],[660,840],[840,960]])
        self.assertFalse(any(360<=start<540 for start in day['starts']))
        # A client appointment always keeps 15 free minutes after any event.
        self.assertNotIn(540,day['starts'])
        self.assertIn(570,day['starts'])


    def test_calendar_repeated_union_and_visible_boundary(self):
        # 50 deterministic combinations of duration and asymmetric travel:
        # occupied minutes must be identical to the true union; when two
        # records share travel, show exactly one visible division.
        import random
        rng = random.Random(42)
        self.now=parse_start('2030-01-07 10:00')
        for case in range(50):
            with self.subTest(case=case):
                first=480
                duration=rng.choice([30,60,90,120])
                out=rng.choice([0,30,60,90,120])
                inbound=rng.choice([0,30,60,90,120])
                gap=max(out,inbound)+rng.choice([0,0,15,30])
                second=first+duration+gap
                a=CalendarSlot.objects.create(start=parse_start('2030-01-08 08:00'),duration=duration,
                        travel_minutes=0,travel_after_minutes=out,service='blocked')
                b=CalendarSlot.objects.create(start=parse_start(f'2030-01-08 {second//60:02d}:{second%60:02d}'),
                        duration=60,travel_minutes=0,travel_before_minutes=inbound,service='blocked')
                day=public_week(0,policy())['days'][1]
                expected=set(range(first,first+duration+out)) | set(range(second-inbound,second+60))
                actual=set()
                for lo,hi in day['busy']:
                    self.assertFalse(actual.intersection(range(lo,hi)))
                    actual.update(range(lo,hi))
                self.assertEqual(actual,expected)
                self.assertEqual(len(day['busy']),2)
                for start in day['starts']:
                    self.assertFalse(expected.intersection(range(start,start+60)))
                CalendarSlot.objects.filter(pk__in=[a.pk,b.pk]).delete()
