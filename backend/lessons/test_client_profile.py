from datetime import timedelta
import re
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase
from itdesk.models import Inquiry, Service
from .models import BookingRules, ClientProfile
from .schedule import parse_start


class ClientProfileTests(TestCase):
    profile_url = '/api/lessons/profile/'
    address = dict(city='Test city',province='Test province',street='Test street',street_number='12',
                   address_kind='apartment',postal_code='08201',floor='2',door='A',address_extra='Ring')

    def setUp(self):
        cache.clear()
        self.now = parse_start('2030-01-07 10:00')
        clock = patch('django.utils.timezone.now',side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.service = Service.objects.first()

    def login(self,email):
        c = Client(enforce_csrf_checks=True)
        token = c.get('/api/lessons/cabinet/').json()['csrf']
        self.assertEqual(c.post('/api/lessons/login/',{'email':email},HTTP_X_CSRFTOKEN=token).status_code,200)
        code = re.search(r'\b[0-9]{6}\b',mail.outbox[-1].body).group()
        r = c.post('/api/lessons/verify/',{'email':email,'code':code},HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code,200,r.content)
        return c,r.json()['csrf']

    def save(self,c,token,**changes):
        return c.post(self.profile_url,dict(action='save',name='Synthetic',phone='+34 600 000 000',language='es',
            saveAddress='true',**self.address)|changes,HTTP_X_CSRFTOKEN=token)

    def test_profile_owner_csrf_alias_isolation_and_cache(self):
        guest = Client(enforce_csrf_checks=True)
        token = guest.get('/api/lessons/cabinet/').json()['csrf']
        self.assertEqual(self.save(guest,token).status_code,401)
        self.assertEqual(guest.post(self.profile_url).status_code,403)
        c,token = self.login('a.b+client@gmail.com')
        self.assertEqual(c.post(self.profile_url,{'action':'clearAddress'}).status_code,403)
        self.assertEqual(self.save(c,token,email='forged@example.test',owner='999',status='trusted',move_override=999).status_code,200)
        for url in ('/api/lessons/cabinet/','/api/it/mine/','/api/lessons/session/'):
            response = c.get(url)
            self.assertIn('no-store',response['Cache-Control'])
            self.assertEqual(response.json()['email'],'a.b+client@gmail.com')
            self.assertEqual(response.json()['profile']['address'],self.address)
        self.now+=timedelta(minutes=2)
        other,other_token = self.login('ab@googlemail.com')
        self.assertEqual(other.get('/api/lessons/cabinet/').json()['profile']['address'],{})
        self.assertEqual(other.post(self.profile_url,{'action':'clearAddress','owner':ClientProfile.objects.get().owner_id},
                                     HTTP_X_CSRFTOKEN=other_token).status_code,200)
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['profile']['address'],self.address)
        self.assertEqual(c.post('/api/lessons/logout/',HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertNotIn('profile',c.get('/api/lessons/cabinet/').json())
        self.assertNotIn('profile',c.get('/api/it/mine/').json())
        self.assertNotIn('profile',c.get('/api/lessons/session/').json())

    def test_validation_opt_in_and_explicit_clear_address(self):
        c,token = self.login('profile@example.test')
        self.assertEqual(self.save(c,token,phone='+34 123').json()['errors']['phone'],'phone')
        self.assertEqual(self.save(c,token,city='').json()['errors']['city'],'required')
        self.assertEqual(self.save(c,token,address_kind='unknown').json()['errors']['address_kind'],'invalid')
        self.assertEqual(self.save(c,token,language='xx').status_code,400)
        self.assertFalse(ClientProfile.objects.exists())
        self.assertEqual(self.save(c,token,address_kind='house').status_code,200)
        profile=ClientProfile.objects.get()
        self.assertNotIn('floor',profile.address)
        self.assertNotIn('door',profile.address)
        self.assertEqual(self.save(c,token,saveAddress='false',city='X'*500).status_code,200)
        profile.refresh_from_db()
        self.assertEqual(profile.address,{})
        self.assertEqual(self.save(c,token).status_code,200)
        self.assertEqual(c.post(self.profile_url,{'action':'clearAddress'},HTTP_X_CSRFTOKEN=token).status_code,200)
        profile.refresh_from_db()
        self.assertEqual(profile.address,{})
        self.assertEqual(profile.phone,'+34 600 000 000')
        self.assertEqual(profile.name,'Synthetic')

    def book(self,c,token,**changes):
        fields=dict(service=self.service.pk,mode='visit',name='Other name',email='untrusted@example.test',
            details='Task not a profile field',language='en',preferred='2030-01-09 10:00',request_key=uuid4(),**self.address)
        return c.post('/api/it/request-v4/',fields|changes,HTTP_X_CSRFTOKEN=token)

    def test_remember_checked_only_on_success_and_never_mutates_prior_inquiry(self):
        c,token = self.login('remember@example.test')
        denied = self.book(c,token,city='',rememberProfile='true')
        self.assertEqual(denied.status_code,400)
        self.assertFalse(ClientProfile.objects.exists())
        accepted = self.book(c,token,rememberProfile='true')
        self.assertEqual(accepted.status_code,201,accepted.content)
        profile=ClientProfile.objects.get()
        self.assertEqual(profile.name,'Other name')
        self.assertEqual(profile.address,self.address)
        self.assertNotIn('details',c.get('/api/lessons/cabinet/').json()['profile'])
        before=Inquiry.objects.get(ref=accepted.json()['reference'])
        # Explicit profile edits never change an existing booking's name/address.
        self.assertEqual(self.save(c,token,city='New city').status_code,200)
        before.refresh_from_db()
        self.assertEqual(before.city,'Test city')
        self.assertEqual(before.name,'Other name')
        rules=BookingRules.objects.get()
        rules.new_daily=4;rules.new_active=4;rules.save()
        # A normal online request without consent must not change anything.
        accepted=self.book(c,token,mode='remote',preferred='2030-01-10 10:00',name='One-off',rememberProfile='false')
        self.assertEqual(accepted.status_code,201,accepted.content)
        profile.refresh_from_db()
        self.assertEqual(profile.name,'Synthetic')
        self.assertEqual(profile.address['city'],'New city')
        # Remembering the name from an online request must not erase the address.
        accepted=self.book(c,token,mode='remote',preferred='2030-01-11 10:00',name='Online',rememberProfile='true')
        self.assertEqual(accepted.status_code,201,accepted.content)
        profile.refresh_from_db()
        self.assertEqual(profile.name,'Online')
        self.assertEqual(profile.address['city'],'New city')
        self.assertEqual(Inquiry.objects.get(ref=accepted.json()['reference']).city,'')
