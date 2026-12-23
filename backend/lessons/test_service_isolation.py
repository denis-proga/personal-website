"""Actual independent OTP flows, cookies, service data and shared protection."""
import re
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase
from django.utils import timezone
from core.client_cookies import scoped_cookie
from itdesk.models import Inquiry, Service
from .models import Booking, CalendarSlot, Direction, ClientProfile, LessonClientProfile, LoginThrottle
from .schedule import parse_start


class ServiceIsolationTests(TestCase):
    def sign_in(self, client, scope, email):
        path = f'/api/{scope}/'
        csrf = client.get(path+'cabinet/').json()['csrf']
        response = client.post(path+'login/',{'email':email},HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code,200,response.content)
        code = re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group()
        response = client.post(path+'verify/',{'email':email,'code':code},HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code,200,response.content)
        return response.json()['csrf']

    def test_two_emails_independent_csrf_profile_logout_and_records(self):
        c = Client(enforce_csrf_checks=True)
        a = self.sign_in(c,'it','work@example.test')
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['email'],'')
        b = self.sign_in(c,'lessons','personal@example.test')
        self.assertNotEqual(a,b)
        self.assertEqual(c.cookies['dc_it_sessionid']['path'],'/api/it/')
        self.assertEqual(c.cookies['dc_lessons_sessionid']['path'],'/api/lessons/')
        self.assertTrue(c.cookies['dc_it_sessionid']['httponly'])
        work = get_user_model().objects.get(email='work@example.test')
        personal = get_user_model().objects.get(email='personal@example.test')
        # Include appointments on both sides for BOTH identities.
        for i,user in enumerate((work,personal)):
            Inquiry.objects.create(service=Service.objects.first(),name='IT'+str(i),email=user.email,details='Private IT',language='en',mode='remote')
            slot=CalendarSlot.objects.create(start=parse_start(f'2030-01-0{8+i} 10:00'),service='lesson')
            Booking.objects.create(owner=user,slot=slot,direction=Direction.objects.first(),learner='Learner'+str(i))
        it=c.get('/api/it/cabinet/').json()
        lessons=c.get('/api/lessons/cabinet/').json()
        self.assertEqual((it['scope'],it['email'],[x['name'] for x in it['items']]),('it',work.email,['IT0']))
        self.assertEqual((lessons['scope'],lessons['email'],[x['learner'] for x in lessons['items']]),('lessons',personal.email,['Learner1']))
        self.assertEqual(c.post('/api/it/profile/',{'action':'save','saveAddress':'false'},HTTP_X_CSRFTOKEN=b).status_code,403)
        self.assertEqual(c.post('/api/it/profile/',{'action':'save','saveAddress':'false','name':'Work'},HTTP_X_CSRFTOKEN=a).status_code,200)
        self.assertEqual(c.post('/api/lessons/profile/',{'action':'save','saveAddress':'false','name':'Personal'},HTTP_X_CSRFTOKEN=b).status_code,200)
        self.assertEqual(c.post('/api/it/logout/',HTTP_X_CSRFTOKEN=a).status_code,200)
        self.assertEqual(c.get('/api/it/cabinet/').json()['email'],'')
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['email'],personal.email)
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['name'],'Personal')
        self.assertEqual(c.post('/api/lessons/logout/',HTTP_X_CSRFTOKEN=b).status_code,200)

    def test_same_email_keeps_one_account_but_separate_profile_no_address(self):
        c=Client(enforce_csrf_checks=True)
        a=self.sign_in(c,'it','same@example.test')
        # The resend cooldown remains shared between the two services.
        csrf=c.get('/api/lessons/cabinet/').json()['csrf']
        self.assertEqual(c.post('/api/lessons/login/',{'email':'same@example.test'},HTTP_X_CSRFTOKEN=csrf).status_code,429)
        LoginThrottle.objects.filter(key__startswith='email-minute:').update(until=timezone.now()-timedelta(seconds=1))
        b=self.sign_in(c,'lessons','same@example.test')
        self.assertEqual(get_user_model().objects.filter(email='same@example.test').count(),1)
        fields=dict(action='save',saveAddress='true',name='IT Name',city='City',province='Province',street='Street',street_number='1',address_kind='house')
        self.assertEqual(c.post('/api/it/profile/',fields,HTTP_X_CSRFTOKEN=a).status_code,200)
        self.assertEqual(c.post('/api/lessons/profile/',fields,HTTP_X_CSRFTOKEN=b).status_code,400)
        self.assertEqual(c.post('/api/lessons/profile/',dict(action='save',saveAddress='false',name='Lesson Name'),HTTP_X_CSRFTOKEN=b).status_code,200)
        self.assertEqual(c.get('/api/lessons/session/').json()['profile']['name'],'Lesson Name')
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['profile']['address'],{})
        self.assertEqual(c.get('/api/it/mine/').json()['profile']['address']['street'],'Street')
        self.assertEqual(c.get('/api/it/cabinet/').json()['name'],'IT Name')

    def test_wrong_service_code_and_cookie_not_accepted(self):
        c=Client(enforce_csrf_checks=True)
        a=c.get('/api/it/cabinet/').json()['csrf']
        b=c.get('/api/lessons/cabinet/').json()['csrf']
        email='client@example.test'
        self.assertEqual(c.post('/api/it/login/',{'email':email},HTTP_X_CSRFTOKEN=a).status_code,200)
        code=re.search(r'\b[0-9]{6}\b',mail.outbox[-1].body).group()
        self.assertEqual(c.post('/api/lessons/verify/',{'email':email,'code':code},HTTP_X_CSRFTOKEN=b).status_code,400)
        self.assertEqual(c.post('/api/it/verify/',{'email':email,'code':code},HTTP_X_CSRFTOKEN=a).status_code,200)
        c.cookies['dc_lessons_sessionid']=c.cookies['dc_it_sessionid'].value
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['email'],'')
        admin=get_user_model().objects.create_superuser('admin',password='test')
        c.force_login(admin)
        self.assertEqual(c.get('/admin/').status_code,200)
        self.assertEqual(c.get('/api/it/cabinet/').json()['email'],email)
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['email'],'')

    def test_browser_otp_budget_shared_across_scopes(self):
        c=Client(enforce_csrf_checks=True)
        for i in range(10):
            scope='it' if i%2==0 else 'lessons'
            path=f'/api/{scope}/'
            token=c.get(path+'cabinet/').json()['csrf']
            self.assertEqual(c.post(path+'login/',{'email':f'number{i}@example.test'},HTTP_X_CSRFTOKEN=token).status_code,200)
        token=c.get('/api/lessons/cabinet/').json()['csrf']
        self.assertEqual(c.post('/api/lessons/login/',{'email':'extra@example.test'},HTTP_X_CSRFTOKEN=token).status_code,429)
        self.assertEqual(len(mail.outbox),10)

    def test_existing_lesson_contacts_migrated_without_address(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        from types import SimpleNamespace
        a=get_user_model().objects.create_user('old',email='old@example.test')
        b=get_user_model().objects.create_user('it-only',email='it@example.test')
        address={'street':'Private street','city':'Private city'}
        for owner in (a,b):
            ClientProfile.objects.create(owner=owner,name='Existing contact',phone='+34 600 000 000',language='es',address=address)
        slot=CalendarSlot.objects.create(start=parse_start('2030-01-09 10:00'),service='lesson')
        Booking.objects.create(owner=a,slot=slot,direction=Direction.objects.first(),learner='Existing learner')
        migration=import_module('lessons.migrations.0012_lessonclientprofile')
        migration.preserve_existing_lesson_contacts(apps,SimpleNamespace(connection=connection))
        lesson=LessonClientProfile.objects.get(owner=a)
        self.assertEqual((lesson.name,lesson.phone,lesson.language),('Existing contact','+34 600 000 000','es'))
        self.assertFalse(LessonClientProfile.objects.filter(owner=b).exists())
        self.assertEqual(ClientProfile.objects.get(owner=a).address,address)
        lesson.name='Changed'
        lesson.save()
        migration.preserve_existing_lesson_contacts(apps,SimpleNamespace(connection=connection))
        self.assertEqual(LessonClientProfile.objects.get(owner=a).name,'Changed')
