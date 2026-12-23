"""Shared passwordless identity, isolated per-service browser sessions.

The historical lesson:* account IDs are preserved so existing bookings and
subscriptions remain attached. Gmail aliases share rate limits, but existing
accounts are not silently merged.
"""
from datetime import timedelta
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import LoginCode, LoginThrottle

TTL = 600
COOLDOWN = 60
MAX_ATTEMPTS = 5
SESSION_NONCE = 'client_auth_nonce'
SESSION_SCOPE = 'client_service_scope'


def error(status, code, **data):
    return JsonResponse({'ok': False, 'code': code, **data}, status=status)


def owner(request):
    user = request.user
    return (user.is_authenticated and user.is_active and not user.is_staff
            and not user.is_superuser and user.username.startswith('lesson:') and '@' in user.email
            and getattr(request, 'client_scope', None) in ('it','lessons')
            and request.session.get(SESSION_SCOPE) == request.client_scope)


def clean_email(request):
    email = request.POST.get('email', '').strip().lower()
    if len(email) > 254:
        return ''
    try:
        validate_email(email)
    except ValidationError:
        return ''
    return email


def email_identity(email):
    """Conservative canonical key for abuse control, not account ownership."""
    local, domain = email.rsplit('@', 1)
    if domain in ('gmail.com', 'googlemail.com'):
        return local.split('+', 1)[0].replace('.', '') + '@gmail.com'
    return email


def digest(salt, value):
    return salted_hmac(salt, value, algorithm='sha256').hexdigest()


def nonce(request):
    value = request.session.get(SESSION_NONCE)
    if not value:
        value = secrets.token_urlsafe(32)
        request.session[SESSION_NONCE] = value
    return value


def reserve_send(email, session_nonce, now, browser):
    """Called under a transaction. Counters survive processes and restarts.

    The common budget row is locked first, serializing concurrent sends and
    bounding provider consumption even when a visitor rotates IP or email.
    """
    identity = digest('client-auth-email-limit', email_identity(email))
    session_key = digest('client-auth-session-limit', session_nonce)
    specs = [
        ('global', 86400, settings.CLIENT_AUTH_DAILY_LIMIT),
        ('email-day:' + identity, 86400, 5),
        ('email-minute:' + identity, COOLDOWN, 1),
        ('session:' + session_key, 3600, 10),
        ('browser-send:' + browser, 3600, 10),
    ]
    rows = []
    for key, period, limit in specs:
        row, _ = LoginThrottle.objects.select_for_update().get_or_create(
            key=key, defaults={'until': now + timedelta(seconds=period)})
        if row.until <= now:
            row.count = 0
            row.until = now + timedelta(seconds=period)
        if row.count >= limit:
            return int((row.until - now).total_seconds()) + 1
        rows.append(row)
    for row in rows:
        row.count += 1
        row.save(update_fields=['count', 'until'])
    # Bounded retention; expired buckets and OTPs have no ongoing use.
    LoginThrottle.objects.filter(until__lt=now - timedelta(days=1)).delete()
    LoginCode.objects.filter(issued__lt=now - timedelta(days=1)).delete()
    return 0


COPY = {
    'ru': ('Код для входа', 'Ваш код подтверждения', 'Действует 10 минут. Никому не сообщайте код.', 'Если вы не запрашивали код, просто проигнорируйте это письмо.'),
    'uk': ('Код для входу', 'Ваш код підтвердження', 'Діє 10 хвилин. Нікому не повідомляйте код.', 'Якщо ви не запитували код, просто проігноруйте цей лист.'),
    'en': ('Sign-in code', 'Your verification code', 'Valid for 10 minutes. Do not share this code.', 'If you did not request a code, you can ignore this email.'),
    'es': ('Código de acceso', 'Tu código de verificación', 'Válido durante 10 minutos. No compartas el código.', 'Si no has solicitado un código, ignora este correo.'),
    'de': ('Anmeldecode', 'Ihr Bestätigungscode', '10 Minuten gültig. Geben Sie den Code nicht weiter.', 'Wenn Sie keinen Code angefordert haben, ignorieren Sie diese E-Mail.'),
}


def send_code(email, code, lang, scope='it'):
    subject, heading, validity, ignore = COPY.get(lang, COPY['en'])
    plain = f'{heading}\n\n{code}\n\n{validity}\n{ignore}\n\nDenisCodes'
    # Only generated digits and static translations are interpolated.
    from .mail_templates import COPY as MAIL_COPY
    section = MAIL_COPY.get(lang,MAIL_COPY['en'])['service'][scope=='lessons']
    base,panel,line,ink,muted,accent = ('#faf8f3','#fffefa','#c9ccc4','#172e24','#567064','#315c49') if scope=='lessons' else ('#151917','#202623','#48504a','#f4f3ed','#b9bcb7','#ffaf69')
    plain = section + '\n\n' + plain
    html = f"""<div style="background:{base};padding:28px 16px;color:{ink};font-family:Arial,sans-serif">
      <div style="max-width:480px;margin:auto;background:{panel};border:1px solid {line};border-radius:14px;padding:24px">
        <p style="font-weight:bold;color:{accent};margin:0 0 4px">DenisCodes</p><p style="font-size:13px;color:{muted};margin:0 0 24px">{section}</p>
        <h1 style="font-size:23px;margin:0 0 20px">{heading}</h1>
        <div style="background:{base};border:1px solid {line};border-radius:10px;padding:20px;text-align:center;font-size:30px;font-weight:bold;letter-spacing:5px;color:{accent}">{code}</div>
        <p style="line-height:1.55">{validity}</p>
        <p style="line-height:1.55;color:{muted};font-size:14px">{ignore}</p>
      </div></div>"""
    message = EmailMultiAlternatives(f'DenisCodes · {subject}', plain, None, [email])
    message.attach_alternative(html, 'text/html')
    if message.send() != 1:
        raise RuntimeError('Email was not accepted')


@never_cache
@require_POST
def request_code(request):
    if request.user.is_authenticated:
        return error(403, 'sessionChanged')
    email = clean_email(request)
    if not email:
        return error(400, 'invalidEmail')
    from .booking_protection import browser_key, browser_response
    now = timezone.now()
    session_nonce = nonce(request)
    code = f'{secrets.randbelow(1000000):06d}'
    session_digest = digest('client-auth-session', session_nonce)
    code_digest = digest('client-auth-code', email + ':' + session_nonce + ':' + code)
    with transaction.atomic():
        retry = reserve_send(email, session_nonce, now, browser_key(request))
        if retry:
            # Do not persist empty buckets for rejected requests.
            transaction.set_rollback(True)
            response = error(429, 'rate', retryAfter=retry)
            response['Retry-After'] = str(retry)
            return browser_response(request, response)
        LoginCode.objects.update_or_create(email=email, defaults={
            'issued': now, 'attempts': 0, 'digest': code_digest, 'session_digest': session_digest})
    try:
        send_code(email, code, request.POST.get('lang', 'en'), request.client_scope)
    except Exception:
        # Keep the send budget consumed even if the provider is unavailable.
        # Avoid logging email addresses, codes, raw provider errors or keys.
        LoginCode.objects.filter(pk=email, digest=code_digest).delete()
        return browser_response(request, error(503, 'mailUnavailable'))
    return browser_response(request, JsonResponse({'ok': True, 'retryAfter': COOLDOWN, 'expiresIn': TTL}))


@never_cache
@require_POST
@transaction.atomic
def verify(request):
    if request.user.is_authenticated:
        return error(400, 'invalidCode') if owner(request) else error(403, 'sessionChanged')
    email = clean_email(request)
    session_nonce = request.session.get(SESSION_NONCE, '')
    code = request.POST.get('code', '')
    record = LoginCode.objects.select_for_update().filter(pk=email).first()
    if (not record or not session_nonce or not record.session_digest
            or not constant_time_compare(record.session_digest, digest('client-auth-session', session_nonce))
            or record.issued <= timezone.now() - timedelta(seconds=TTL)
            or record.attempts >= MAX_ATTEMPTS):
        return error(400, 'invalidCode')
    if (len(code) != 6 or not code.isascii() or not code.isdigit()
            or not constant_time_compare(record.digest, digest('client-auth-code', email + ':' + session_nonce + ':' + code))):
        record.attempts += 1
        record.save(update_fields=['attempts'])
        return error(400, 'invalidCode')
    # Consume before issuing the authenticated session; replay cannot succeed.
    record.delete()
    key = 'lesson:' + digest('lesson-user', email)
    user, created = get_user_model().objects.get_or_create(username=key, defaults={'email': email})
    if not user.is_active or user.is_staff or user.is_superuser or user.email.lower() != email:
        return error(403, 'accessDenied')
    if created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    request.session.pop(SESSION_NONCE, None)
    login(request, user)
    request.session[SESSION_SCOPE] = request.client_scope
    from .models import ClientIdentity
    ClientIdentity.objects.get_or_create(email=email_identity(email))
    from .booking_protection import browser_response
    return browser_response(request, session_response(request))


def session_response(request):
    return JsonResponse({'ok': True, 'csrf': get_token(request)})


@never_cache
@require_POST
def sign_out(request):
    if request.user.is_authenticated and not owner(request):
        return error(403, 'accessDenied')
    logout(request)
    return session_response(request)
