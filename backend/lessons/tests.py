from datetime import timedelta
import re
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import Booking, CalendarSlot, Direction, Review


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LessonsTests(TestCase):
    base = '/api/lessons/'

    def setUp(self):
        self.direction = Direction.objects.get(source='de', target='es')
        start = (timezone.now() + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)
        self.slot = CalendarSlot.objects.create(start=start, service='lesson', open=True)
        self.other = CalendarSlot.objects.create(start=start+timedelta(minutes=30), service='lesson', open=True)
        self.it = CalendarSlot.objects.create(start=start+timedelta(minutes=60), service='it', open=True)

    def signin(self, client, email):
        self.assertEqual(client.post(self.base+'login/', {'email':email}).status_code, 200)
        code = re.search(r'\d{6}',mail.outbox[-1].body).group()
        self.assertEqual(client.post(self.base+'verify/', {'email':email,'code':code}).status_code, 200)
        self.assertEqual(client.post(self.base+'verify/', {'email':email,'code':code}).status_code, 400)

    def test_published_pairs_are_directional(self):
        response = self.client.get(self.base).json()
        for source in ('de', 'ru', 'en'):
            self.assertEqual(len([d for d in response['directions'] if d['source']==source]),4)
        self.direction.visible = False
        self.direction.save()
        pairs = self.client.get(self.base).json()['directions']
        self.assertFalse(any(d['id']==self.direction.pk for d in pairs))
        self.assertNotIn(self.it.pk,[s['id'] for s in response['slots']])

    def test_family_booking_conflicts_ownership_and_moderation(self):
        fields = {'learner':'Child','child':'true','direction':self.direction.pk,'slot':self.slot.pk}
        self.assertEqual(self.client.post(self.base+'bookings/', fields).status_code,401)
        self.signin(self.client,'parent@example.test')
        self.assertEqual(self.client.post(self.base+'bookings/', fields).status_code,201)
        second = Client()
        self.signin(second,'other@example.test')
        self.assertEqual(second.post(self.base+'bookings/', fields).status_code,409)
        b = Booking.objects.get()
        url = f'{self.base}bookings/{b.pk}/'
        self.assertEqual(second.post(url, {'action':'cancel'}).status_code,404)
        self.assertEqual(self.client.post(url, {'action':'move','slot':self.it.pk}).status_code,409)
        self.assertEqual(self.client.post(url, {'action':'move','slot':self.other.pk}).status_code,200)
        self.assertEqual(self.client.post(url, {'action':'review','text':'Good'}).status_code,400)
        self.assertEqual(self.client.post(url, {'action':'cancel'}).status_code,200)
        self.assertEqual(second.post(self.base+'bookings/', fields).status_code,201)
        CalendarSlot.objects.filter(pk=self.slot.pk).update(start=timezone.now()-timedelta(hours=1))
        url=f"{self.base}bookings/{Booking.objects.get(cancelled=False).pk}/"
        payload={'action':'review','text':'Good','rating':'5','consent':'true','displayMode':'anonymous'}
        self.assertEqual(second.post(url, payload).status_code,400)
        Booking.objects.filter(cancelled=False).update(completed=True)
        self.assertEqual(second.post(url, payload).status_code,201)
        self.assertEqual(self.client.get(self.base).json()['reviews'],[])
        Review.objects.update(published=True)
        self.assertEqual(self.client.get(self.base).json()['reviews'],['Good'])
        call_command('send_lesson_mail')
        count = len(mail.outbox)
        call_command('send_lesson_mail')
        self.assertEqual(len(mail.outbox),count)

    def test_csrf_required(self):
        strict = Client(enforce_csrf_checks=True)
        fields={'email':'visitor@example.test','text':'Hello'}
        self.assertEqual(strict.post(self.base+'feedback/',fields).status_code,403)
        token = strict.get(self.base+'session/').json()['csrf']
        self.assertEqual(strict.post(self.base+'feedback/',fields,HTTP_X_CSRFTOKEN=token).status_code,200)

    def test_long_it_visit_blocks_intersecting_lesson(self):
        from django.core.exceptions import ValidationError
        start = self.slot.start + timedelta(days=1)
        CalendarSlot.objects.create(start=start, duration=180, service='it')
        with self.assertRaises(ValidationError):
            CalendarSlot.objects.create(start=start+timedelta(minutes=135), service='lesson', duration=45)
        CalendarSlot.objects.create(start=start+timedelta(minutes=180), service='lesson')
