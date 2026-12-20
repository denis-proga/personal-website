from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.utils import timezone
from lessons.models import CalendarSlot
from .models import ClientReview, Inquiry, Service


class DeskTests(TestCase):
    def setUp(self):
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
        self.assertEqual(c.post(url,dict(self.fields,city=''),HTTP_X_CSRFTOKEN=data['csrf']).status_code,400)
        self.assertEqual(c.post(url,self.fields,HTTP_X_CSRFTOKEN=data['csrf']).status_code,201)
        self.assertEqual(c.get('/api/it/mine/').json()['items'],[])
        self.assertEqual(Inquiry.objects.get().email,'client@example.test')
        self.service.visible=False
        self.service.save()
        self.assertEqual(c.post(url,self.fields,HTTP_X_CSRFTOKEN=data['csrf']).status_code,400)

    def test_calendar_and_verified_review(self):
        inquiry=Inquiry.objects.create(service=self.service,mode='remote',email='client@example.test',name='Client',language='en',details='PC')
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
        inquiry.status='done';inquiry.save()
        self.assertEqual(self.client.post(url,{'text':'Good'}).status_code,201)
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
        self.assertTrue(inquiry.inquirynotice_set.filter(staff=True).exists())
        self.assertEqual(self.client.get('/api/it/mine/').json()['items'],[])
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
        self.assertTrue(inquiry.inquirynotice_set.filter(staff=True).exists())
        self.assertNotIn(fields['phone'],str(self.client.get('/api/it/').json()))
        self.assertFalse(self.client.get('/api/it/mine/').json()['items'])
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
        self.assertEqual(invalid.json()['errors']['email'],'email')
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
