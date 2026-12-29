from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from lessons.test_clients import Client, TestCase
from django.utils import timezone
from lessons.models import CalendarSlot, BookingRules, Notification
from .models import ClientReview, Inquiry, Service


class DeskTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        # This suite exercises form semantics, not production quota thresholds.
        BookingRules.objects.filter(pk=1).update(new_daily=100,new_active=100,all_new_daily=100,all_new_active=100)
        self.user=get_user_model().objects.create(username='lesson:desk-tests',email='client@example.test')
        self.client.force_login(self.user)
        self.service = Service.objects.get(order=0)
        self.fields = dict(name='Test',email='CLIENT@example.test',mode='visit',language='es',
                           service=self.service.pk,details='Wi-Fi',city='Sabadell')

    def test_guest_form_csrf_and_privacy(self):
        c = Client(enforce_csrf_checks=True)
        url = '/api/it/request/'
        self.assertEqual(c.post(url,self.fields).status_code,403)
        data = c.get('/api/it/?lang=de').json()
        self.assertEqual(len(data['services']),11)
        self.assertEqual(data['services'][0]['title'], self.service.title_de)
        self.assertEqual(c.post(url,self.fields,HTTP_X_CSRFTOKEN=data['csrf']).status_code,401)
        self.assertFalse(Inquiry.objects.exists())
        c.force_login(self.user)
        data = c.get('/api/it/').json()
        self.assertEqual(c.post(url,dict(self.fields,city=''),HTTP_X_CSRFTOKEN=data['csrf']).status_code,400)
        self.assertEqual(c.post(url,self.fields,HTTP_X_CSRFTOKEN=data['csrf']).status_code,201)
        self.assertEqual(len(c.get('/api/it/mine/').json()['items']),1)
        self.assertEqual(Inquiry.objects.get().email,'client@example.test')
        self.service.visible=False
        self.service.save()
        self.assertEqual(c.post(url,self.fields,HTTP_X_CSRFTOKEN=data['csrf']).status_code,400)

    def test_calendar_and_verified_review(self):
        inquiry=Inquiry.objects.create(service=self.service,mode='remote',email='client@example.test',name='Client',language='en',details='PC',email_verified=True)
        start=(timezone.now()+timedelta(days=2)).replace(minute=0,second=0,microsecond=0)
        slot=CalendarSlot.objects.create(start=start,duration=120,service='it')
        inquiry.slot=slot
        inquiry.status='confirmed'
        inquiry.full_clean()
        inquiry.save()
        self.assertEqual(self.client.get('/api/it/').json()['slots'],[])
        with self.assertRaises(ValidationError):
            CalendarSlot.objects.create(start=start+timedelta(minutes=30), service='lesson',duration=45)
        slot.refresh_from_db()
        slot.service='lesson'
        with self.assertRaises(ValidationError):
            slot.save()
        other=get_user_model().objects.create(username='lesson:other',email='other@example.test')
        self.client.force_login(other)
        self.assertFalse(self.client.get('/api/it/mine/').json()['items'])
        url=f'/api/it/review/{inquiry.ref}/'
        self.assertEqual(self.client.post(url,{'text':'Good'}).status_code,404)
        user=get_user_model().objects.create(username='lesson:owner',email=inquiry.email)
        self.client.force_login(user)
        self.assertEqual(self.client.get('/api/it/mine/').json()['items'][0]['duration'],120)
        CalendarSlot.objects.filter(pk=slot.pk).update(start=timezone.now()-timedelta(hours=3))
        inquiry.status='done';inquiry.save()
        self.assertEqual(self.client.post(url,{'text':'Good','rating':'5','consent':'true','displayMode':'anonymous'}).status_code,201)
        self.assertEqual(self.client.post(url,{'text':'Again'}).status_code,409)
        self.assertEqual(self.client.get('/api/it/').json()['reviews'],[])
        ClientReview.objects.update(published=True)
        self.assertEqual(self.client.get('/api/it/').json()['reviews'],['Good'])

    def test_cancellation_releases_it_interval_and_notifies_owner(self):
        from django.core import mail
        from django.core.management import call_command
        from django.test import override_settings
        response = self.client.post('/api/it/request/', self.fields)
        ref = response.json()['reference']
        inquiry = Inquiry.objects.get(ref=ref)
        start = (timezone.now()+timedelta(days=2)).replace(minute=0,second=0,microsecond=0)
        inquiry.slot = CalendarSlot.objects.create(start=start,service='it')
        inquiry.status='confirmed'
        inquiry.save()
        url = f'/api/it/cancel/{ref}/'
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code,401)
        self.client.force_login(get_user_model().objects.create(username='lesson:cancel',email=inquiry.email))
        self.assertEqual(self.client.post(url).status_code,200)
        inquiry.refresh_from_db()
        self.assertIsNone(inquiry.slot)
        self.assertEqual(inquiry.status,'cancelled')
        self.assertEqual(len(self.client.get('/api/it/').json()['slots']),1)
        with override_settings(IT_CONTACT_EMAIL='owner@example.test',EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            call_command('send_it_mail')
            self.assertTrue(mail.outbox)
            self.assertEqual(mail.outbox[-1].to,['owner@example.test'])
            count=len(mail.outbox)
            call_command('send_it_mail')
            self.assertEqual(len(mail.outbox),count)

    def test_v2_consultation_languages_location_and_madrid_preference(self):
        data = self.client.get('/api/it/').json()
        self.assertEqual(data['requestVersion'],2)
        self.assertEqual(set(data['languages']),{'ru','uk','en','es','de'})
        url = '/api/it/request-v2/'
        date = (timezone.now()+timedelta(days=3)).strftime('%Y-%m-%d') + ' 16:42'
        fields = dict(self.fields,mode='advice',language='de',preferred=date)
        self.assertEqual(self.client.post(url,fields).status_code,400)
        self.assertEqual(self.client.post(url,dict(fields,consultation_mode='home')).status_code,400)
        home = dict(fields,consultation_mode='home',province='Barcelona',street='Test street',
                    street_number='12B',address_kind='apartment',floor='2',door='A',
                    block='B',staircase='2',postal_code='08201',address_extra='Ring the bell')
        response = self.client.post(url,home)
        self.assertEqual(response.status_code,201,response.content)
        inquiry = Inquiry.objects.get(ref=response.json()['reference'])
        self.assertEqual(inquiry.language,'de')
        self.assertEqual(inquiry.consultation_mode,'home')
        self.assertEqual(inquiry.city,'Sabadell')
        self.assertEqual(inquiry.street,'Test street')
        self.assertEqual(inquiry.street_number,'12B')
        self.assertEqual(inquiry.door,'A')
        self.assertEqual(inquiry.preferred,date)
        self.assertIsNone(inquiry.slot)
        self.assertEqual(set(Notification.objects.filter(scope='it',reference=str(inquiry.pk),event='received').values_list('staff',flat=True)),{False,True})
        self.assertEqual(len(self.client.get('/api/it/mine/').json()['items']),1)
        # Unselected fields are dropped, not stored from hidden input state.
        response = self.client.post(url,dict(home,address_kind='house'))
        self.assertEqual(response.status_code,201,response.content)
        house = Inquiry.objects.get(ref=response.json()['reference'])
        self.assertFalse(house.floor or house.door or house.block or house.staircase)
        response = self.client.post(url,dict(home,consultation_mode='online'))
        self.assertEqual(response.status_code,201,response.content)
        online = Inquiry.objects.get(ref=response.json()['reference'])
        self.assertFalse(online.city or online.street or online.address_kind or online.door)
        self.assertEqual(online.consultation_mode,'online')
        # Other formats retain their behavior and use the same optional date field.
        response = self.client.post(url,dict(home,mode='project'))
        self.assertEqual(response.status_code,201,response.content)
        project = Inquiry.objects.get(ref=response.json()['reference'])
        self.assertEqual(project.preferred,date)
        self.assertFalse(project.consultation_mode or project.city or project.street)
        self.assertEqual(self.client.post(url,dict(fields,consultation_mode='online',preferred='2000-01-01 11:00')).status_code,400)
        self.assertEqual(self.client.post(url,dict(fields,consultation_mode='online',preferred='not a date')).status_code,400)

    def test_v2_callback_is_a_real_unassigned_inquiry_and_legacy_still_works(self):
        url = '/api/it/request-v2/'
        fields = dict(name='Callback Test',email='CLIENT@example.test',mode='callback',
                      language='de',phone='+34 600 000 000',details='Need help with the form')
        self.assertEqual(self.client.post(url,dict(fields,phone='123')).status_code,400)
        self.assertEqual(self.client.post('/api/it/request/',fields).status_code,400)
        response = self.client.post(url,fields)
        self.assertEqual(response.status_code,201,response.content)
        inquiry = Inquiry.objects.get(ref=response.json()['reference'])
        self.assertEqual(inquiry.mode,'callback')
        self.assertIsNone(inquiry.service)
        self.assertEqual(inquiry.phone,fields['phone'])
        self.assertEqual(inquiry.email,'client@example.test')
        self.assertEqual(set(Notification.objects.filter(scope='it',reference=str(inquiry.pk),event='received').values_list('staff',flat=True)),{False,True})
        self.assertNotIn(fields['phone'],str(self.client.get('/api/it/').json()))
        self.assertEqual(len(self.client.get('/api/it/mine/').json()['items']),1)
        user=get_user_model().objects.create(username='lesson:callback',email=inquiry.email)
        self.client.force_login(user)
        items = self.client.get('/api/it/mine/').json()['items']
        self.assertEqual(items[0]['mode'],'callback')
        self.assertIsNone(items[0]['service'])
        self.assertEqual(self.client.post('/api/it/request/',dict(self.fields,preferred='Monday evening')).status_code,201)
        self.assertEqual(Inquiry.objects.filter(preferred='Monday evening').count(),1)

    def test_v3_required_date_full_visit_and_localized_errors(self):
        from django.core.cache import cache
        cache.clear()  # isolated test cache; preserve the real request throttle
        url='/api/it/request-v3/'
        self.assertEqual(self.client.get('/api/it/').json()['requestFormVersion'],3)
        date=(timezone.now()+timedelta(days=3)).strftime('%Y-%m-%d')+' 12:20'
        fields=dict(self.fields,language='uk',province='Barcelona',street='Test Street',street_number='12B',
                    address_kind='apartment',floor='2',door='A',block='B',staircase='1',preferred=date)
        invalid=self.client.post(url,dict(fields,preferred='',province='',details='  ',email='broken'))
        self.assertEqual(invalid.status_code,400)
        self.assertEqual(invalid.json()['errors']['preferred'],'chooseTime')
        self.assertEqual(invalid.json()['errors']['province'],'required')
        self.assertEqual(invalid.json()['errors']['details'],'required')
        self.assertNotIn('email',invalid.json()['errors']) # verified session email is authoritative
        self.assertEqual(Inquiry.objects.count(),0)
        for mode in ('visit','remote','project','advice'):
            body=dict(fields,mode=mode,consultation_mode='online',preferred='2000-01-01 10:00')
            self.assertEqual(self.client.post(url,body).json()['errors']['preferred'],'futureTime')
            body['preferred']=date
            response=self.client.post(url,body)
            self.assertEqual(response.status_code,201,response.content)
            inquiry=Inquiry.objects.get(ref=response.json()['reference'])
            self.assertEqual(inquiry.language,'uk')
            self.assertEqual(inquiry.preferred,date)
            self.assertIsNone(inquiry.slot)
            if mode=='visit':
                self.assertEqual(inquiry.street,'Test Street')
                self.assertEqual(inquiry.door,'A')
                self.assertEqual(inquiry.consultation_mode,'')
            else:
                self.assertFalse(inquiry.city or inquiry.street or inquiry.door)
        response=self.client.post(url,dict(fields,address_kind='house'))
        self.assertEqual(response.status_code,201,response.content)
        house=Inquiry.objects.get(ref=response.json()['reference'])
        self.assertFalse(house.door or house.floor or house.block or house.staircase)
        # The older front-end still sends city-only visits and optional free-text dates.
        self.assertEqual(self.client.post('/api/it/request-v2/',dict(self.fields,preferred='')).status_code,201)

    def test_v3_international_phone_and_callback_without_date(self):
        from django.core.cache import cache
        cache.clear()
        url='/api/it/request-v3/'
        fields=dict(name='Callback Test',email='test@example.test',mode='callback',language='ru',details='Need help')
        for number in ('+34 123','+380 99 123 45','+999 123 456 789','+34 600 000 000 1','+34 abc','600 123 456'):
            response=self.client.post(url,dict(fields,phone=number))
            self.assertEqual(response.status_code,400,response.content)
            self.assertEqual(response.json()['errors']['phone'],'phone')
        self.assertEqual(Inquiry.objects.count(),0)
        for number in ('+34 531 433 115','+380 67 123 45 67','+49 151 123 456 78','+1 202 555 0100'):
            response=self.client.post(url,dict(fields,phone=number))
            self.assertEqual(response.status_code,201,response.content)
            inquiry=Inquiry.objects.get(ref=response.json()['reference'])
            self.assertEqual(inquiry.phone,number)
            self.assertEqual(inquiry.language,'ru')
            self.assertEqual(inquiry.preferred,'')
            self.assertIsNone(inquiry.service)


class SharedBookingTests(TestCase):
    def setUp(self):
        from datetime import datetime
        from unittest.mock import patch
        from django.core.cache import cache
        from lessons.schedule import MADRID
        cache.clear()
        # A fixed winter date, so every boundary is independent of CI time.
        self.now = datetime(2030,1,7,17,4,tzinfo=MADRID)
        self.clock = patch('django.utils.timezone.now',return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.fields = dict(service=Service.objects.get(order=0).pk,mode='advice',
            consultation_mode='online',name='Client',email='booking@example.test',
            details='Network',language='ru',preferred='2030-01-08 10:00')
        self.address = dict(city='Sabadell',province='Barcelona',street='Test',
            street_number='12',address_kind='apartment',floor='2',door='B')
        self.url = '/api/it/request-v4/'
        BookingRules.objects.filter(pk=1).update(new_daily=100,new_active=100,all_new_daily=100,all_new_active=100)
        self.client.force_login(get_user_model().objects.create(username='lesson:shared-booking-tests',email=self.fields['email']))

    def send(self, **changes):
        import uuid
        return self.client.post(self.url,dict(self.fields,request_key=uuid.uuid4(),**changes))

    def slot(self, value, duration=60, **kwargs):
        from lessons.schedule import parse_start
        return CalendarSlot.objects.create(start=parse_start(value),duration=duration,**kwargs)

    def test_lead_and_hours(self):
        for value in ('2030-01-07 20:00','2030-01-07 20:05','2030-01-08 05:45','2030-01-08 23:15'):
            self.assertEqual(self.send(preferred=value).status_code,409,value)
        self.assertEqual(self.send(preferred='2030-01-07 20:15').status_code,201)
        self.assertEqual(self.send(preferred='2030-01-08 23:00').status_code,201)

    def test_formats_and_default_duration(self):
        # On-site consultation and project can never start today.
        self.assertEqual(self.send(consultation_mode='home',preferred='2030-01-07 20:30',**self.address).status_code,409)
        self.assertEqual(self.send(mode='project',preferred='2030-01-07 20:30').status_code,409)
        self.assertEqual(self.send(mode='visit',preferred='2030-01-08 06:45',**self.address).status_code,409)
        for changes,preferred,duration,travel in [
            ({'consultation_mode':'home',**self.address},'2030-01-08 07:00',60,60),
            ({'mode':'remote'},'2030-01-08 09:00',120,0),
            ({'mode':'project','consultation_mode':'home',**self.address},'2030-01-08 12:00',120,60),
            ({'mode':'visit',**self.address},'2030-01-08 21:00',120,60),
            ({'mode':'project'},'2030-01-09 06:00',120,0),
        ]:
            response=self.send(preferred=preferred,**changes)
            self.assertEqual(response.status_code,201,response.content)
            inquiry=Inquiry.objects.get(ref=response.json()['reference'])
            self.assertEqual((inquiry.status,inquiry.slot.duration,inquiry.slot.travel_minutes),('confirmed',duration,travel))
            self.assertTrue(inquiry.slot.auto_reserved)
            self.assertFalse(inquiry.slot.open)

    def test_travel_both_sides_and_cross_service(self):
        self.slot('2030-01-08 08:00',duration=240,service='blocked',category='work')
        self.slot('2030-01-08 15:00',duration=330,service='blocked',category='college')
        self.slot('2030-01-09 12:00',duration=60,service='lesson')
        self.assertEqual(self.send(mode='remote',preferred='2030-01-08 12:30').status_code,409)
        self.assertEqual(self.send(preferred='2030-01-08 12:15').status_code,409)
        self.assertEqual(self.send(preferred='2030-01-08 12:30').status_code,201)
        self.assertEqual(self.send(preferred='2030-01-09 11:30').status_code,409)
        self.assertEqual(self.send(preferred='2030-01-09 13:00').status_code,409)
        self.assertEqual(self.send(preferred='2030-01-09 13:15').status_code,201)
        self.assertEqual(self.send(mode='visit',preferred='2030-01-09 14:45',**self.address).status_code,409)
        self.assertEqual(self.send(mode='visit',preferred='2030-01-09 15:15',**self.address).status_code,201)
        self.assertEqual(self.send(mode='visit',preferred='2030-01-09 18:15',**self.address).status_code,201)
        self.assertEqual(self.send(preferred='2030-01-09 21:00').status_code,201)

    def test_availability_matches_rules_and_no_private_details(self):
        self.slot('2030-01-08 15:00',duration=330,service='blocked',category='college')
        path='/api/it/availability/'
        data=self.client.get(path,{'month':'2030-01','mode':'remote'}).json()
        self.assertEqual(data['duration'],120)
        self.assertNotIn('college',str(data))
        self.assertEqual(data['days']['2030-01-07'][0],'20:15')
        self.assertIn('12:00',data['days']['2030-01-08'])
        self.assertNotIn('12:15',data['days']['2030-01-08'])
        self.assertIn('21:30',data['days']['2030-01-08'])
        home=self.client.get(path,{'month':'2030-01','mode':'advice','consultation_mode':'home'}).json()
        self.assertEqual(home['days']['2030-01-07'],[])
        self.assertEqual(home['days']['2030-01-09'][0],'07:00')
        self.assertEqual(home['days']['2030-01-09'][-1],'22:00')
        self.assertEqual(self.client.get(path,{'month':'2030-01','mode':'project'}).status_code,400)

    def test_collision_retry_extension_and_existing_cancel(self):
        import uuid
        key=uuid.uuid4()
        fields=dict(self.fields,request_key=key,preferred='2030-01-09 10:00')
        first=self.client.post(self.url,fields)
        self.assertEqual(first.status_code,201)
        repeated=self.client.post(self.url,fields)
        self.assertEqual(repeated.status_code,200)
        self.assertEqual(first.json(),repeated.json())
        self.assertEqual(self.send(preferred='2030-01-09 10:00').status_code,409)
        inquiry=Inquiry.objects.get(ref=first.json()['reference'])
        slot=inquiry.slot
        self.slot('2030-01-09 12:00',service='lesson')
        slot.duration=105;slot.save()
        slot.duration=120
        with self.assertRaises(ValidationError):slot.save()
        slot.duration=60
        with self.assertRaises(ValidationError):slot.save()
        self.client.force_login(get_user_model().objects.create(username='lesson:booking',email=inquiry.email))
        self.assertEqual(self.client.post(f'/api/it/cancel/{inquiry.ref}/').status_code,200)
        self.assertFalse(CalendarSlot.objects.filter(pk=slot.pk).exists())
        self.assertEqual(self.client.get('/api/it/schedule/').json()['days'][2]['busy'],[[720,780]])
        self.assertEqual(self.send(preferred='2030-01-09 10:00').status_code,201)

    def test_project_address_and_callback(self):
        self.assertEqual(self.send(mode='project',consultation_mode='home').status_code,400)
        response=self.send(mode='project',consultation_mode='online',**self.address)
        self.assertEqual(response.status_code,201)
        inquiry=Inquiry.objects.get(ref=response.json()['reference'])
        self.assertEqual((inquiry.city,inquiry.street,inquiry.consultation_mode),('','','online'))
        response=self.send(mode='callback',phone='+34 600 000 000',preferred='')
        self.assertEqual(response.status_code,201)
        self.assertIsNone(Inquiry.objects.get(ref=response.json()['reference']).slot_id)

    def test_editable_schedule_and_dst(self):
        from lessons.models import SchedulePolicy
        from lessons.schedule import parse_start
        settings=SchedulePolicy.objects.get(pk=1)
        settings.working_days=[0,2,4]
        settings.save()
        availability=self.client.get('/api/it/availability/',{'month':'2030-01','mode':'visit'}).json()
        self.assertEqual(availability['days']['2030-01-08'],[])
        self.assertTrue(availability['days']['2030-01-09'])
        with self.assertRaises(ValueError):parse_start('2030-03-31 02:15')
        with self.assertRaises(ValueError):parse_start('2030-10-27 02:15')

    def test_staff_can_extend_only_with_gap_and_cancel_releases(self):
        response=self.send(preferred='2030-01-08 10:00')
        inquiry=Inquiry.objects.get(ref=response.json()['reference'])
        slot=inquiry.slot
        self.slot('2030-01-08 12:00',service='lesson')
        self.client.force_login(get_user_model().objects.create_superuser(username='admin-calendar',email='admin@example.test',password='test'))
        path=f'/admin/lessons/calendarslot/{slot.pk}/change/'
        response=self.client.get(path)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'10:00')
        response=self.client.post(path,{'duration':135,'_save':'Save'})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Недостаточно времени')
        slot.refresh_from_db();self.assertEqual(slot.duration,60)
        response=self.client.post(path,{'duration':105,'_save':'Save'})
        self.assertEqual(response.status_code,302)
        slot.refresh_from_db();self.assertEqual(slot.duration,105)
        response=self.client.post(f'/admin/itdesk/inquiry/{inquiry.pk}/change/',{'status':'cancelled','reply':'','_save':'Save'})
        self.assertEqual(response.status_code,302)
        self.assertFalse(CalendarSlot.objects.filter(pk=slot.pk).exists())
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status,'cancelled')

    def test_public_week_is_travel_aware_and_anonymous(self):
        self.slot('2030-01-08 08:00',duration=240,service='blocked',category='work')
        self.slot('2030-01-08 15:00',duration=330,service='blocked',category='college')
        self.slot('2030-01-09 12:00',duration=60,service='lesson')
        self.assertEqual(self.send(preferred='2030-01-09 23:00').status_code,201)
        path='/api/it/schedule/'
        response=self.client.get(path)
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response.headers['Cache-Control'])
        data=response.json()
        self.assertEqual(set(data),{'version','week','weekStart','now','today','opens','closes','days','bookingPaused','scheduleRevision'})
        self.assertEqual((data['weekStart'],data['today'],data['opens'],data['closes']),('2030-01-07','2030-01-07',360,1440))
        self.assertEqual(len(data['days']),7)
        self.assertEqual(data['days'][1]['date'],'2030-01-08')
        self.assertEqual(data['days'][1]['busy'],[[450,750],[840,1290]])
        self.assertEqual(data['days'][2]['busy'],[[720,780],[1380,1440]])
        for day in data['days']:
            self.assertEqual(set(day),{'date','busy','starts'})
        for value in ('-1','5','999999','foo','1.5'):
            self.assertEqual(self.client.get(path,{'week':value}).status_code,400)
        # Even the minimum one-hour online action must leave the preceding
        # and following journeys intact.
        self.assertEqual(data['days'][0]['starts'][0],1230)  # 20:30, 3h+ lead
        starts=data['days'][1]['starts']
        self.assertIn(750,starts)  # 12:30, after return from work
        self.assertIn(780,starts)  # 13:00–14:00, before college journey
        self.assertNotIn(720,starts)
        self.assertNotIn(810,starts)
        self.assertNotIn(1260,starts)
        self.assertIn(1290,starts)  # 21:30, after return from college
        monthly=self.client.get('/api/it/availability/',{'month':'2030-01','mode':'advice','consultation_mode':'online'}).json()
        for day in data['days']:
            expected=[int(t[:2])*60+int(t[3:]) for t in monthly['days'][day['date']]
                      if t.endswith((':00',':30'))]
            self.assertEqual(day['starts'],expected)
        future=self.client.get(path,{'week':'4'}).json()
        self.assertEqual((future['weekStart'],future['days'][-1]['date']),('2030-02-04','2030-02-10'))

    def test_public_week_reflects_hours_merges_and_cross_midnight(self):
        from lessons.models import SchedulePolicy
        settings=SchedulePolicy.objects.get(pk=1)
        settings.opens=420;settings.closes=1380;settings.working_days=[0,1,2,3,4];settings.save()
        self.slot('2030-01-08 22:30',duration=480,service='blocked')
        data=self.client.get('/api/it/schedule/').json()
        self.assertEqual(data['days'][1]['busy'],[[360,420],[1350,1440]])
        self.assertEqual(data['days'][2]['busy'],[[360,420],[1380,1440]])
        self.assertEqual(data['days'][5]['busy'],[[360,1440]])
        self.assertEqual(data['days'][5]['starts'],[])

    def test_availability_ends_at_midnight_not_last_start(self):
        path='/api/it/availability/'
        for mode,method,last in [('advice','online','23:00'),('remote','','22:00'),
                                 ('advice','home','22:00'),('visit','','21:00'),
                                 ('project','online','22:00'),('project','home','21:00')]:
            data=self.client.get(path,{'month':'2030-01','mode':mode,'consultation_mode':method}).json()
            self.assertEqual(data['days']['2030-01-09'][-1],last)
