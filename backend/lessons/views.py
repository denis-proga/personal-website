from datetime import timedelta

from django.core import signing
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Booking, CalendarSlot, Direction, Feedback, Review, Subscription, LANGUAGES
from .client_auth import clean_email, owner, request_code, verify, sign_out
from .reviews import published, submit_review, REVIEW_VERSION
from .booking_protection import check as check_booking, browser_response, record_move
from .schedule import policy, booking_paused
from .appointment_policy import can_change_appointment, matches_expected_slot


def error(status):
    return JsonResponse({'ok': False}, status=status)


def available():
    now = timezone.now()
    if booking_paused(now):
        return CalendarSlot.objects.none()
    return CalendarSlot.objects.filter(service='lesson', open=True, start__gte=now+timedelta(hours=3)).exclude(
        bookings__in=Booking.objects.filter(cancelled=False)).order_by('start')


@never_cache
@require_GET
def catalog(request):
    from itdesk.location_search import configured as location_configured
    dirs = Direction.objects.filter(visible=True).prefetch_related('exercises').order_by('source', 'target')
    return JsonResponse({
        'reviewVersion': REVIEW_VERSION, 'bookingPaused': booking_paused(), 'lessonBookingVersion': 1,
        'locationSearchVersion': 2 if location_configured() else 0,
        'closedPairs': [list(pair) for pair in Direction.objects.filter(visible=False).order_by('pk').values_list('source', 'target')],
        'directions': [dict(id=d.pk, source=d.source, target=d.target, intro=d.introduction,
            exercises=[dict(kind=e.kind, audience=e.audience, prompt=e.prompt, image=e.image_url, choices=e.options(), answer=e.answer, explanation=e.explanation)
                       for e in d.exercises.all() if e.visible]) for d in dirs],
        'slots': list(available().values('id', 'start', 'duration')[:250]),
        'reviews': list(published('lesson').order_by('-pk').values_list('text', flat=True)[:30]),
    })


@never_cache
@require_GET
def session_info(request):
    data = {'csrf': get_token(request), 'email': '', 'bookings': []}
    if owner(request):
        from .profile import profile_data
        from .client_updates import unread_count
        data.update(unreadCount=unread_count(request), email=request.user.email, profile=profile_data(request.user, "lessons"),
                    subscribed=Subscription.objects.filter(owner=request.user, subscribed=True).exists())
        for b in Booking.objects.filter(owner=request.user).select_related('direction', 'slot', 'review').order_by(Coalesce('cancelled_start', 'slot__start').desc()):
            data['bookings'].append(dict(id=b.pk, learner=b.learner, start=b.appointment_start, duration=b.appointment_duration, source=b.direction.source,
                target=b.direction.target, cancelled=b.cancelled, notes=b.notes, reviewed=hasattr(b, 'review')))
    return JsonResponse(data)


def throttled(request, action, limit):
    key = f'lessons:{action}:{request.META.get("REMOTE_ADDR", "")}'
    cache.add(key, 0, timeout=600)
    return cache.incr(key) > limit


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
            policy(lock=True)
            if booking_paused():
                return JsonResponse({'code':'bookingPaused'},status=409)
            direction = Direction.objects.filter(pk=numeric(request, 'direction'), visible=True).first()
            slot = selected_slot(request)
            if not direction or not slot:
                return error(409)
            identity, denied = check_booking(request)
            if denied is not None:
                return browser_response(request, denied)
            b = Booking.objects.create(owner=request.user, client_identity=identity, created=timezone.now(), direction=direction, slot=slot, learner=learner,
                                       child=request.POST.get('child') == 'true', language=request.POST.get('language') if request.POST.get('language') in dict(LANGUAGES) else direction.source)
            from .notifications import queue_event
            queue_event('lessons', b, 'confirmed', staff=True)
    except IntegrityError:
        return error(409)
    return browser_response(request, JsonResponse({'ok': True}, status=201))


@require_POST
@transaction.atomic
def manage_booking(request, pk):
    if not owner(request):
        return error(401)
    policy(lock=True)
    b = Booking.objects.select_for_update().filter(pk=pk, owner=request.user, cancelled=False).first()
    if not b:
        return error(404)
    action = request.POST.get('action')
    if action == 'review':
        return submit_review(request, b, 'lesson')
    elif action in ('cancel', 'move') and not matches_expected_slot(request.POST,b.slot):
        return JsonResponse({'code':'appointmentChanged'}, status=409)
    elif action in ('cancel', 'move') and not can_change_appointment(b.slot.start):
        return JsonResponse({'code':'changeTooLate'}, status=409)
    elif action == 'cancel':
        b.cancelled = True
        b.save(update_fields=['cancelled'])
        from .notifications import queue_event
        queue_event('lessons', b, 'cancelled', staff=True)
    elif action == 'move' and b.slot.auto_reserved:
        # These lessons have their own calendar, see lesson_booking.py.
        return JsonResponse({'code':'appointmentChanged'}, status=409)
    elif action == 'move':
        identity, denied = check_booking(request, moving=True)
        if denied is not None:
            return browser_response(request, denied)
        slot = selected_slot(request)
        if not slot:
            return error(409)
        previous_start = b.slot.start
        previous_duration = b.slot.duration
        b.slot = slot
        try:
            with transaction.atomic():
                b.save(update_fields=['slot'])
        except IntegrityError:
            return error(409)
        from .notifications import queue_event
        queue_event('lessons', b, 'rescheduled', staff=True, previous=(previous_start, previous_duration))
        record_move(identity, 'lesson', b.pk, previous_start, slot.start)
        return browser_response(request, JsonResponse({'ok': True}))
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
@transaction.atomic
def subscribe(request):
    if not owner(request):
        return error(401)
    policy(lock=True)
    Subscription.objects.update_or_create(owner=request.user, defaults={'subscribed': request.POST.get('enabled') == 'true'})
    return JsonResponse({'ok': True})


def unsubscribe(request, token):
    from django.http import HttpResponse
    from django.utils.html import format_html
    try:
        pk = (signing.Signer(salt='lesson-news-v2').unsign_object(token[3:])
              if token.startswith('v2.') else signing.loads(token, salt='lesson-news'))
    except signing.BadSignature:
        return error(400)
    if request.method == 'POST':
        with transaction.atomic():
            policy(lock=True)
            Subscription.objects.filter(pk=pk).update(subscribed=False)
        return HttpResponse('Unsubscribed.')
    return HttpResponse(format_html('<form method="post"><input type="hidden" name="csrfmiddlewaretoken" value="{}"><button>Unsubscribe</button></form>', get_token(request)))
