from datetime import timedelta
import re
from unittest.mock import patch, Mock

from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import LoginCode, LoginThrottle
from .client_auth import email_identity


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', CLIENT_AUTH_DAILY_LIMIT=60)
class ClientAuthTests(TestCase):
    url = '/api/lessons/'
    email = 'alex@example.test'

    def send(self, client=None, email=None, lang='es', **kwargs):
        return (client or self.client).post(self.url+'login/', {
            'email': email or self.email, 'lang': lang}, **kwargs)

    def verify(self, code, client=None, email=None, **kwargs):
        return (client or self.client).post(self.url+'verify/', {
            'email': email or self.email, 'code': code}, **kwargs)

    def issued_code(self):
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group()

    def test_existing_account_preserved_with_scoped_session(self):
        # The pre-existing lesson account ID must remain unchanged.
        username = 'lesson:' + salted_hmac('lesson-user', self.email, algorithm='sha256').hexdigest()
        user = get_user_model().objects.create_user(username=username, email=self.email)
        self.assertEqual(self.send().status_code, 200)
        code = self.issued_code()
        self.assertIn('Código de acceso', mail.outbox[-1].subject)
        self.assertIn(code, mail.outbox[-1].alternatives[0].content)
        self.assertNotEqual(LoginCode.objects.get().digest, code)
        self.assertEqual(self.verify(code).status_code, 200)
        self.assertEqual(int(SessionStore(session_key=self.client.cookies['dc_lessons_sessionid'].value)['_auth_user_id']), user.pk)
        self.assertEqual(self.client.get(self.url+'session/').json()['email'], self.email)
        self.assertEqual(self.client.get('/api/it/mine/').json()['email'], '')
        self.assertEqual(self.verify(code).status_code, 400)
        self.assertEqual(self.client.post(self.url+'logout/').status_code, 200)
        self.assertEqual(self.client.get('/api/it/mine/').json()['email'], '')

    def test_session_binding_and_five_attempts(self):
        self.send()
        code = self.issued_code()
        other = Client()
        self.assertEqual(self.verify(code, other).status_code, 400)
        self.assertEqual(LoginCode.objects.get().attempts, 0)
        incorrect = '111111' if code != '111111' else '222222'
        for _ in range(5):
            self.assertEqual(self.verify(incorrect).status_code, 400)
        self.assertEqual(self.verify(code).status_code, 400)
        self.assertEqual(LoginCode.objects.get().attempts, 5)
        self.assertFalse(get_user_model().objects.exists())

    def test_expiry_and_resend(self):
        self.send()
        old_code = self.issued_code()
        denied = self.send()
        self.assertEqual(denied.status_code, 429)
        self.assertGreater(int(denied['Retry-After']), 0)
        self.assertEqual(len(mail.outbox), 1)
        LoginCode.objects.update(issued=timezone.now()-timedelta(minutes=11))
        self.assertEqual(self.verify(old_code).status_code, 400)
        LoginThrottle.objects.filter(key__startswith='email-minute:').update(until=timezone.now()-timedelta(seconds=1))
        with patch('lessons.client_auth.secrets.randbelow', return_value=345678 if old_code!='345678' else 123456):
            self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.verify(old_code).status_code, 400)
        self.assertEqual(self.verify(self.issued_code()).status_code, 200)

    def test_gmail_alias_sends_share_limits_without_merging_other_domains(self):
        self.assertEqual(email_identity('a.b+tag@googlemail.com'), 'ab@gmail.com')
        self.assertNotEqual(email_identity('a.b+tag@example.test'), email_identity('ab@example.test'))
        self.assertEqual(self.send(email='a.b+tag@gmail.com').status_code, 200)
        self.assertEqual(self.send(Client(), 'ab@googlemail.com').status_code, 429)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(CLIENT_AUTH_DAILY_LIMIT=2)
    def test_global_send_budget_in_database(self):
        self.assertEqual(self.send(email='one@example.test').status_code, 200)
        self.assertEqual(self.send(Client(), 'two@example.test').status_code, 200)
        rows = LoginThrottle.objects.count()
        for i in range(4):
            self.assertEqual(self.send(Client(), f'other{i}@example.test').status_code, 429)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(LoginThrottle.objects.count(), rows)

    def test_provider_failure_consumes_limit_and_removes_code(self):
        with patch('lessons.client_auth.send_code', side_effect=RuntimeError('test provider failure')):
            self.assertEqual(self.send().status_code, 503)
        self.assertFalse(LoginCode.objects.exists())
        self.assertEqual(self.send().status_code, 429)

    def test_inactive_and_admin_accounts_cannot_be_logged_in(self):
        username = 'lesson:' + salted_hmac('lesson-user', self.email, algorithm='sha256').hexdigest()
        user = get_user_model().objects.create_user(username=username, email=self.email, is_active=False)
        self.send()
        self.assertEqual(self.verify(self.issued_code()).status_code, 403)
        self.assertNotIn('_auth_user_id', self.client.session)
        user.is_active = True
        user.is_staff = True
        user.save()
        from lessons.test_clients import Client as FixtureClient
        fixture = FixtureClient();fixture.force_login(user)
        self.client = fixture
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(self.client.post(self.url+'logout/').status_code, 403)
        self.assertEqual(self.client.get('/api/it/mine/').json()['email'], '')

    def test_csrf_and_cache_behavior(self):
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(self.send(c).status_code, 403)
        csrf = c.get(self.url+'session/').json()['csrf']
        response = self.send(c, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        code = self.issued_code()
        self.assertEqual(self.verify(code, c).status_code, 403)
        verified = self.verify(code, c, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(verified.status_code, 200)
        self.assertNotEqual(verified.json()['csrf'], csrf)


@override_settings(EMAIL_BACKEND='core.resend_email.EmailBackend',
                   RESEND_API_KEY='test-not-a-real-key', DEFAULT_FROM_EMAIL='DenisCodes <hello@example.test>')
class ResendTransportTests(TestCase):
    @patch('core.resend_email.requests.post')
    def test_https_transport(self, post):
        post.return_value = Mock(status_code=200, json=lambda: {'id': 'test'})
        msg = EmailMultiAlternatives('Subject', 'Plain', None, ['recipient@example.test'])
        msg.attach_alternative('<p>HTML</p>', 'text/html')
        self.assertEqual(msg.send(), 1)
        args, kwargs = post.call_args
        self.assertEqual(args[0], 'https://api.resend.com/emails')
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer test-not-a-real-key')
        self.assertEqual(kwargs['json']['html'], '<p>HTML</p>')
        self.assertEqual(kwargs['json']['text'], 'Plain')
        self.assertEqual(kwargs['json']['from'], 'DenisCodes <hello@example.test>')
        self.assertFalse(kwargs['allow_redirects'])

    @patch('core.resend_email.requests.post')
    def test_provider_rejection_does_not_log_details(self, post):
        post.return_value = Mock(status_code=429)
        with self.assertRaisesRegex(RuntimeError, '^Resend could not accept the email$'):
            EmailMultiAlternatives('test','body',None,['recipient@example.test']).send()
