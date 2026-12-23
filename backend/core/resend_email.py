"""Django email transport using Resend HTTPS, including multipart OTP mail."""
import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class EmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            if not message.recipients():
                continue
            try:
                self._send(message)
            except Exception:
                if not self.fail_silently:
                    # Do not expose provider details or credentials in logs.
                    raise RuntimeError('Resend could not accept the email') from None
            else:
                sent += 1
        return sent

    def _send(self, message):
        key = settings.RESEND_API_KEY
        if not key:
            raise RuntimeError('Resend API key not configured')
        if message.attachments:
            raise ValueError('Attachments not supported by this transport')
        payload = {'from': message.from_email, 'to': message.to, 'subject': message.subject}
        if message.content_subtype == 'html':
            payload['html'] = message.body
        else:
            payload['text'] = message.body
        for content, mimetype in getattr(message, 'alternatives', []):
            if mimetype == 'text/html':
                payload['html'] = content
            elif mimetype == 'text/plain':
                payload['text'] = content
        for field in ('cc', 'bcc', 'reply_to'):
            if getattr(message, field):
                payload[field] = getattr(message, field)
        response = requests.post(
            'https://api.resend.com/emails',
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
            json=payload, timeout=(3, 10), allow_redirects=False)
        if not 200 <= response.status_code < 300 or not response.json().get('id'):
            raise RuntimeError('Provider rejected the email')
