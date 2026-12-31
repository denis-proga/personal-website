"""Integration and adversarial regression tests; never use live mail or DB."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import requests
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection, transaction
from django.test import Client as RawClient, override_settings
from django.urls import reverse
from django.utils import timezone
from itdesk.models import Inquiry, Service, ClientReview
from .models import (Booking, BookingRules, CalendarSlot, Direction, ClientProfile, LessonClientProfile,
    Notification, NotificationPolicy, NotificationPreference, ClientUpdate, Newsletter, NewsletterReceipt, Subscription, Review, MailNotice)
from .notifications import queue_event, queue_newsletter, claim, process_one, run_queue, RETRY_WINDOW, refresh_reminder_times
from .mail_transport import DeliveryError, send_payload
from .mail_templates import COPY, time_label
from .schedule import parse_start, policy
from .test_clients import Client, TestCase


TOKEN='synthetic-test-secret-'+'a'*32


@override_settings(IT_CONTACT_EMAIL='denis@example.test', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class NotificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now=parse_start('2030-01-07 10:00')
        self.clock=patch('django.utils.timezone.now',side_effect=lambda:self.now)
        self.clock.start();self.addCleanup(self.clock.stop)
        self.user=get_user_model().objects.create(username='lesson:notify',email='client@example.test')
        self.other=get_user_model().objects.create(username='lesson:notify-other',email='other@example.test')
        self.client.force_login(self.user)
        self.service=Service.objects.first()
        self.direction=Direction.objects.get(source='de', target='es')
        BookingRules.objects.filter(pk=1).update(new_daily=20,new_active=20,all_new_daily=50,all_new_active=50)
        self.admin=get_user_model().objects.create_superuser(username='mail-admin',email='staff@example.test',password='not-used')
        self.admin_client=RawClient();self.admin_client.force_login(self.admin)

    def advance(self, value):
        self.now=parse_start(value) if isinstance(value,str) else self.now+value

    def it(self,start='2030-01-09 16:00',**extra):
        payload={'service':self.service.pk,'mode':'remote','name':'PRIVATE NAME','email':'untrusted@example.test',
            'details':'PRIVATE TASK <script>','language':'es','preferred':start,'request_key':str(uuid4())}|extra
        response=self.client.post('/api/it/request-v4/',payload)
        self.assertEqual(response.status_code,201,response.content)
        return Inquiry.objects.get(ref=response.json()['reference']),payload

    def lesson(self,start='2030-01-10 11:00',lang='de'):
        slot=CalendarSlot.objects.create(start=parse_start(start),duration=60,service='lesson')
        response=self.client.post('/api/lessons/bookings/',{'direction':self.direction.pk,'slot':slot.pk,'learner':'PRIVATE CHILD','child':'true','language':lang})
        self.assertEqual(response.status_code,201,response.content)
        return Booking.objects.get(slot=slot)

    def rows(self,obj,event=None,scope=None):
        rows=Notification.objects.filter(reference=str(obj.pk),scope=scope or ('it' if isinstance(obj,Inquiry) else 'lessons'))
        return rows.filter(event=event) if event else rows

    def client_row(self,obj,event):
        return self.rows(obj,event).get(staff=False)

    def move(self,i,start):
        result=self.client.post(f'/api/it/move/{i.ref}/',{'preferred':start,'expectedStart':i.slot.start.isoformat(),'expectedDuration':i.slot.duration})
        self.assertEqual(result.status_code,200,result.content);i.refresh_from_db()

    def cancel(self,i):
        result=self.client.post(f'/api/it/cancel/{i.ref}/',{'expectedStart':i.slot.start.isoformat(),'expectedDuration':i.slot.duration})
        self.assertEqual(result.status_code,200,result.content);i.refresh_from_db()

    def test_confirmed_one_client_one_staff_one_reminder_and_replay(self):
        i,payload=self.it()
        self.assertEqual(self.rows(i).count(),3)
        self.assertEqual(self.rows(i,'confirmed').count(),2)
        self.assertFalse(self.rows(i,'received').exists())
        self.assertEqual(self.client.post('/api/it/request-v4/',payload).status_code,200)
        self.assertEqual(self.rows(i).count(),3)
        self.assertEqual(run_queue(),2)
        self.assertEqual(run_queue(),0)
        self.assertEqual(len(mail.outbox),2)
        client,staff=mail.outbox
        self.assertEqual(client.to,[self.user.email])
        self.assertEqual(staff.to,['denis@example.test'])
        self.assertIn('Cita confirmada',client.subject)
        self.assertIn('09.01.2030 16:00',client.body)
        self.assertIn('/it/account',client.body)
        self.assertIn('/admin/itdesk/inquiry/',staff.body)
        self.assertIn('PRIVATE NAME',client.body)
        self.assertNotIn('PRIVATE NAME',staff.body)  # legacy fallback mailbox
        for msg in mail.outbox:
            self.assertNotIn('PRIVATE TASK',msg.body+msg.alternatives[0].content)
            self.assertIn('#ffaf69',msg.alternatives[0].content)
            self.assertNotIn('untrusted@example.test',msg.body)
        self.assertEqual(self.rows(i).filter(state='accepted').count(),2)
        self.assertTrue(all(not r.payload for r in self.rows(i).filter(state='accepted')))

    @override_settings(MAIL_ADMIN_EMAIL='work@example.test', MAIL_JOB_TOKEN='',
        RESEND_API_KEY='synthetic-key', EMAIL_BACKEND='core.resend_email.EmailBackend')
    def test_two_immediate_distinct_messages_without_scheduler(self):
        # The missing scheduler token must not silently disable the normal
        # post-commit confirmation path. No real network calls or live mail.
        with patch('lessons.notifications.send_payload',return_value='accepted-id') as transport:
            with self.captureOnCommitCallbacks(execute=True):
                inquiry,payload=self.it(mode='visit',city='Synthetic City',province='Barcelona',
                    street='PRIVATE STREET',street_number='55',address_kind='house',
                    name='Client <Example>',details='PRIVATE TASK')
            self.assertEqual(transport.call_count,2)
            client,staff=[call.args[0] for call in transport.call_args_list]
            self.assertEqual(client['to'],[self.user.email])
            self.assertEqual(staff['to'],['work@example.test'])
            for message in (client,staff):
                self.assertIn('Client <Example>',message['text'])
                self.assertIn('Client &lt;Example&gt;',message['html'])
                self.assertNotIn('Client <Example>',message['html'])
                self.assertIn('Synthetic City',message['text'])
                self.assertIn('09.01.2030 16:00',message['text'])
                for secret in ('PRIVATE STREET','PRIVATE TASK','untrusted@example.test'):
                    self.assertNotIn(secret,message['text']+message['html'])
            self.assertIn('Новая запись клиента',staff['subject'])
            self.assertIn('Cita confirmada',client['subject'])
            self.assertNotEqual(transport.call_args_list[0].args[1],transport.call_args_list[1].args[1])
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.client.post('/api/it/request-v4/',payload).status_code,200)
            self.assertEqual(transport.call_count,2)
            self.assertEqual(self.rows(inquiry,'confirmed').filter(state='accepted').count(),2)
        notification=self.client.get('/api/it/cabinet/').json()['notifications']
        self.assertTrue(notification['enabled'])
        self.assertFalse(notification['remindersEnabled'])

    def test_failed_registration_no_mail_and_near_booking_has_no_reminder(self):
        i,payload=self.it(start='2030-01-07 15:00')
        self.assertFalse(self.rows(i,'reminder').exists())
        denied=self.client.post('/api/it/request-v4/',dict(payload,request_key=str(uuid4())))
        self.assertEqual(denied.status_code,409)
        self.assertEqual(Notification.objects.count(),2)

    def test_moves_retire_old_status_and_reminder_then_only_latest_delivered(self):
        i,_=self.it()
        old=self.client_row(i,'reminder')
        self.move(i,'2030-01-10 16:00')
        self.move(i,'2030-01-11 17:00')
        old.refresh_from_db();self.assertEqual(old.state,'skipped')
        self.assertEqual(self.rows(i).filter(state='pending',event='rescheduled').count(),1)
        self.assertEqual(self.rows(i).filter(state='pending',event='reminder').count(),1)
        self.assertEqual(run_queue(),1)
        self.assertEqual(mail.outbox[0].to,['denis@example.test'])
        self.assertIn('11.01.2030 17:00',mail.outbox[0].body)
        self.assertIn('10.01.2030 16:00',mail.outbox[0].body)
        self.assertIn('text-decoration:line-through',mail.outbox[0].alternatives[0].content)
        self.advance('2030-01-09 16:00');self.assertEqual(run_queue(),0)
        self.advance('2030-01-10 17:00');self.assertEqual(run_queue(),1)
        self.assertIn('11.01.2030 17:00',mail.outbox[-1].body)
        self.assertEqual(run_queue(),0)

    def test_cancellation_releases_time_and_never_sends_old_reminder(self):
        i,_=self.it()
        run_queue()
        self.cancel(i)
        self.assertIsNone(i.slot_id)
        self.assertEqual(run_queue(),1)
        self.assertIn('09.01.2030 16:00',mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].to,['denis@example.test'])
        self.assertEqual(self.client.post(f'/api/it/cancel/{i.ref}/').status_code,200)
        self.advance('2030-01-08 16:00')
        self.assertEqual(run_queue(),0)
        self.assertEqual(self.rows(i,'cancelled').count(),1)

    def test_separate_preferences_validated_and_owner_only_with_csrf(self):
        url='/api/it/notifications/'
        strict=Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(url,{'reminder':'false','review':'true'}).status_code,403)
        self.assertEqual(Client().post(url,{'reminder':'false','review':'true'}).status_code,401)
        strict.force_login(self.user)
        token=strict.get('/api/it/cabinet/').json()['csrf']
        headers={'HTTP_X_CSRFTOKEN':token}
        self.assertEqual(strict.post(url,{'reminder':'false','review':'true','newsletter':'true'},**headers).status_code,400)
        self.assertEqual(strict.post(url,{'reminder':'False','review':'true'},**headers).status_code,400)
        self.assertEqual(strict.post(url,{'reminder':'false','review':'false'},**headers).status_code,200)
        data=strict.get('/api/it/cabinet/').json()['notifications']
        self.assertFalse(data['reminder']);self.assertFalse(data['review'])
        lesson=strict.get('/api/lessons/cabinet/').json()
        self.assertTrue(lesson['notifications']['reminder']);self.assertFalse(lesson['subscribed'])
        self.assertEqual(strict.post('/api/lessons/notifications/',{'reminder':'true','review':'false','newsletter':'true'},HTTP_X_CSRFTOKEN=lesson['csrf']).status_code,200)
        self.assertTrue(strict.get('/api/lessons/cabinet/').json()['subscribed'])
        self.assertFalse(strict.get('/api/it/cabinet/').json()['subscribed'])
        strict.force_login(self.other)
        self.assertTrue(strict.get('/api/it/cabinet/').json()['notifications']['reminder'])

    def test_opt_out_does_not_block_status_email_reminder_suppressed(self):
        i,_=self.it()
        self.client.post('/api/it/notifications/',{'reminder':'false','review':'false'})
        self.assertEqual(run_queue(),2)
        self.advance('2030-01-08 16:00')
        self.assertEqual(run_queue(),0)
        r=self.client_row(i,'reminder')
        self.assertEqual((r.state,r.reason),('skipped','reminder_disabled'))

    def test_lesson_language_preference_is_independent_and_no_child_data(self):
        ClientProfile.objects.create(owner=self.user,language='es',name='IT PRIVATE')
        LessonClientProfile.objects.create(owner=self.user,language='uk',name='LESSON PRIVATE')
        b=self.lesson()
        self.assertEqual(b.language,'de')
        self.assertEqual(run_queue(),2)
        msg=mail.outbox[0]
        self.assertIn('Запис підтверджено',msg.subject)
        self.assertIn('/lessons/account',msg.body)
        self.assertIn('#315c49',msg.alternatives[0].content)
        self.assertNotIn('PRIVATE',msg.body+msg.alternatives[0].content)
        self.assertEqual(msg.to,[self.user.email])

    def test_lesson_transfer_and_cancel_keep_original_time_no_duplicate(self):
        b=self.lesson()
        old=b.slot
        slot=CalendarSlot.objects.create(start=parse_start('2030-01-12 11:00'),service='lesson',duration=60)
        url=f'/api/lessons/bookings/{b.pk}/'
        p={'action':'move','slot':slot.pk,'expectedStart':old.start.isoformat(),'expectedDuration':old.duration}
        self.assertEqual(self.client.post(url,p).status_code,200)
        self.assertEqual(self.client.post(url,p).status_code,409)
        self.assertEqual(self.rows(b,'rescheduled').count(),1)
        self.assertEqual(run_queue(),1)
        self.assertEqual(mail.outbox[-1].to,['denis@example.test'])
        self.assertIn('12.01.2030 11:00',mail.outbox[0].body)
        result=self.client.post(url,{'action':'cancel','expectedStart':slot.start.isoformat(),'expectedDuration':slot.duration})
        self.assertEqual(result.status_code,200)
        self.assertEqual(run_queue(),1)
        self.assertEqual(mail.outbox[-1].to,['denis@example.test'])
        self.assertIn('12.01.2030 11:00',mail.outbox[-1].body)

    def test_reminder_lead_change_and_late_skip(self):
        i,_=self.it()
        run_queue()
        url=reverse('admin:lessons_notificationpolicy_changelist')
        self.assertEqual(self.admin_client.get(url).status_code,200)
        p={'enabled':'on','staff_new':'on','staff_changes':'on','staff_reviews':'on','reminders':'on','reminder_hours':'12','daily_limit':'40'}
        self.assertEqual(self.admin_client.post(url,p).status_code,302)
        r=self.client_row(i,'reminder')
        self.assertEqual(r.due,parse_start('2030-01-09 04:00'))
        self.advance('2030-01-09 14:01')
        self.assertEqual(run_queue(),0)
        r.refresh_from_db();self.assertEqual((r.state,r.reason),('skipped','expired'))

    def test_admin_reply_and_transition_single_notice(self):
        # Legacy-style verified, unassigned request.
        i=Inquiry.objects.create(service=self.service,mode='remote',name='N',email=self.user.email,email_verified=True,
            language='en',details='PRIVATE')
        ma=admin.site._registry[Inquiry]
        obj=Inquiry.objects.get(pk=i.pk)
        obj.status='contacted';obj.reply='SECRET REPLY'
        ma.save_model(None,obj,SimpleNamespace(changed_data=['status','reply']),True)
        self.assertEqual(self.rows(i).count(),0)
        self.assertEqual(run_queue(),0)
        self.assertEqual(ClientUpdate.objects.filter(inquiry=i).count(),2)
        ma.save_model(None,obj,SimpleNamespace(changed_data=['status','reply']),True)
        self.assertEqual(ClientUpdate.objects.filter(inquiry=i).count(),2)
        self.assertEqual(self.rows(i).count(),0)
        self.client.post('/api/it/notifications/',{'reminder':'true','review':'false','important':'true','reply':'true'})
        obj.reply='ANOTHER SECRET'
        ma.save_model(None,obj,SimpleNamespace(changed_data=['reply']),True)
        self.assertEqual(run_queue(),1)
        self.assertIn('New reply',mail.outbox[-1].subject)
        self.assertNotIn('ANOTHER SECRET',mail.outbox[-1].body)
        account=self.client.get('/api/it/cabinet/').json()
        self.assertEqual(account['items'][0]['reply'],'ANOTHER SECRET')
        self.client.force_login(self.other)
        self.assertNotIn('ANOTHER SECRET',self.client.get('/api/it/cabinet/').content.decode())
        self.assertNotIn('ANOTHER SECRET',self.client.get('/api/it/').content.decode())

    def test_contacted_keeps_unsent_original_receipts_and_reply_removal(self):
        i=Inquiry.objects.create(service=self.service,mode='callback',name='N',email=self.user.email,email_verified=True,
            language='en',details='PRIVATE',reply='old')
        with transaction.atomic():
            queue_event('it',i,'received',staff=True)
        i.status='contacted';i.reply=''
        admin.site._registry[Inquiry].save_model(None,i,SimpleNamespace(changed_data=['status','reply']),True)
        self.assertEqual(self.rows(i,'received').filter(state='pending').count(),2)
        self.assertEqual(run_queue(),2)
        self.assertEqual(set(ClientUpdate.objects.filter(inquiry=i).values_list('event',flat=True)),{'contacted','replyRemoved'})
        self.assertEqual(len(mail.outbox),2)
        self.assertEqual(run_queue(),0)

    def test_completion_and_review_invitation_only_after_end_and_once(self):
        self.client.post('/api/it/notifications/',{'reminder':'true','review':'true'})
        i,_=self.it()
        run_queue()
        ma=admin.site._registry[Inquiry]
        i.status='done'
        ma.save_model(None,i,SimpleNamespace(changed_data=['status']),True)
        done=self.client_row(i,'done')
        self.assertEqual(done.due,parse_start('2030-01-09 18:00'))
        self.assertEqual(run_queue(),0)
        self.advance('2030-01-09 18:00')
        self.assertEqual(run_queue(),1)
        self.assertIn('Dejar una reseña',mail.outbox[-1].body)
        # Reopening/marking complete cannot spam a second review invitation.
        i.status='confirmed';ma.save_model(None,i,SimpleNamespace(changed_data=['status']),True)
        i.status='done';ma.save_model(None,i,SimpleNamespace(changed_data=['status']),True)
        self.assertEqual(self.rows(i,'done').count(),1)
        self.assertEqual(run_queue(),0)
        payload={'text':'Honest feedback','rating':'2','consent':'true','displayMode':'anonymous'}
        self.assertEqual(self.client.post(f'/api/it/reviews/submit/{i.ref}/',payload).status_code,201)
        self.assertEqual(self.client.post(f'/api/it/reviews/submit/{i.ref}/',payload).status_code,409)
        self.assertEqual(run_queue(),1)
        self.assertEqual(mail.outbox[-1].to,['denis@example.test'])
        self.assertNotIn('Honest feedback',mail.outbox[-1].body)

    def test_lesson_completion_optional_review_disabled(self):
        b=self.lesson(lang='en')
        run_queue()
        self.client.post('/api/lessons/notifications/',{'reminder':'false','review':'false','newsletter':'false'})
        self.advance('2030-01-10 12:00')
        ma=admin.site._registry[Booking];b.completed=True
        ma.save_model(None,b,SimpleNamespace(changed_data=['completed']),True)
        self.assertEqual(run_queue(),0)
        self.assertEqual(self.rows(b,'done').count(),0)
        self.assertEqual(ClientUpdate.objects.filter(booking=b,event='done').count(),1)

    def test_duration_only_preserves_initial_pair_and_single_24h_reminder(self):
        i,_=self.it()
        reminder=self.client_row(i,'reminder')
        self.assertEqual(reminder.due,i.slot.start-timedelta(hours=24))
        slot=i.slot;slot.duration=150;slot.save()
        self.assertEqual(self.rows(i,'rescheduled').count(),0)
        self.assertEqual(run_queue(),2)  # original confirmation pair, updated duration
        self.assertIn('18:30',mail.outbox[0].body)
        slot.duration=180;slot.save()
        self.assertEqual(run_queue(),0)
        reminder.refresh_from_db()
        self.assertEqual(reminder.duration,180)
        self.assertEqual(self.rows(i,'reminder').count(),1)
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],2)
        self.advance('2030-01-08 16:00')
        self.assertEqual(run_queue(),1)
        self.assertIn('19:00',mail.outbox[-1].body)
        slot.duration=195;slot.save()
        self.assertEqual(run_queue(),0)
        self.assertEqual(self.rows(i,'reminder').count(),1)

    def test_unread_scope_read_high_water_and_no_self_action_noise(self):
        i,_=self.it()
        b=self.lesson()
        self.assertEqual(ClientUpdate.objects.count(),0)
        ma=admin.site._registry[Inquiry]
        i.reply='first private answer';ma.save_model(None,i,SimpleNamespace(changed_data=['reply']),True)
        unread=self.client.get('/api/it/cabinet/').json()['items'][0]['unread']
        self.assertEqual(unread['count'],1)
        self.assertEqual(unread['events'],['reply'])
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],1)
        self.assertEqual(self.client.get('/api/lessons/session/').json()['unreadCount'],0)
        i.reply='second private answer';ma.save_model(None,i,SimpleNamespace(changed_data=['reply']),True)
        fields={'section':'appointment','item':str(i.ref),'through':str(unread['through'])}
        other=Client();other.force_login(self.other)
        self.assertEqual(other.post('/api/it/updates/read/',fields).status_code,200)
        self.assertEqual(Client().post('/api/it/updates/read/',fields).status_code,401)
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],2)
        self.assertEqual(self.client.post('/api/it/updates/read/',fields).status_code,200)
        latest=self.client.get('/api/it/cabinet/').json()['items'][0]['unread']
        self.assertEqual(latest['count'],1)
        self.assertGreater(latest['through'],unread['through'])
        self.assertEqual(self.client.post('/api/it/updates/read/',{**fields,'through':str(latest['through'])}).status_code,200)
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],0)
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.user)
        self.assertEqual(strict.post('/api/it/updates/read/',fields).status_code,403)
        # Profile-only update appears only in its scoped section.
        profile=ClientProfile.objects.create(owner=self.user,name='Synthetic',language='en')
        admin.site._registry[ClientProfile].delete_model(None,profile)
        data=self.client.get('/api/it/cabinet/').json()
        self.assertEqual(data['sectionUpdates']['profile']['events'],['profileReset'])
        self.assertFalse(self.client.get('/api/lessons/cabinet/').json()['sectionUpdates'])
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],1)
        self.assertEqual(self.client.get('/api/it/').json().get('unreadCount'),None)
        self.assertEqual(self.client.post('/api/it/updates/read/',{'section':'profile','item':'','through':data['sectionUpdates']['profile']['through']}).status_code,200)
        self.assertEqual(self.client.get('/api/it/mine/').json()['unreadCount'],0)
        self.assertEqual(self.client.get('/api/it/cabinet/').json()['items'][0]['reply'],'second private answer')
        self.assertEqual(self.client.get('/api/lessons/cabinet/').json()['items'][0]['id'],str(b.pk))

    def test_important_and_reply_opt_out_does_not_disable_initial_or_inbox(self):
        self.client.post('/api/it/notifications/',{'reminder':'true','review':'false','important':'false','reply':'false'})
        i,_=self.it()
        self.assertEqual(run_queue(),2)
        ma=admin.site._registry[Inquiry]
        i.status='cancelled';ma.save_model(None,i,SimpleNamespace(changed_data=['status']),True)
        self.assertEqual(run_queue(),0)
        self.assertFalse(self.rows(i,'cancelled').exists())
        self.assertEqual(self.client.get('/api/it/cabinet/').json()['items'][0]['unread']['events'],['cancelled'])
        # Old settings clients cannot reset the extended preferences.
        self.client.post('/api/it/notifications/',{'reminder':'false','review':'true'})
        self.assertFalse(self.client.get('/api/it/cabinet/').json()['notifications']['important'])
        self.assertTrue(self.client.get('/api/lessons/cabinet/').json()['notifications']['important'])

    def test_admin_cancel_sends_one_important_client_mail_and_inbox(self):
        i,_=self.it();self.assertEqual(run_queue(),2)
        i.status='cancelled'
        admin.site._registry[Inquiry].save_model(None,i,SimpleNamespace(changed_data=['status']),True)
        self.assertEqual(run_queue(),1)
        self.assertEqual(mail.outbox[-1].to,[self.user.email])
        self.assertEqual(self.client.get('/api/it/cabinet/').json()['items'][0]['unread']['events'],['cancelled'])

    @override_settings(MAIL_JOB_TOKEN=TOKEN,RESEND_API_KEY='synthetic-key',EMAIL_BACKEND='core.resend_email.EmailBackend')
    def test_postcommit_failure_preserves_booking_and_uses_same_retry_key(self):
        with patch('lessons.notifications.send_payload',side_effect=DeliveryError('network_uncertain',True)) as transport:
            with self.captureOnCommitCallbacks(execute=True):
                i,_=self.it()
        self.assertEqual(transport.call_count,2)
        self.assertIsNotNone(Inquiry.objects.get(pk=i.pk).slot_id)
        r=self.client_row(i,'confirmed')
        self.assertEqual((r.state,r.attempts),('pending',1))
        saved=r.payload.copy();key=r.key
        self.assertTrue(saved)
        self.assertEqual(run_queue(),0)
        self.advance(timedelta(minutes=5))
        with patch('lessons.notifications.send_payload',return_value='accepted-id') as transport:
            self.assertEqual(run_queue(),2)
        self.assertEqual(transport.call_args_list[0].args,(saved,key))
        r.refresh_from_db();self.assertEqual((r.state,r.provider_id,r.payload),('accepted','accepted-id',{}))
        self.assertEqual(run_queue(),0)

    def test_expired_lease_and_retry_window(self):
        i,_=self.it()
        r=self.client_row(i,'confirmed')
        first=claim(r.pk)
        self.assertEqual(first.state,'sending')
        self.assertIsNone(claim(r.pk))
        self.advance(timedelta(minutes=3))
        second=claim(r.pk)
        self.assertEqual(first.key,second.key)
        self.assertEqual(first.payload,second.payload)
        self.assertEqual(second.attempts,2)
        self.advance(RETRY_WINDOW)
        self.assertFalse(process_one(r.pk))
        r.refresh_from_db();self.assertEqual(r.state,'attention')
        self.assertEqual(r.reason,'retry_window_expired')

    def test_ambiguous_stale_message_not_retried(self):
        i,_=self.it()
        r=self.client_row(i,'confirmed')
        with patch('lessons.notifications.send_payload',side_effect=DeliveryError('network_uncertain',True)):
            process_one(r.pk)
        self.move(i,'2030-01-10 16:00')
        r.refresh_from_db();self.assertEqual((r.state,r.reason),('attention','superseded_after_attempt'))
        self.advance(timedelta(minutes=5));self.assertEqual(run_queue(),1)
        self.assertNotIn('09.01.2030 16:00',mail.outbox[0].subject)

    def test_budget_pause_and_staff_recipient_missing(self):
        i,_=self.it()
        NotificationPolicy.objects.filter(pk=1).update(enabled=False,daily_limit=1)
        self.assertEqual(run_queue(),0)
        NotificationPolicy.objects.filter(pk=1).update(enabled=True)
        self.assertEqual(run_queue(),1)
        self.assertEqual(self.rows(i).filter(state='accepted').count(),1)
        self.assertEqual(self.rows(i,'confirmed').get(staff=True).reason,'budget_wait')
        self.advance(timedelta(hours=25))
        with override_settings(IT_CONTACT_EMAIL='',MAIL_ADMIN_EMAIL=''):
            self.assertEqual(run_queue(),0)
        self.assertEqual(self.rows(i,'confirmed').get(staff=True).reason,'missing_admin_email')

    @override_settings(MAIL_JOB_TOKEN=TOKEN,RESEND_API_KEY='synthetic-key',EMAIL_BACKEND='core.resend_email.EmailBackend')
    def test_scheduler_auth_method_body_and_heartbeat(self):
        i,_=self.it()
        c=RawClient(enforce_csrf_checks=True)
        url='/api/internal/mail-dispatch/'
        with patch('lessons.notifications.send_payload',return_value='test-id') as transport:
            self.assertEqual(c.get(url,HTTP_AUTHORIZATION='Bearer '+TOKEN).status_code,405)
            self.assertEqual(c.post(url).status_code,403)
            self.assertEqual(c.post(url,HTTP_AUTHORIZATION='Bearer invalid').status_code,403)
            self.assertEqual(c.post(url,{'recipient':'victim@example.test'},HTTP_AUTHORIZATION='Bearer '+TOKEN).status_code,400)
            self.assertEqual(transport.call_count,0)
            response=c.post(url,data=b'',content_type='application/octet-stream',HTTP_AUTHORIZATION='Bearer '+TOKEN)
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual(response.json(),{'ok':True,'attempted':2})
            self.assertIn('no-store',response['Cache-Control'])
            self.assertEqual(transport.call_count,2)
            self.assertEqual(c.post(url,data=b'',content_type='application/octet-stream',HTTP_AUTHORIZATION='Bearer '+TOKEN).json()['attempted'],0)
        self.assertEqual(NotificationPolicy.objects.get(pk=1).last_dispatch_at,self.now)

    def test_admin_journal_private_read_only_and_no_secret_payload(self):
        i,_=self.it()
        r=self.client_row(i,'confirmed')
        claim(r.pk)
        url=reverse('admin:lessons_notificationpolicy_changelist')
        self.assertEqual(self.client.get(url).status_code,302)
        body=self.admin_client.get(url).content.decode()
        self.assertIn('Почтовые уведомления',body)
        self.assertNotIn(self.user.email,body)
        detail=reverse('admin:lessons_notification_change',args=[r.pk])
        response=self.admin_client.get(detail)
        self.assertEqual(response.status_code,200)
        self.assertNotIn(self.user.email,response.content.decode())
        self.assertNotIn('PRIVATE TASK',response.content.decode())
        self.assertEqual(self.admin_client.post(detail,{'state':'pending'}).status_code,403)

    def test_newsletter_opt_in_stable_retry_and_no_legacy_replay(self):
        s=Subscription.objects.create(owner=self.user,subscribed=True)
        other=Subscription.objects.create(owner=self.other,subscribed=False)
        campaign=Newsletter.objects.create(subject='News <x>',body='Test <script>',ready=True)
        queue_newsletter(campaign);queue_newsletter(campaign)
        r=Notification.objects.get(event='newsletter')
        self.assertEqual(r.subscription_id,s.pk)
        with patch('lessons.notifications.send_payload',side_effect=DeliveryError('network_uncertain',True)):
            process_one(r.pk)
        r.refresh_from_db();payload=r.payload.copy()
        self.assertIn('&lt;script&gt;',payload['html'])
        self.advance(timedelta(minutes=5))
        with patch('lessons.notifications.send_payload',return_value='news-id') as transport:
            self.assertEqual(run_queue(),1)
        self.assertEqual(transport.call_args.args,(payload,r.key))
        self.assertEqual(NewsletterReceipt.objects.filter(newsletter=campaign).count(),1)
        self.assertEqual(run_queue(),0)
        campaign2=Newsletter.objects.create(subject='Second',body='News',ready=True)
        queue_newsletter(campaign2)
        Subscription.objects.filter(pk=s.pk).update(subscribed=False)
        self.assertEqual(run_queue(),0)
        self.assertEqual(Notification.objects.filter(event='newsletter',state='skipped').count(),1)

    def test_legacy_migration_only_future_reminders(self):
        # Simulate records existing before the new schema's data migration.
        from importlib import import_module
        from django.apps import apps
        i,_=self.it()
        b=self.lesson()
        Notification.objects.all().delete()
        MailNotice.objects.create(booking=b,kind='confirmed',scheduled=self.now)
        mod=import_module('lessons.migrations.0013_notificationpolicy_booking_language_notification_and_more')
        mod.initialize_mail(apps,SimpleNamespace(connection=connection))
        self.assertEqual(Notification.objects.count(),2)
        self.assertEqual(set(Notification.objects.values_list('event',flat=True)),{'reminder'})

    def test_all_locales_and_midnight(self):
        for lang,c in COPY.items():
            self.assertEqual(set(c['events']),{'received','contacted','confirmed','rescheduled','cancelled','reply','reminder','done','review','route','weekly','weeklyEnd'})
        self.assertEqual(time_label(parse_start('2030-01-09 23:00'),60),'09.01.2030 23:00–10.01.2030 00:00')


@override_settings(RESEND_API_KEY='synthetic', EMAIL_BACKEND='core.resend_email.EmailBackend')
class MailTransportTests(TestCase):
    def test_identical_key_no_redirect_and_handled_provider_results(self):
        payload={'from':'test@example.test','to':['client@example.test'],'subject':'Test','text':'Text','html':'<p>Text</p>'}
        key=uuid4()
        with patch('lessons.mail_transport.requests.post') as post:
            post.return_value.status_code=200;post.return_value.json.return_value={'id':'ok'}
            self.assertEqual(send_payload(payload,key),'ok')
            args=post.call_args.kwargs
            self.assertEqual(args['headers']['Idempotency-Key'],'deniscodes-mail/'+str(key))
            self.assertFalse(args['allow_redirects']);self.assertEqual(args['json'],payload)
            post.return_value.status_code=429;post.return_value.headers={'Retry-After':'60'}
            with self.assertRaises(DeliveryError) as err:send_payload(payload,key)
            self.assertEqual((err.exception.retryable,err.exception.retry_after),(True,60))
            post.return_value.status_code=401
            with self.assertRaises(DeliveryError) as err:send_payload(payload,key)
            self.assertFalse(err.exception.retryable)
            post.return_value.status_code=200;post.return_value.json.return_value={}
            with self.assertRaises(DeliveryError) as err:send_payload(payload,key)
            self.assertTrue(err.exception.retryable)
            post.side_effect=requests.Timeout('SENSITIVE')
            with self.assertRaises(DeliveryError) as err:send_payload(payload,key)
            self.assertNotIn('SENSITIVE',str(err.exception))
