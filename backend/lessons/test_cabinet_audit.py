from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
import re
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase
from itdesk.models import Inquiry, Service, ClientReview
from lessons.models import Booking, CalendarSlot, Direction, Review
from lessons.schedule import parse_start

class CabinetExtraAudit(TestCase):
    def setUp(self):
        cache.clear()
        self.now = parse_start('2030-01-07 08:00')
        p=patch('django.utils.timezone.now',side_effect=lambda:self.now)
        p.start()
        self.addCleanup(p.stop)
        self.service=Service.objects.first()
        self.direction=Direction.objects.first()

    def login(self,email):
        c=Client(enforce_csrf_checks=True)
        token=c.get('/api/lessons/cabinet/').json()['csrf']
        r=c.post('/api/lessons/login/',{'email':email},HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code,200)
        code=re.search(r'\b[0-9]{6}\b',mail.outbox[-1].body).group()
        r=c.post('/api/lessons/verify/',{'email':email,'code':code},HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code,200,r.content)
        return c,r.json()['csrf']

    def book_it(self,c,token,start,**extra):
        fields=dict(service=self.service.pk,mode='advice',consultation_mode='online',name='Audit',email='not-my-mail@example.invalid',details='PRIVATE IT',language='en',preferred=start,request_key=uuid4(),**extra)
        return c.post('/api/it/request-v4/',fields,HTTP_X_CSRFTOKEN=token)

    def test_multi_account_isolation_full_otp_and_joint_capacity(self):
        clients=[]
        records=[]
        for i in range(10):
            email=f'audit{i}@example.test'
            c,token=self.login(email)
            clients.append((c,token))
            start=f'2030-01-{8+i:02d} 10:00'
            if i%2==0:
                response=self.book_it(c,token,start)
                self.assertEqual(response.status_code,201,response.content)
                row=Inquiry.objects.get(ref=response.json()['reference'])
                self.assertEqual(row.email,email)
                records.append(('it',str(row.ref)))
            else:
                slot=CalendarSlot.objects.create(start=parse_start(start),duration=60,service='lesson')
                response=c.post('/api/lessons/bookings/',{'direction':self.direction.pk,'slot':slot.pk,'learner':'PRIVATE LESSON'},HTTP_X_CSRFTOKEN=token)
                self.assertEqual(response.status_code,201,response.content)
                row=Booking.objects.get(slot=slot)
                records.append(('lesson',str(row.pk)))
        self.assertEqual(Inquiry.objects.count()+Booking.objects.count(),10)
        for i,(c,token) in enumerate(clients):
            response=c.get('/api/lessons/cabinet/')
            data=response.json()
            self.assertIn('no-store',response['Cache-Control'])
            self.assertEqual([(x['kind'],x['id']) for x in data['items']],[records[i]])
            for j,(kind,ident) in enumerate(records):
                if i==j: continue
                if kind=='it':
                    for action in ('cancel','review'):
                        r=c.post(f'/api/it/{action}/{ident}/',{'text':'Spoof'},HTTP_X_CSRFTOKEN=token)
                        self.assertEqual(r.status_code,404)
                else:
                    for action in ('cancel','move','review'):
                        r=c.post(f'/api/lessons/bookings/{ident}/',{'action':action,'text':'Spoof'},HTTP_X_CSRFTOKEN=token)
                        self.assertEqual(r.status_code,404)
            self.assertEqual(c.post('/api/lessons/logout/').status_code,403)
        self.assertEqual(Inquiry.objects.filter(status='confirmed').count(),5)
        self.assertEqual(Booking.objects.filter(cancelled=False).count(),5)
        self.assertFalse(Review.objects.exists())
        self.assertFalse(ClientReview.objects.exists())
        c,token=self.login('capacity@example.test')
        r=self.book_it(c,token,'2030-01-19 10:00')
        self.assertEqual(r.status_code,403)
        self.assertEqual(r.json()['code'],'bookingReview')
        self.assertEqual(c.get('/api/lessons/cabinet/').json()['items'],[])
        self.assertEqual(Inquiry.objects.count()+Booking.objects.count(),10)
        for c,token in clients:
            self.assertEqual(c.post('/api/lessons/logout/',HTTP_X_CSRFTOKEN=token).status_code,200)
            self.assertEqual(c.get('/api/lessons/cabinet/').json()['items'],[])

    def test_it_cancellation_replay_timing_and_identity(self):
        c,token=self.login('cancel@example.test')
        result=self.book_it(c,token,'2030-01-08 08:00')
        self.assertEqual(result.status_code,201,result.content)
        row=Inquiry.objects.get(ref=result.json()['reference'])
        before=c.get('/api/lessons/cabinet/').json()['items'][0]
        url=f'/api/it/cancel/{row.ref}/'
        self.now += timedelta(microseconds=1)
        self.assertEqual(c.post(url,HTTP_X_CSRFTOKEN=token).json()['code'],'changeTooLate')
        self.now -= timedelta(microseconds=1)
        self.assertEqual(c.post(url,HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertEqual(c.post(url,HTTP_X_CSRFTOKEN=token).status_code,200)
        after=c.get('/api/lessons/cabinet/').json()['items'][0]
        self.assertEqual((before['start'],before['end'],before['duration']),(after['start'],after['end'],after['duration']))
        self.assertEqual(after['status'],'cancelled')
        self.assertFalse(CalendarSlot.objects.exists())
        r=self.book_it(c,token,'2030-01-09 10:00')
        self.assertEqual(r.json()['code'],'bookingDaily')
