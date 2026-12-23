from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from lessons.test_clients import Client, TestCase

from lessons.models import Booking, BookingRules, CalendarSlot, CalendarUnit, ClientIdentity, Direction, TransferEvent
from lessons.schedule import parse_start
from .models import Inquiry, Service
from lessons.models import Notification


class RescheduleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = parse_start('2030-01-07 10:00')
        clock = patch('django.utils.timezone.now',side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.user = get_user_model().objects.create(username='lesson:owner',email='a.b+test@gmail.com')
        self.other = get_user_model().objects.create(username='lesson:other',email='ab@googlemail.com')
        self.client.force_login(self.user)
        self.service = Service.objects.first()

    def booking(self,start='2030-01-09 10:00',mode='remote',duration=120,**kwargs):
        slot = CalendarSlot.objects.create(start=parse_start(start),duration=duration,service='it',
            open=False,auto_reserved=True,**kwargs)
        return Inquiry.objects.create(service=self.service,name='Private',email=self.user.email,
            mode=mode,language='en',details='Private task',status='confirmed',slot=slot,
            preferred=start,email_verified=True)

    def payload(self, inquiry, target):
        return {'preferred':target,'expectedStart':inquiry.slot.start.isoformat(),'expectedDuration':inquiry.slot.duration}

    def move(self, inquiry, target, **extra):
        return self.client.post(f'/api/it/move/{inquiry.ref}/',self.payload(inquiry,target)|extra)

    def availability(self,inquiry,client=None):
        return (client or self.client).get(f'/api/it/move/{inquiry.ref}/availability/',{'month':'2030-01'})

    def test_extended_duration_independent_travel_atomic_success_and_repeat(self):
        i=self.booking(mode='visit',duration=180,travel_minutes=60,travel_before_minutes=90,travel_after_minutes=30)
        slot=i.slot
        CalendarSlot.objects.create(start=parse_start('2030-01-10 15:00'),duration=60,service='blocked',open=False)
        response=self.availability(i)
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response['Cache-Control'])
        data=response.json()
        self.assertEqual(data['duration'],180)
        self.assertEqual(data['travel'],[90,30])
        self.assertNotIn('12:00',data['days']['2030-01-10'])
        self.assertIn('09:00',data['days']['2030-01-10'])
        self.assertNotIn('10:00',data['days']['2030-01-09'])
        before=slot.start
        self.assertEqual(self.move(i,'2030-01-10 12:00').json()['code'],'moveTimeUnavailable')
        old=self.payload(i,'2030-01-10 09:00')
        self.assertEqual(self.move(i,'2030-01-10 09:00').status_code,200)
        i.refresh_from_db()
        self.assertEqual(i.slot_id,slot.pk)
        self.assertEqual(i.preferred,'2030-01-10 09:00')
        self.assertEqual(i.slot.duration,180)
        self.assertEqual(i.slot.travel_pair,(90,30))
        self.assertEqual(i.slot.units.count(),12)
        self.assertFalse(CalendarUnit.objects.filter(instant=before).exists())
        self.assertEqual(TransferEvent.objects.count(),1)
        self.assertEqual(Inquiry.objects.count(),1)
        self.assertEqual(set(Notification.objects.filter(scope='it',reference=str(i.pk),event='rescheduled',state='pending').values_list('staff',flat=True)),{False,True})
        self.assertEqual(Notification.objects.filter(scope='it',reference=str(i.pk),event='rescheduled',state='pending').count(),2)
        # Replayed success cannot take quota or allocate a duplicate slot.
        self.assertEqual(self.client.post(f'/api/it/move/{i.ref}/',old).status_code,200)
        self.assertEqual(TransferEvent.objects.count(),1)
        # Stale confirm and cancellation must not touch the relocated slot.
        old['preferred']='2030-01-11 10:00'
        self.assertEqual(self.client.post(f'/api/it/move/{i.ref}/',old).json()['code'],'appointmentChanged')
        self.assertEqual(self.client.post(f'/api/it/cancel/{i.ref}/',old).json()['code'],'appointmentChanged')

    def test_guest_other_alias_staff_and_csrf(self):
        i=self.booking()
        url=f'/api/it/move/{i.ref}/'
        self.assertEqual(self.availability(i,Client()).status_code,401)
        self.assertEqual(Client().post(url,self.payload(i,'2030-01-10 10:00')).status_code,401)
        c=Client(enforce_csrf_checks=True);c.force_login(self.other)
        token=c.get('/api/it/cabinet/').json()['csrf']
        self.assertEqual(self.availability(i,c).status_code,404)
        self.assertEqual(c.post(url,self.payload(i,'2030-01-10 10:00'),HTTP_X_CSRFTOKEN=token).status_code,404)
        staff=get_user_model().objects.create(username='staff',email=self.user.email,is_staff=True)
        c.force_login(staff)
        self.assertEqual(self.availability(i,c).status_code,401)
        c.force_login(self.user)
        self.assertEqual(c.post(url,self.payload(i,'2030-01-10 10:00')).status_code,403)
        self.assertEqual(TransferEvent.objects.count(),0)
        self.assertEqual(i.slot.start,CalendarSlot.objects.get(pk=i.slot_id).start)

    def test_exact_cutoff_destination_lead_hours_and_stale_duration(self):
        i=self.booking(start='2030-01-08 10:00')
        self.now+=timedelta(seconds=1)
        self.assertEqual(self.availability(i).json()['code'],'changeTooLate')
        self.assertEqual(self.move(i,'2030-01-10 10:00').json()['code'],'changeTooLate')
        self.now-=timedelta(seconds=1)
        self.assertEqual(self.move(i,'2030-01-07 12:45').json()['code'],'moveTimeUnavailable')
        self.assertEqual(self.move(i,'2030-01-09 23:00').json()['code'],'moveTimeUnavailable')
        self.assertEqual(self.move(i,'2030-01-09 10:00',expectedDuration=60).json()['code'],'appointmentChanged')
        self.assertEqual(self.move(i,'2030-01-07 13:00').status_code,200)

    def test_move_limit_separate_from_booking_and_cross_service_and_admin_override(self):
        i=self.booking()
        rules=BookingRules.objects.get()
        rules.new_moves=1;rules.save()
        self.assertEqual(self.move(i,'2030-01-10 10:00').status_code,200)
        i.refresh_from_db()
        self.assertEqual(self.move(i,'2030-01-11 10:00').json()['code'],'bookingMoves')
        self.client.force_login(self.other)
        first=CalendarSlot.objects.create(start=parse_start('2030-01-12 10:00'),service='lesson',duration=60)
        second=CalendarSlot.objects.create(start=parse_start('2030-01-13 10:00'),service='lesson',duration=60)
        b=Booking.objects.create(owner=self.other,direction=Direction.objects.first(),slot=first,learner='Synthetic')
        url=f'/api/lessons/bookings/{b.pk}/'
        self.assertEqual(self.client.post(url,{'action':'move','slot':second.pk}).json()['code'],'bookingMoves')
        identity=ClientIdentity.objects.get(email='ab@gmail.com')
        identity.move_override=2;identity.save()
        self.assertEqual(self.client.post(url,{'action':'move','slot':second.pk}).status_code,200)
        identity.status='blocked';identity.save()
        self.client.force_login(self.user)
        self.assertEqual(self.move(i,'2030-01-11 10:00').json()['code'],'bookingBlocked')
        self.assertEqual(TransferEvent.objects.count(),2)
        self.assertEqual(Inquiry.objects.count(),1)

    def test_db_failure_rolls_back_old_slot_and_notification(self):
        i=self.booking()
        old=i.slot.start
        ticks=list(i.slot.units.values_list('instant',flat=True))
        with patch.object(CalendarUnit.objects,'bulk_create',side_effect=IntegrityError('synthetic')):
            response=self.move(i,'2030-01-10 10:00')
        self.assertEqual(response.json()['code'],'moveTimeUnavailable')
        i.refresh_from_db()
        self.assertEqual(i.slot.start,old)
        self.assertEqual(list(i.slot.units.values_list('instant',flat=True)),ticks)
        self.assertFalse(TransferEvent.objects.exists())
        self.assertFalse(Notification.objects.exists())
