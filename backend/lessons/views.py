from datetime import timedelta
import secrets

from django.contrib.auth import get_user_model, login, logout
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Booking, CalendarSlot, Direction, Feedback, LoginCode, MailNotice, Review, Subscription


def error(status):
    return JsonResponse({'ok': False}, status=status)


def owner(request):
    return request.user.is_authenticated and request.user.username.startswith('lesson:')


def available():
    return CalendarSlot.objects.filter(service='lesson', open=True, start__gt=timezone.now()).exclude(
        bookings__in=Booking.objects.filter(cancelled=False)).order_by('start')


@never_cache
@require_GET
def catalog(request):
    dirs = Direction.objects.filter(visible=True).prefetch_related('exercises').order_by('source', 'target')
    return JsonResponse({
        'directions': [dict(id=d.pk, source=d.source, target=d.target, intro=d.introduction,
            exercises=[dict(kind=e.kind, audience=e.audience, prompt=e.prompt, image=e.image_url, choices=e.options(), answer=e.answer, explanation=e.explanation)
                       for e in d.exercises.all() if e.visible]) for d in dirs],
        'slots': list(available().values('id', 'start', 'duration')[:250]),
        'reviews': list(Review.objects.filter(published=True).order_by('-pk').values_list('text', flat=True)[:30]),
    })


@never_cache
@require_GET
def session_info(request):
    data = {'csrf': get_token(request), 'email': '', 'bookings': []}
    if owner(request):
        data.update(email=request.user.email, subscribed=Subscription.objects.filter(owner=request.user, subscribed=True).exists())
        for b in Booking.objects.filter(owner=request.user).select_related('direction', 'slot', 'review').order_by('-slot__start'):
            data['bookings'].append(dict(id=b.pk, learner=b.learner, start=b.slot.start, duration=b.slot.duration, source=b.direction.source,
                target=b.direction.target, cancelled=b.cancelled, notes=b.notes, reviewed=hasattr(b, 'review')))
    return JsonResponse(data)


def clean_email(request):
    email = request.POST.get('email', '').strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return ''
    return email if len(email) <= 254 else ''


def throttled(request, action, limit):
    key = f'lessons:{action}:{request.META.get("REMOTE_ADDR", "")}'
    cache.add(key, 0, timeout=600)
    return cache.incr(key) > limit


@require_POST
def request_code(request):
    email = clean_email(request)
    if not email:
        return error(400)
    if throttled(request, 'mail', 30):
        return error(429)
    now = timezone.now()
    code = f'{secrets.randbelow(1000000):06d}'
    with transaction.atomic():
        obj, created = LoginCode.objects.select_for_update().get_or_create(email=email, defaults={'issued': now})
        if not created and obj.issued > now - timedelta(seconds=60):
            return error(429)
        obj.issued, obj.attempts = now, 0
        obj.digest = salted_hmac('lessons-code', email + code).hexdigest()
        obj.save()
    try:
        send_mail('DenisCodes · Login code', f'{code}\n\nDenisCodes · 10 min', None, [email])
    except Exception:
        LoginCode.objects.filter(pk=email, digest=obj.digest).delete()
        return error(503)
    return JsonResponse({'ok': True})


@require_POST
@transaction.atomic
def verify(request):
    email = clean_email(request)
    record = LoginCode.objects.select_for_update().filter(pk=email).first()
    if not record or record.issued < timezone.now() - timedelta(minutes=10) or record.attempts >= 5:
        return error(400)
    digest = salted_hmac('lessons-code', email + request.POST.get('code', '')).hexdigest()
    if not constant_time_compare(record.digest, digest):
        record.attempts += 1
        record.save(update_fields=['attempts'])
        return error(400)
    record.delete()
    key = 'lesson:' + salted_hmac('lesson-user', email, algorithm='sha256').hexdigest()
    user, created = get_user_model().objects.get_or_create(username=key, defaults={'email': email})
    if not user.is_active or user.is_staff or user.is_superuser:
        return error(403)
    if created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    login(request, user)
    return session_response(request)


def session_response(request):
    return JsonResponse({'ok': True, 'csrf': get_token(request)})


@require_POST
def sign_out(request):
    logout(request)
    return session_response(request)


def notify(booking, kind):
    now = timezone.now()
    MailNotice.objects.filter(booking=booking, sent=None).delete()
    MailNotice.objects.create(booking=booking, kind=kind, scheduled=now)
    when = booking.slot.start - timedelta(days=1)
    if kind != 'cancelled' and when > now:
        MailNotice.objects.create(booking=booking, kind='reminder', scheduled=when)


def selected_slot(request):
    return available().select_for_update().filter(pk=numeric(request, 'slot')).first()


def numeric(request, field):
    value = request.POST.get(field, '')
    return int(value) if value.isascii() and value.isdigit() and len(value) < 12 else 0


@require_POST
def book(request):
    if not owner(request):
        return error(401)
    learner = request.POST.get('learner', '').strip()
    if not learner or len(learner) > 80:
        return error(400)
    try:
        with transaction.atomic():
            direction = Direction.objects.filter(pk=numeric(request, 'direction'), visible=True).first()
            slot = selected_slot(request)
            if not direction or not slot:
                return error(409)
            b = Booking.objects.create(owner=request.user, direction=direction, slot=slot, learner=learner,
                                       child=request.POST.get('child') == 'true')
            notify(b, 'confirmed')
    except IntegrityError:
        return error(409)
    return JsonResponse({'ok': True}, status=201)


@require_POST
@transaction.atomic
def manage_booking(request, pk):
    if not owner(request):
        return error(401)
    b = Booking.objects.select_for_update().filter(pk=pk, owner=request.user, cancelled=False).first()
    if not b:
        return error(404)
    action = request.POST.get('action')
    if action == 'review':
        text = request.POST.get('text', '').strip()
        if b.slot.start + timedelta(minutes=b.slot.duration) > timezone.now() or not 1 <= len(text) <= 1500:
            return error(400)
        _, created = Review.objects.get_or_create(booking=b, defaults={'text': text})
        if not created:
            return error(409)
    elif b.slot.start <= timezone.now():
        return error(409)
    elif action == 'cancel':
        b.cancelled = True
        b.save(update_fields=['cancelled'])
        notify(b, 'cancelled')
    elif action == 'move':
        slot = selected_slot(request)
        if not slot:
            return error(409)
        b.slot = slot
        try:
            with transaction.atomic():
                b.save(update_fields=['slot'])
        except IntegrityError:
            return error(409)
        notify(b, 'rescheduled')
    else:
        return error(400)
    return JsonResponse({'ok': True})


@require_POST
def feedback(request):
    email = request.user.email if owner(request) else clean_email(request)
    text = request.POST.get('text', '').strip()
    if not email or not 1 <= len(text) <= 2000:
        return error(400)
    if throttled(request, 'feedback', 10):
        return error(429)
    Feedback.objects.create(email=email, text=text)
    return JsonResponse({'ok': True})


@require_POST
def subscribe(request):
    if not owner(request):
        return error(401)
    Subscription.objects.update_or_create(owner=request.user, defaults={'subscribed': request.POST.get('enabled') == 'true'})
    return JsonResponse({'ok': True})


def unsubscribe(request, token):
    from django.http import HttpResponse
    from django.utils.html import format_html
    try:
        pk = signing.loads(token, salt='lesson-news')
    except signing.BadSignature:
        return error(400)
    if request.method == 'POST':
        Subscription.objects.filter(pk=pk).update(subscribed=False)
        return HttpResponse('Unsubscribed.')
    return HttpResponse(format_html('<form method="post"><input type="hidden" name="csrfmiddlewaretoken" value="{}"><button>Unsubscribe</button></form>', get_token(request)))
