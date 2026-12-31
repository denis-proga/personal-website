"""Private, read-only view of the authenticated client's current service."""
from datetime import timedelta, timezone as utc_timezone

from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from itdesk.models import Inquiry
from .appointment_policy import can_change_appointment
from .client_auth import owner
from .booking_protection import email_identity
from .models import Booking, ClientIdentity, LANGUAGES, Subscription, WeeklySeries
from .profile import profile_data
from .reviews import review_state, review_blocked, eligible_it, eligible_lesson, REVIEW_VERSION


def interval(start, duration):
    end = start.astimezone(utc_timezone.utc) + timedelta(minutes=duration) if start and duration else None
    return {'start': start, 'end': end, 'duration': duration}


def address_of(item):
    return {field: getattr(item, field) for field in (
        'city', 'province', 'street', 'street_number', 'postal_code', 'block',
        'staircase', 'floor', 'door', 'address_extra') if getattr(item, field)}


def it_item(inquiry, now):
    start = inquiry.slot.start if inquiry.slot_id else inquiry.cancelled_start if inquiry.status == 'cancelled' else None
    duration = inquiry.slot.duration if inquiry.slot_id else inquiry.cancelled_duration if inquiry.status == 'cancelled' else None
    times = interval(start, duration)
    active = inquiry.status not in ('done', 'cancelled')
    finished = times['end'] is not None and times['end'] <= now
    upcoming = active and not finished
    review = getattr(inquiry, 'clientreview', None)
    # A legacy preferred date is a preference, never a confirmed appointment.
    return dict(
        id=str(inquiry.ref), kind='it', status='past' if active and finished else inquiry.status,
        group='upcoming' if upcoming else 'history', **times,
        created=inquiry.created, mode=inquiry.mode, consultationMode=inquiry.consultation_mode,
        serviceTitle=inquiry.service.title if inquiry.service_id else '',
        name=inquiry.name, details=inquiry.details, reply=inquiry.reply, preferred=inquiry.preferred if not start and active else '',
        address=address_of(inquiry),
        canCancel=upcoming and can_change_appointment(start, now),
        moveSupported=bool(inquiry.slot_id and inquiry.slot.auto_reserved and inquiry.status == 'confirmed'),
        canMove=bool(upcoming and inquiry.slot_id and inquiry.slot.auto_reserved
                     and inquiry.status == 'confirmed' and can_change_appointment(start, now)),
        routeCheckPending=bool(inquiry.slot_id and inquiry.slot.routing_state=='fallback'),
        canReview=eligible_it(inquiry, now) and review is None,
        reviewNeedsCompletion=bool(review is None and inquiry.status == 'confirmed'
                                   and inquiry.slot_id and inquiry.email_verified and inquiry.mode != 'callback'),
        review='hidden' if review and review.published and not eligible_it(inquiry, now) else review_state(review))


def lesson_item(booking, now):
    times = interval(booking.appointment_start, booking.appointment_duration)
    past = times['end'] <= now
    upcoming = not booking.cancelled and not past
    can_change = upcoming and can_change_appointment(booking.slot.start, now)
    automatic = bool(booking.slot_id and booking.slot.auto_reserved and not booking.cancelled)
    review = getattr(booking, 'review', None)
    return dict(
        id=str(booking.pk), kind='lesson', status='cancelled' if booking.cancelled else 'done' if booking.completed and past else 'past' if past else 'confirmed',
        group='upcoming' if upcoming else 'history', **times, created=booking.created,
        source=booking.direction.source, target=booking.direction.target,
        learner=booking.learner, child=booking.child, notes=booking.notes,
        who=booking.who, participants=booking.participants, consultationMode=booking.consultation_mode,
        name=booking.contact_name, phone=booking.phone, wishes=booking.wishes, address=address_of(booking),
        # Automatic lessons are moved in a calendar, older ones between open slots.
        series=booking.series_id, canRepeat=bool(upcoming and automatic and not booking.completed and booking.slot.start > now),
        moveSupported=automatic, routeCheckPending=bool(automatic and booking.slot.routing_state == 'fallback'),
        canCancel=can_change, canMove=can_change, canReview=eligible_lesson(booking, now) and review is None,
        reviewNeedsCompletion=review is None and not booking.completed and not booking.cancelled,
        review='hidden' if review and review.published and not eligible_lesson(booking, now) else review_state(review))


@never_cache
@require_GET
def cabinet(request):
    now = timezone.now()
    scope = request.client_scope
    data = {'scope': scope, 'csrf': get_token(request), 'email': '', 'name': '', 'items': [], 'subscribed': False, 'now': now, 'reviewVersion': REVIEW_VERSION, 'reviewsBlocked': False, 'notificationVersion': 1, 'updatesVersion': 1}
    if scope == 'it':
        from itdesk.location_search import configured
        data['locationSearchVersion'] = 2 if configured() else 0
    if not owner(request):
        return JsonResponse(data)
    lang = request.GET.get('lang')
    lang = lang if lang in dict(LANGUAGES) else 'en'
    # Never use the canonical abuse-limit identity for retrieving records.
    # Lesson ownership is the authenticated user; IT ownership is the exact
    # verified email used by the existing account endpoints.
    if scope == 'it':
        with override(lang):
            items = [it_item(i, now) for i in Inquiry.objects.filter(
                email=request.user.email.lower()).select_related('slot', 'service', 'clientreview')]
    else:
        from . import weekly
        weekly.extend_due(WeeklySeries.objects.filter(owner=request.user), budget=5)
        data.update(weeklyVersion=1, series=weekly.summary(request.user, now),
                    weeklyAllowed=ClientIdentity.objects.filter(email=email_identity(request.user.email.lower()), status='trusted').exists())
        items = [lesson_item(b, now) for b in Booking.objects.filter(
            owner=request.user).select_related('slot', 'direction', 'review')]
    from .client_updates import update_summary
    unread, sections = update_summary(request)
    for item in items:
        if item['id'] in unread:
            item['unread'] = unread[item['id']]
    data['sectionUpdates'] = sections
    blocked = review_blocked(request.user)
    if blocked:
        for item in items:
            if item['canReview'] or item['reviewNeedsCompletion'] and item['group'] == 'history':
                item['canReview'] = False
                item['reviewRestricted'] = True
    data['reviewsBlocked'] = blocked
    profile = profile_data(request.user, scope)
    from .notifications import preference_data
    data.update(notifications=preference_data(request.user.email, scope),
                email=request.user.email, name=profile['name'], profile=profile, items=items,
                subscribed=scope == 'lessons' and Subscription.objects.filter(owner=request.user, subscribed=True).exists())
    return JsonResponse(data)
