"""Private, database-backed booking limits shared across both services."""
from datetime import datetime, time, timedelta
import secrets

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.utils import timezone

from .client_auth import digest, email_identity
from .models import Booking, BookingRules, BrowserActivity, ClientIdentity, TransferEvent
from .schedule import MADRID, booking_paused

COOKIE = 'dc_booking_browser'
COOKIE_AGE = 90 * 86400
SALT = 'dc-booking-browser-v1'


def browser_key(request):
    if not hasattr(request, '_booking_browser'):
        try:
            value = signing.loads(request.COOKIES.get(COOKIE, ''), salt=SALT, max_age=COOKIE_AGE)
            if not isinstance(value, str) or len(value) != 43:
                raise signing.BadSignature()
        except (signing.BadSignature, ValueError):
            value = secrets.token_urlsafe(32)
        request._booking_browser = value
    return digest(SALT, request._booking_browser)


def browser_response(request, response):
    browser_key(request)
    response.set_cookie(COOKIE, signing.dumps(request._booking_browser, salt=SALT),
        max_age=COOKIE_AGE, httponly=True, secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE, path='/')
    return response


def error(code):
    return JsonResponse({'ok': False, 'code': code},
        status={'bookingAuth':401, 'bookingBlocked':403, 'bookingReview':403,
                'bookingDaily':429, 'bookingActive':429, 'bookingMoves':429, 'bookingPaused':409}[code])


def request_review(identity, reason, now):
    identity.review_required = True
    identity.review_reason = reason
    identity.review_seen = now
    identity.save(update_fields=['review_required','review_reason','review_seen'])
    return identity, error('bookingReview')


def counts(inquiries, lessons, now, midnight):
    # Lessons added by a weekly series are not requests of the client.
    daily = inquiries.filter(created__gte=midnight).count() + lessons.filter(created__gte=midnight, weekly=False).count()
    active_inquiries = inquiries.exclude(status__in=['cancelled','done'])
    active = active_inquiries.filter(slot__isnull=True).count()
    for start, duration in active_inquiries.filter(slot__start__gte=now-timedelta(days=1)).values_list('slot__start','slot__duration'):
        active += start + timedelta(minutes=duration) > now
    # A whole weekly series counts as one active appointment.
    active += len({('series', series) if series else pk for pk, series, start, duration
                   in lessons.filter(cancelled=False, slot__start__gte=now-timedelta(days=1))
                   .values_list('pk','series','slot__start','slot__duration')
                   if start + timedelta(minutes=duration) > now})
    return daily, active


def check(request, *, moving=False):
    """Call inside atomic(), AFTER locking the shared SchedulePolicy.

    No booking/slot/notice is created until approval. Canonicalization is for
    limits only, never for sharing account data. Cookie is a risk signal,
    not proof of identity. Old bookings are included after migration.
    """
    from itdesk.models import Inquiry
    from django.contrib.auth import get_user_model
    if not get_user_model().objects.filter(pk=request.user.pk, is_active=True,
            is_staff=False, is_superuser=False, email__iexact=request.user.email,
            username=request.user.username).exists():
        return None, error('bookingAuth')
    now = timezone.now()
    if booking_paused(now):
        return None, error('bookingPaused')
    rules, _ = BookingRules.objects.select_for_update().get_or_create(pk=1)
    identity, _ = ClientIdentity.objects.select_for_update().get_or_create(
        email=email_identity(request.user.email.strip().lower()))
    if identity.status == 'blocked':
        return identity, error('bookingBlocked')
    browser = browser_key(request)
    cutoff = now - timedelta(days=1)
    BrowserActivity.objects.filter(seen__lt=cutoff).delete()
    BrowserActivity.objects.update_or_create(browser=browser, identity=identity, defaults={'seen':now})
    approved = bool(identity.review_approved_until and identity.review_approved_until > now)
    if (identity.status != 'trusted'
            and not approved
            and BrowserActivity.objects.filter(browser=browser).count() > rules.browser_accounts):
        return request_review(identity, 'browser', now)
    if identity.review_required:
        return identity, error('bookingReview')
    local = timezone.localtime(now, MADRID)
    midnight = datetime.combine(local.date(), time.min, tzinfo=MADRID)
    trusted = identity.status == 'trusted'
    if moving:
        limit = identity.move_override if identity.move_override is not None else (rules.trusted_moves if trusted else rules.new_moves)
        if TransferEvent.objects.filter(identity=identity, created__gte=midnight).count() >= limit:
            return identity, error('bookingMoves')
        return identity, None
    daily_limit = identity.daily_override if identity.daily_override is not None else (rules.trusted_daily if trusted else rules.new_daily)
    active_limit = identity.active_override if identity.active_override is not None else (rules.trusted_active if trusted else rules.new_active)
    inquiries = Inquiry.objects.filter(client_identity=identity)
    lessons = Booking.objects.filter(client_identity=identity)
    daily, active = counts(inquiries, lessons, now, midnight)
    if daily >= daily_limit:
        return identity, error('bookingDaily')
    if active >= active_limit:
        return identity, error('bookingActive')
    if not trusted and not approved:
        # A cookie can be erased. This shared capacity guard remains in effect
        # across unrelated browsers, networks, and canonical email identities.
        total_daily, total_active = counts(
            Inquiry.objects.filter(client_identity__status='new'),
            Booking.objects.filter(client_identity__status='new'), now, midnight)
        if total_daily >= rules.all_new_daily or total_active >= rules.all_new_active:
            return request_review(identity, 'capacity', now)
    return identity, None


def record_move(identity, kind, reference, previous_start, new_start):
    TransferEvent.objects.create(identity=identity, created=timezone.now(), kind=kind, reference=str(reference),
                                 previous_start=previous_start, new_start=new_start)
