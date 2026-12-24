"""Owner deletion through real Django admin views, not permission stubs."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from itdesk.models import ClientReview, Inquiry, Service
from .models import (Booking, CalendarSlot, CalendarUnit, ClientIdentity,
    ClientProfile, ClientUpdate, Direction, LoginCode, Notification, NotificationPreference,
    Review, TransferEvent, Newsletter, Subscription)
from .schedule import parse_start


@override_settings(BOOKING_NIGHT_PAUSE_ENABLED=True)
class OwnerDeletionTests(TestCase):
    def setUp(self):
        self.now = parse_start('2030-01-08 01:00')
        self.clock = patch('django.utils.timezone.now',return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.owner = get_user_model().objects.create_superuser('owner','owner@example.test','test')
        self.client.force_login(self.owner)
        self.u = get_user_model().objects.create_user('lesson:user', email='a.b+client@gmail.com')
        self.alias = get_user_model().objects.create_user('lesson:alias', email='ab@googlemail.com')
        self.identity = ClientIdentity.objects.create(email='ab@gmail.com',status='trusted')
        self.service = Service.objects.first()
        self.direction = Direction.objects.first()

    def inquiry(self, start='2030-01-08 06:00', user=None, auto=True, **kwargs):
        slot = CalendarSlot.objects.create(start=parse_start(start),duration=60,service='it',
                    open=False,auto_reserved=auto,travel_minutes=0)
        values = dict(client_identity=self.identity, email_verified=True, service=self.service,
            mode='advice', consultation_mode='online', name='TEST CLIENT',email=(user or self.u).email,
            language='en',details='test',status='confirmed',slot=slot)
        values.update(kwargs)
        return Inquiry.objects.create(**values)

    def lesson(self, start='2030-01-08 09:00', user=None, **kwargs):
        slot = CalendarSlot.objects.create(start=parse_start(start),duration=60,service='lesson')
        return Booking.objects.create(client_identity=self.identity,owner=user or self.u,slot=slot,
            direction=self.direction,learner='TEST LEARNER',**kwargs)

    def outbox(self, scope, obj, **kwargs):
        values = dict(scope=scope,reference=str(obj.pk),event='confirmed',due=self.now,
                      expected_status='confirmed',payload={})
        values.update(kwargs)
        return Notification.objects.create(**values)

    def delete(self, obj, confirm=True):
        prefix=f'admin:{obj._meta.app_label}_{obj._meta.model_name}'
        path=reverse(prefix+'_delete',args=[obj.pk])
        page=self.client.get(path)
        self.assertEqual(page.status_code,200)
        self.assertContains(page,'name="post"')
        if confirm:
            result=self.client.post(path,{'post':'yes'})
            self.assertEqual(result.status_code,302,result.content[:1000])
        return page

    def bulk(self, objs):
        model=objs[0]._meta
        url=reverse(f'admin:{model.app_label}_{model.model_name}_changelist')
        data={'action':'delete_selected','_selected_action':[o.pk for o in objs]}
        response=self.client.post(url,dict(data,index='0'))
        self.assertEqual(response.status_code,200,response.content[:1000])
        self.assertContains(response,'name="post"')
        response=self.client.post(url,dict(data,post='yes'))
        self.assertEqual(response.status_code,302,response.content[:1000])

    def test_delete_automatic_it_today_cleans_slot_review_updates_and_mail(self):
        i=self.inquiry(); slot_id=i.slot_id
        other=self.inquiry('2030-01-08 07:00',user=self.alias)
        r=ClientReview.objects.create(inquiry=i,text='test',rating=3,published=True)
        ClientUpdate.objects.create(scope='it',inquiry=i,event='reply')
        queued=self.outbox('it',i)
        sent=self.outbox('it',i,staff=True,state='accepted',first_attempt=self.now)
        in_flight=self.outbox('it',i,event='reminder',state='sending',first_attempt=self.now,payload={'private':'x'})
        unrelated=self.outbox('it',other)
        page=self.delete(i,False)
        self.assertContains(page,'TEST CLIENT')
        self.assertContains(page,'Calendar slot')
        self.assertTrue(Inquiry.objects.filter(pk=i.pk).exists())
        with patch('lessons.admin_deletion.schedule_review_snapshot') as publish:
            self.delete(i)
            publish.assert_called_once()
        self.assertFalse(Inquiry.objects.filter(pk=i.pk).exists())
        self.assertFalse(CalendarSlot.objects.filter(pk=slot_id).exists())
        self.assertFalse(CalendarUnit.objects.filter(slot_id=slot_id).exists())
        self.assertFalse(ClientReview.objects.filter(pk=r.pk).exists())
        self.assertFalse(ClientUpdate.objects.filter(inquiry_id=i.pk).exists())
        for row,state in [(queued,'skipped'),(sent,'accepted'),(in_flight,'attention'),(unrelated,'pending')]:
            row.refresh_from_db();self.assertEqual(row.state,state)
        self.assertEqual(in_flight.payload,{})
        self.assertTrue(Inquiry.objects.filter(pk=other.pk).exists())

    def test_bulk_delete_slots_cascades_and_manual_inquiry_delete_keeps_slot(self):
        i=self.inquiry()
        b=self.lesson()
        r=Review.objects.create(booking=b,text='test',rating=4,published=True)
        self.outbox('lessons',b)
        with patch('lessons.admin_deletion.schedule_review_snapshot') as publish:
            self.bulk([i.slot,b.slot])
            publish.assert_called_once()
        self.assertFalse(Inquiry.objects.filter(pk=i.pk).exists())
        self.assertFalse(Booking.objects.filter(pk=b.pk).exists())
        self.assertFalse(Review.objects.filter(pk=r.pk).exists())
        self.assertFalse(CalendarUnit.objects.exists())
        self.assertEqual(Notification.objects.get(reference=str(b.pk),scope='lessons').state,'skipped')
        manual=self.inquiry('2030-01-08 08:00',auto=False)
        slot_id=manual.slot_id
        self.delete(manual)
        self.assertTrue(CalendarSlot.objects.filter(pk=slot_id).exists())

    def test_lesson_cancel_under_24h_then_delete_keeps_open_slot(self):
        b=self.lesson('2030-01-08 06:00')
        response=self.client.post(reverse('admin:lessons_booking_change',args=[b.pk]),
                                  {'cancelled':'on','notes':'','_save':'Save'})
        self.assertEqual(response.status_code,302,response.content[:1000])
        b.refresh_from_db()
        self.assertTrue(b.cancelled)
        self.assertEqual(b.cancelled_start,b.slot.start)
        self.assertEqual(Notification.objects.filter(scope='lessons',reference=str(b.pk),event='cancelled').count(),1)
        self.assertTrue(ClientUpdate.objects.filter(booking=b,event='cancelled').exists())
        slot_id=b.slot_id
        self.delete(b)
        self.assertTrue(CalendarSlot.objects.filter(pk=slot_id,open=True).exists())
        self.assertFalse(Booking.objects.filter(slot_id=slot_id).exists())

    def test_identity_delete_resets_limits_but_not_appointments(self):
        i=self.inquiry();b=self.lesson()
        TransferEvent.objects.create(identity=self.identity,kind='it',reference=str(i.ref),
                                      previous_start=self.now,new_start=i.slot.start)
        page=self.delete(self.identity,False)
        self.assertContains(page,'существующие встречи и аккаунты не удаляются')
        self.delete(self.identity)
        i.refresh_from_db();b.refresh_from_db()
        self.assertIsNone(i.client_identity_id);self.assertIsNone(b.client_identity_id)
        self.assertFalse(TransferEvent.objects.exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.u.pk).exists())

    def test_account_delete_cleans_exact_email_both_cabinets_not_alias(self):
        i=self.inquiry(); other=self.inquiry('2030-01-08 07:00',user=self.alias)
        b=self.lesson()
        ClientProfile.objects.create(owner=self.u,name='Test')
        NotificationPreference.objects.create(email=self.u.email,scope='it')
        NotificationPreference.objects.create(email=self.alias.email,scope='it')
        LoginCode.objects.create(email=self.u.email,digest='fake',issued=self.now)
        self.outbox('it',i)
        self.outbox('lessons',b)
        page=self.delete(self.u,False)
        self.assertContains(page,'TEST CLIENT')
        self.assertContains(page,'TEST LEARNER')
        self.delete(self.u)
        self.assertFalse(get_user_model().objects.filter(pk=self.u.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.alias.pk).exists())
        self.assertFalse(Inquiry.objects.filter(pk=i.pk).exists())
        self.assertTrue(Inquiry.objects.filter(pk=other.pk).exists())
        self.assertFalse(Booking.objects.filter(pk=b.pk).exists())
        self.assertFalse(ClientProfile.objects.filter(owner_id=self.u.pk).exists())
        self.assertFalse(LoginCode.objects.filter(pk=self.u.email).exists())
        self.assertFalse(NotificationPreference.objects.filter(email=self.u.email).exists())
        self.assertTrue(NotificationPreference.objects.filter(email=self.alias.email).exists())
        self.assertTrue(ClientIdentity.objects.filter(pk=self.identity.pk).exists())
        self.assertEqual(set(Notification.objects.values_list('state',flat=True)),{'skipped'})

    def test_staff_and_client_cannot_delete_and_owner_cannot_delete_self(self):
        i=self.inquiry()
        delete_url=reverse('admin:itdesk_inquiry_delete',args=[i.pk])
        staff=get_user_model().objects.create_user('staff',is_staff=True)
        staff.user_permissions.add(*Permission.objects.filter(codename__in=['delete_inquiry','view_inquiry','change_inquiry','delete_calendarslot']))
        c=Client()
        c.force_login(staff)
        self.assertEqual(c.get(delete_url).status_code,403)
        self.assertEqual(c.post(delete_url,{'post':'yes'}).status_code,403)
        c.force_login(self.u)
        self.assertEqual(c.post(delete_url,{'post':'yes'}).status_code,302)
        own_url=reverse('admin:auth_user_delete',args=[self.owner.pk])
        self.assertEqual(self.client.post(own_url,{'post':'yes'}).status_code,403)
        self.assertTrue(Inquiry.objects.filter(pk=i.pk).exists())

    def test_review_only_removal_and_public_snapshot(self):
        i=self.inquiry(status='done')
        r=ClientReview.objects.create(inquiry=i,text='test',rating=4,published=True)
        self.outbox('it',i,event='review')
        ClientUpdate.objects.create(scope='it',inquiry=i,event='review')
        ClientUpdate.objects.create(scope='it',inquiry=i,event='reply')
        with patch('lessons.admin_deletion.schedule_review_snapshot') as publish:
            self.delete(r)
            publish.assert_called_once()
        self.assertTrue(Inquiry.objects.filter(pk=i.pk).exists())
        self.assertTrue(CalendarSlot.objects.filter(pk=i.slot_id).exists())
        self.assertEqual(Notification.objects.get(event='review').state,'skipped')
        self.assertEqual(list(ClientUpdate.objects.filter(inquiry=i).values_list('event',flat=True)),['reply'])


    def test_bulk_inquiries_including_unassigned_and_past(self):
        past=self.inquiry('2030-01-07 09:00',status='done')
        slot_id=past.slot_id
        request=Inquiry.objects.create(client_identity=self.identity,email=self.u.email,
                    name='Unassigned',mode='callback',language='en',details='test',status='new')
        other=self.inquiry('2030-01-08 07:00',user=self.alias)
        self.bulk([past,request])
        self.assertFalse(Inquiry.objects.filter(pk__in=[past.pk,request.pk]).exists())
        self.assertFalse(CalendarSlot.objects.filter(pk=slot_id).exists())
        self.assertTrue(Inquiry.objects.filter(pk=other.pk).exists())

    def test_delete_subscription_retires_only_its_pending_newsletter(self):
        sub=Subscription.objects.create(owner=self.u,subscribed=True)
        other=Subscription.objects.create(owner=self.alias,subscribed=True)
        campaign=Newsletter.objects.create(subject='News',body='Test')
        first=Notification.objects.create(scope='lessons',reference=str(campaign.pk),event='newsletter',
                                    subscription_id=sub.pk,due=self.now)
        second=Notification.objects.create(scope='lessons',reference=str(campaign.pk),event='newsletter',
                                    subscription_id=other.pk,due=self.now)
        self.delete(sub)
        first.refresh_from_db();second.refresh_from_db()
        self.assertEqual(first.state,'skipped')
        self.assertEqual(second.state,'pending')
