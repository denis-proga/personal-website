"""Public review projection and authenticated, appointment-bound submissions."""
from datetime import timedelta
import hashlib
import re
import unicodedata

from django.db import transaction
from django.db.models import Count
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .client_auth import owner, digest, email_identity
from .models import Booking, ClientIdentity, LoginThrottle, Review
from .schedule import policy, end_of

REVIEW_VERSION = 1
# Half-star steps, as strings: the same spelling is used in forms, URLs and JSON keys.
HALF_RATINGS = tuple(str(n / 2).removesuffix('.0') for n in range(2, 11))
PAGE_SIZE = 4
ATTEMPTS_PER_MINUTE = 5
PRIVATE = re.compile(r'https?://|www\.|[\w.%+\-]+@[\w.\-]+\.[a-z]{2,}|(?<!\w)\+?\d(?:[\s().\-]*\d){7,}(?!\w)', re.I)


def response_error(code, status):
    return JsonResponse({'code': code}, status=status)


def eligible_it(inquiry, now):
    return (inquiry.status == 'done' and inquiry.email_verified and inquiry.mode != 'callback'
            and (not inquiry.slot_id or end_of(inquiry.slot.start, inquiry.slot.duration) <= now))


def eligible_lesson(booking, now):
    return (booking.completed and not booking.cancelled
            and end_of(booking.appointment_start, booking.appointment_duration) <= now)


def review_blocked(user):
    return ClientIdentity.objects.filter(email=email_identity(user.email.lower()), reviews_blocked=True).exists()


def review_state(review):
    return review.state if review is not None else ''


def fingerprint(text):
    return hashlib.sha256(' '.join(unicodedata.normalize('NFKC', text).casefold().split()).encode()).hexdigest()


def validate_submission(data):
    rating = data.get('rating', '')
    name = data.get('displayName', '').strip()
    text = data.get('text', '').strip()
    if rating not in HALF_RATINGS or not 1 <= len(text) <= 1500:
        return None, 'reviewInvalid'
    if data.get('consent') != 'true' or data.get('displayMode') not in ('name', 'anonymous'):
        return None, 'reviewInvalid'
    if data['displayMode'] == 'anonymous':
        name = ''
    elif not name or len(name) > 80 or any(c in name for c in '\r\n\t'):
        return None, 'reviewInvalid'
    if PRIVATE.search(unicodedata.normalize('NFKC', text + ' ' + name)):
        return None, 'reviewPrivacy'
    return dict(rating=float(rating), display_name=name, text=text, fingerprint=fingerprint(text)), None


def submit_review(request, appointment, kind):
    """Call under the schedule lock and transaction, after exact ownership lookup.

    Both services share the identity lock and throttle. Never auto-publish,
    never replace an existing review (including hidden/legacy rows).
    """
    from itdesk.models import ClientReview
    now = timezone.now()
    identity, _ = ClientIdentity.objects.select_for_update().get_or_create(email=email_identity(request.user.email.lower()))
    if identity.reviews_blocked:
        return response_error('reviewBlocked', 403)
    model, field, eligible = ((ClientReview, 'inquiry', eligible_it) if kind == 'it'
                              else (Review, 'booking', eligible_lesson))
    lookup = {field: appointment}
    if not eligible(appointment, now):
        return response_error('reviewNotCompleted', 400)
    if model.objects.filter(**lookup).exists():
        return response_error('reviewExists', 409)
    key = 'reviews:' + digest('client-review-limit', identity.email)
    bucket, _ = LoginThrottle.objects.select_for_update().get_or_create(
        key=key, defaults={'until': now + timedelta(minutes=1)})
    if bucket.until <= now:
        bucket.count = 0
        bucket.until = now + timedelta(minutes=1)
    if bucket.count >= ATTEMPTS_PER_MINUTE:
        result = response_error('reviewRate', 429)
        result['Retry-After'] = str(max(1, int((bucket.until - now).total_seconds()) + 1))
        return result
    bucket.count += 1
    bucket.save(update_fields=['count', 'until'])
    values, error = validate_submission(request.POST)
    if error:
        return response_error(error, 400)
    # The unique relation is a second line of protection, even if another
    # caller does not participate in the schedule lock.
    _, created = model.objects.get_or_create(**lookup, defaults=values)
    if not created:
        return response_error('reviewExists', 409)
    from .notifications import queue_review
    queue_review('it' if kind=='it' else 'lessons', appointment)
    return JsonResponse({'ok': True, 'state': 'pending'}, status=201)


@never_cache
@require_POST
@transaction.atomic
def submit_it(request, ref):
    from itdesk.models import Inquiry
    if not owner(request):
        return response_error('reviewAuth', 401)
    policy(lock=True)
    item = Inquiry.objects.select_for_update().filter(ref=ref, email=request.user.email.lower()).first()
    if not item:
        return response_error('reviewNotFound', 404)
    return submit_review(request, item, 'it')


@never_cache
@require_POST
@transaction.atomic
def submit_lesson(request, pk):
    if not owner(request):
        return response_error('reviewAuth', 401)
    policy(lock=True)
    item = Booking.objects.select_for_update().filter(pk=pk, owner=request.user).first()
    if not item:
        return response_error('reviewNotFound', 404)
    return submit_review(request, item, 'lesson')


def published(kind):
    from itdesk.models import ClientReview
    if kind == 'it':
        qs = ClientReview.objects.filter(inquiry__status='done', inquiry__email_verified=True).exclude(inquiry__mode='callback')
    elif kind == 'lesson':
        qs = Review.objects.filter(booking__completed=True, booking__cancelled=False)
    else:
        raise ValueError('Unknown review kind')
    return qs.filter(published=True, rating__range=(1, 5), created__isnull=False, moderation_reason='')


def rating_key(value):
    return str(int(value)) if value == int(value) else str(value)


def review_distribution(qs):
    distribution = {key: 0 for key in HALF_RATINGS}
    for row in qs.values('rating').annotate(count=Count('pk')):
        key = rating_key(row['rating'])
        if key in distribution:  # ignore values that bypassed validation
            distribution[key] = row['count']
    total = sum(distribution.values())
    average = sum(float(n)*count for n, count in distribution.items()) / total if total else None
    return distribution, total, average


def public_review_items(qs, kind, order, start, stop):
    format_field = 'inquiry__mode' if kind == 'it' else 'booking__direction__target'
    entries = qs.order_by(*order).values('pk', 'rating', 'text', 'display_name', 'created', format_field)[start:stop]
    return [{'id': row['pk'], 'rating': row['rating'], 'text': row['text'], 'name': row['display_name'],
             'date': row['created'].isoformat(), 'format': row[format_field]} for row in entries]


@never_cache
@require_GET
def public_reviews(request, kind):
    qs = published(kind)
    format_field = 'inquiry__mode' if kind == 'it' else 'booking__direction__target'
    valid_formats = ('remote', 'visit', 'advice', 'project') if kind == 'it' else ('ru', 'uk', 'en', 'es', 'de')
    rating, form, sort = (request.GET.get(key, default) for key, default in
                          [('rating', ''), ('format', ''), ('sort', 'recent')])
    page = request.GET.get('page', '1')
    if (rating not in ('', *HALF_RATINGS) or form not in ('', *valid_formats)
            or sort not in ('recent', 'low', 'high') or not re.fullmatch(r'[1-9][0-9]{0,5}', page)):
        return response_error('reviewInvalid', 400)
    distribution, total, average = review_distribution(qs)
    if rating:
        qs = qs.filter(rating=float(rating))
    if form:
        qs = qs.filter(**{format_field: form})
    count = qs.count()
    pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(int(page), pages)
    order = {'recent': ('-created', '-pk'), 'low': ('rating', '-created', '-pk'),
             'high': ('-rating', '-created', '-pk')}[sort]
    return JsonResponse({'version': REVIEW_VERSION, 'count': count, 'total': total, 'average': average,
        'distribution': distribution, 'page': page, 'pages': pages,
        'items': public_review_items(qs, kind, order, (page-1)*PAGE_SIZE, page*PAGE_SIZE)})
