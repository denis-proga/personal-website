"""Idempotent Resend transport for the outbox; keep OTP path unchanged."""
import requests
from django.conf import settings
from django.core.mail import EmailMultiAlternatives


class DeliveryError(Exception):
    def __init__(self, code, retryable=False, retry_after=0):
        self.code, self.retryable, self.retry_after = code, retryable, retry_after
        super().__init__(code)


def send_payload(payload, key):
    # In production the scheduler is enabled only with the HTTPS transport.
    # Locmem/console are explicitly supported for isolated/manual testing.
    if settings.EMAIL_BACKEND != 'core.resend_email.EmailBackend':
        try:
            msg = EmailMultiAlternatives(payload['subject'], payload['text'], payload['from'], payload['to'])
            msg.attach_alternative(payload['html'], 'text/html')
            if msg.send() != 1:
                raise RuntimeError
            return 'local'
        except Exception:
            # Generic mail backends cannot promise idempotent retry.
            raise DeliveryError('non_idempotent_transport') from None
    if not settings.RESEND_API_KEY:
        raise DeliveryError('missing_api_key')
    try:
        response = requests.post('https://api.resend.com/emails',
            headers={'Authorization': 'Bearer ' + settings.RESEND_API_KEY, 'Content-Type': 'application/json',
                     'Idempotency-Key': 'deniscodes-mail/' + str(key)},
            json=payload, timeout=(2, 4), allow_redirects=False)
    except requests.RequestException:
        raise DeliveryError('network_uncertain', True) from None
    status = response.status_code
    if 200 <= status < 300:
        try:
            provider_id = response.json().get('id')
        except (ValueError, AttributeError):
            provider_id = None
        if not isinstance(provider_id, str) or not provider_id or len(provider_id) > 100:
            raise DeliveryError('response_uncertain', True)
        return provider_id
    if status in (408, 409, 425, 429) or 500 <= status < 600:
        try:
            delay = min(86400, max(0, int(response.headers.get('Retry-After','0'))))
        except (ValueError, TypeError):
            delay = 0
        raise DeliveryError(f'provider_{status}', True, delay)
    raise DeliveryError(f'provider_{status}')
