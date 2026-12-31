"""Transactional event outbox, short-lived claims, bounded idempotent retries.

Every booking mutation enqueues in its own DB transaction. A single shared
calendar lock serializes event creation, freshness checks and budget claims,
but never encloses a network request. A newer mutation supersedes pending
status/reminder events. Already-in-flight mail cannot be recalled.
"""
from datetime import timedelta
import logging
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils import timezone

from .models import (Booking, ClientProfile, LessonClientProfile, Notification,
    NotificationPolicy, NotificationPreference, Newsletter, NewsletterReceipt, Subscription)
from .schedule import policy as schedule_policy
from .mail_templates import COPY, appointment_payload, render
from .mail_transport import DeliveryError, send_payload

logger = logging.getLogger(__name__)
IMMEDIATE = timedelta(hours=48)
RETRY_WINDOW = timedelta(hours=23)
LEASE = timedelta(minutes=2)
MAX_ATTEMPTS = 6
BACKOFF = (300, 900, 3600, 10800, 21600, 21600)
STATUS_EVENTS = ('received','contacted','confirmed','rescheduled','cancelled','done')
OPEN = ('pending','sending')


def mail_policy(lock=False):
    if lock:
        return NotificationPolicy.objects.select_for_update().get(pk=1)
    return NotificationPolicy.objects.get(pk=1)


def configured():
    # The dedicated scheduler token protects the background endpoint, not
    # delivery of a committed booking. A working Resend transport suffices.
    return bool(settings.RESEND_API_KEY) and settings.EMAIL_BACKEND == 'core.resend_email.EmailBackend'


def scheduler_configured():
    return configured() and len(settings.MAIL_JOB_TOKEN) >= 32


def admin_email():
    # Keep backwards compatibility for deployments using IT_CONTACT_EMAIL.
    return settings.MAIL_ADMIN_EMAIL or settings.IT_CONTACT_EMAIL


def valid_email(email):
    try:
        validate_email(email)
    except ValidationError:
        return ''
    return email.strip().lower()


def preferences(email, scope):
    pref = NotificationPreference.objects.filter(email=email.lower(), scope=scope).first()
    return {'reminder': pref.reminder if pref else True, 'review': pref.review if pref else False,
            'important': pref.important if pref else True, 'reply': pref.reply if pref else False}


def preference_data(email, scope):
    cfg = mail_policy()
    return {**preferences(email, scope), 'reminderHours':cfg.reminder_hours,
            'remindersEnabled':cfg.reminders and scheduler_configured(), 'enabled':cfg.enabled and configured()}


def snapshot(scope, obj):
    if scope == 'it':
        if obj.slot_id:
            return obj.status, obj.slot.start, obj.slot.duration
        return obj.status, obj.cancelled_start if obj.status == 'cancelled' else None, obj.cancelled_duration if obj.status == 'cancelled' else None
    status = 'cancelled' if obj.cancelled else 'done' if obj.completed else 'confirmed'
    return status, obj.appointment_start, obj.appointment_duration


def retire(qs, reason):
    # No automatic retry of obsolete mail. An earlier transport attempt may
    # already have reached Resend, so never claim certainty for those rows.
    qs.filter(state='pending', first_attempt__isnull=True).update(state='skipped', reason=reason, payload={})
    qs.filter(state='pending', first_attempt__isnull=False).update(state='attention', reason='superseded_after_attempt', payload={})


def add_reminder(scope, obj, cfg, now):
    status, start, duration = snapshot(scope, obj)
    if status != 'confirmed' or not start or start <= now:
        return
    if scope == 'it' and not obj.email_verified:
        return
    due = start - timedelta(hours=cfg.reminder_hours)
    # A booking made inside the reminder window gets its confirmation only.
    if due <= now:
        return
    if Notification.objects.filter(scope=scope,reference=str(obj.pk),event='reminder',start=start).filter(
            Q(first_attempt__isnull=False) | Q(state__in=OPEN)).exists():
        return
    Notification.objects.create(scope=scope, reference=str(obj.pk), event='reminder',
        start=start, duration=duration, expected_status=status, created=now,
        due=due, expires=start-timedelta(hours=2))


def queue_event(scope, obj, event, *, staff=False, client=True, previous=None, reply=False):
    """Record actual changes independently of the optional email transport.

    Call only after a successful, serialized booking/review mutation. Staff
    recipient on initial/transfer/cancel events indicates a client's own action.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('Notifications must be enqueued in the mutation transaction')
    from .client_updates import record_update
    now = timezone.now()
    cfg = mail_policy()
    status, start, duration = snapshot(scope, obj)
    rows = Notification.objects.filter(scope=scope, reference=str(obj.pk)).exclude(event='newsletter')
    duration_only = event == 'rescheduled' and previous is not None and previous[0] == start
    own_action = staff and event in ('received','confirmed','rescheduled','cancelled')
    if client and not own_action and event != 'review':
        record_update(scope,obj,'duration' if duration_only else event)
        if reply and event != 'reply':
            record_update(scope,obj,'reply')
    address, _ = client_of(scope,obj) if client else ('',None)
    prefs = preferences(address,scope) if address else {'important':False,'reply':False,'review':False}
    # A duration adjustment is not a date/time change. Update unsent messages
    # (including the original reminder) without making a second reminder or
    # sending another confirmation. An attempted payload cannot be rewritten.
    if duration_only:
        pending = rows.filter(state='pending', expected_status=status,start=start,duration=previous[1])
        pending.filter(first_attempt__isnull=True).update(duration=duration)
        retire(pending.filter(first_attempt__isnull=False),'duration_changed')
        if not (reply and prefs['reply']):
            return
        event = 'reply'
        previous = None
        reply = False
    if event in STATUS_EVENTS:
        outdated = rows.filter(event__in=(*STATUS_EVENTS,'reminder','reply'))
        # Marking an unscheduled request as contacted does not invalidate
        # its receipt. Keep the original two messages if still awaiting
        # delivery rather than silently losing them during a busy period.
        if event == 'contacted' and start is None:
            receipts = outdated.filter(event='received',start__isnull=True,expected_status='new',
                                      state__in=OPEN)
            receipt_ids = list(receipts.values_list('pk',flat=True))
            receipts.update(expected_status=status)
            outdated = outdated.exclude(pk__in=receipt_ids)
        retire(outdated, 'superseded')
    elif event == 'reply':
        retire(rows.filter(event='reply'), 'superseded')
    recipients = []
    # Codes are separate. Initial receipt/confirmation is always sent to both
    # parties; later client-initiated changes notify the owner, not the actor.
    client_mail = (own_action and event in ('received','confirmed')) or (
        not own_action and event in ('confirmed','rescheduled','cancelled') and prefs['important']) or (
        event == 'reply' and prefs['reply']) or (event == 'done' and prefs['review'])
    if client and address and event != 'review' and client_mail:
        recipients.append((False,event))
    elif client and address and reply and prefs['reply'] and not own_action:
        # A combined ordinary status change and reply needs at most one mail.
        recipients.append((False,'reply'))
    if staff:
        recipients.append((True,event))
    ids = []
    for is_staff, mail_event in recipients:
        due = now
        if mail_event == 'done' and start and duration:
            due = max(now, start + timedelta(minutes=duration))
        if mail_event == 'route' and rows.filter(event='route', state__in=OPEN, start=start, duration=duration).exists():
            continue
        if mail_event in ('done','review') and rows.filter(event=mail_event, staff=is_staff).filter(
                Q(first_attempt__isnull=False) | Q(state__in=OPEN)).exists():
            continue
        row = Notification.objects.create(scope=scope, reference=str(obj.pk),
            event=mail_event, staff=is_staff, start=start, duration=duration,
            previous_start=previous[0] if previous else None,
            previous_duration=previous[1] if previous else None,
            expected_status=status, reply_changed=bool(reply and prefs['reply']), created=now, due=due,
            expires=due+(timedelta(days=7) if mail_event=='done' else IMMEDIATE))
        if due <= now:
            ids.append(row.pk)
    if event in ('confirmed','rescheduled'):
        add_reminder(scope, obj, cfg, now)
    if ids and configured() and cfg.enabled:
        transaction.on_commit(lambda: attempt_committed(ids))


def attempt_committed(ids):
    try:
        for pk in ids:
            process_one(pk)
    except Exception:
        # Never leak recipient, provider error body or key to deployment logs.
        logger.warning('Mail delivery deferred; the outbox will be retried.')


def queue_review(scope, obj):
    queue_event(scope, obj, 'review', staff=True, client=False)


def queue_newsletter(campaign):
    """Only explicit administrator activation; no replay of old campaigns."""
    now = timezone.now()
    existing = NewsletterReceipt.objects.filter(newsletter=campaign).values('subscription_id')
    subs = Subscription.objects.filter(subscribed=True).exclude(pk__in=existing)
    Notification.objects.bulk_create([
        Notification(scope='lessons', reference=str(campaign.pk), event='newsletter',
                     subscription_id=pk, due=now, created=now, expires=now+timedelta(days=7))
        for pk in subs.values_list('pk',flat=True)], ignore_conflicts=True, batch_size=200)
    # Once enqueued, a campaign isn't automatically enrolled into the future
    # subscriber list; opted-out recipients are checked again at send time.
    Newsletter.objects.filter(pk=campaign.pk).update(ready=False)


def refresh_reminder_times(cfg):
    """Apply a changed lead time to future, unattempted reminders."""
    for row in Notification.objects.filter(event='reminder',state='pending',first_attempt__isnull=True).iterator(chunk_size=200):
        if row.start:
            row.due = row.start - timedelta(hours=cfg.reminder_hours)
            row.expires = row.start - timedelta(hours=2)
            row.save(update_fields=['due','expires'])


def item_for(row):
    if row.scope == 'it':
        from itdesk.models import Inquiry
        return Inquiry.objects.select_related('slot','service').filter(pk=row.reference).first()
    return Booking.objects.select_related('slot','owner','direction').filter(pk=row.reference).first()


def client_of(scope, obj):
    if scope == 'lessons':
        user = obj.owner
        if not user.is_active or user.is_staff or user.is_superuser or not user.username.startswith('lesson:'):
            return '', None
        return valid_email(user.email), user
    if not obj.email_verified:
        return '', None
    email = valid_email(obj.email)
    if not email:
        return '', None
    from .client_auth import digest
    # Only the actual verified address. No alias canonicalization for mail.
    user = get_user_model().objects.filter(username='lesson:'+digest('lesson-user',email)).first()
    if user:
        if not user.is_active or user.is_staff or user.is_superuser or user.email.lower()!=email:
            return '', None
    else:
        # Historic verified requests may predate the unified account system.
        user = get_user_model().objects.filter(email__iexact=email, username__startswith='lesson:',
                    is_active=True,is_staff=False,is_superuser=False).order_by('pk').first()
    return email, user


def language_of(scope, item, user):
    profile_class = ClientProfile if scope == 'it' else LessonClientProfile
    lang = profile_class.objects.filter(owner=user).values_list('language',flat=True).first() if user else ''
    fallback = item.language or (item.direction.source if scope=='lessons' else 'en')
    return lang if lang in COPY else fallback if fallback in COPY else 'en'


def staff_allowed(cfg, event):
    if event == 'route':
        return True  # The owner may otherwise miss a client.
    if event in ('weekly','weeklyEnd'):
        return cfg.staff_changes
    if event in ('received','confirmed'):
        return cfg.staff_new
    if event in ('rescheduled','cancelled'):
        return cfg.staff_changes
    return event == 'review' and cfg.staff_reviews


def newsletter_payload(row):
    sub = Subscription.objects.select_related('owner').filter(pk=row.subscription_id,subscribed=True).first()
    campaign = Newsletter.objects.filter(pk=row.reference).first()
    if not sub or not campaign or NewsletterReceipt.objects.filter(newsletter=campaign,subscription=sub).exists():
        return None, 'unsubscribed_or_already_sent'
    u = sub.owner
    recipient = valid_email(u.email)
    if not u.is_active or u.is_staff or u.is_superuser or not u.username.startswith('lesson:') or not recipient:
        return None,'unverified'
    lang = LessonClientProfile.objects.filter(owner=u).values_list('language',flat=True).first()
    c = COPY.get(lang,COPY['en'])
    token = 'v2.' + signing.Signer(salt='lesson-news-v2').sign_object(sub.pk)
    url = settings.LESSON_API_ORIGIN.rstrip('/') + '/api/lessons/unsubscribe/' + token + '/'
    subject = campaign.subject.replace('\r',' ').replace('\n',' ')[:180]
    return render('lessons',recipient,'DenisCodes · '+subject,c['service'][1],
                  subject,campaign.body,'',[],url,c['unsubscribe'],c['optional']), ''


def current_payload(row, cfg, now):
    """Revalidate data before every claim; no private record in HTTP response."""
    if row.expires and row.expires <= now:
        return None,'expired'
    if row.event == 'newsletter':
        return newsletter_payload(row)
    obj = item_for(row)
    if not obj:
        return None,'record_removed'
    status, start, duration = snapshot(row.scope,obj)
    if row.event == 'review':
        review = getattr(obj,'clientreview' if row.scope=='it' else 'review',None)
        from .reviews import eligible_it, eligible_lesson
        eligible = eligible_it(obj,now) if row.scope=='it' else eligible_lesson(obj,now)
        if not review or review.state != 'pending' or not eligible:
            return None,'already_moderated'
    elif (status,start,duration)!=(row.expected_status,row.start,row.duration):
        return None,'appointment_changed'
    if row.event in ('confirmed','rescheduled','reminder','route','weekly') and start and start <= now:
        return None,'appointment_started'
    if row.event == 'reply' and (row.scope!='it' or not obj.reply):
        return None,'no_reply'
    client, user = client_of(row.scope,obj)
    prefs = preferences(client,row.scope) if client else {'reminder':False,'review':False,'important':False,'reply':False}
    if row.event == 'reminder':
        if not cfg.reminders or not prefs['reminder']:
            return None,'reminder_disabled'
        if row.created >= row.start-timedelta(hours=cfg.reminder_hours):
            return None,'booked_inside_window'
        if row.start-timedelta(hours=cfg.reminder_hours)>now:
            return None,'not_due'
    if row.staff:
        if not staff_allowed(cfg,row.event):
            return None,'staff_disabled'
        recipient = valid_email(admin_email())
        if not recipient:
            return None,'missing_admin_email'
        namespace = 'itdesk_inquiry' if row.scope=='it' else 'lessons_booking'
        pk = obj.pk
        if row.event=='review':
            namespace = 'itdesk_clientreview' if row.scope=='it' else 'lessons_review'
            pk = review.pk
        body = ''
        if row.event == 'route':
            from itdesk.rerouting import route_message
            body = route_message(obj)
            if not body:
                return None,'route_resolved'
        link = settings.LESSON_API_ORIGIN.rstrip('/') + reverse('admin:'+namespace+'_change',args=[pk])
        return appointment_payload(row,obj,recipient,'ru',admin_link=link,body_text=body),''
    if not client:
        return None,'unverified'
    paired_staff = (row.event in ('received','confirmed','rescheduled','cancelled') and
        Notification.objects.filter(scope=row.scope,reference=row.reference,event=row.event,
            staff=True,created=row.created).exists())
    if row.event in ('rescheduled','cancelled') and paired_staff:
        return None,'own_action'
    if row.event == 'rescheduled' and row.start == row.previous_start:
        return None,'duration_only'
    if row.event in ('confirmed','rescheduled','cancelled') and not paired_staff and not prefs['important']:
        return None,'important_disabled'
    if row.event == 'received' and not paired_staff:
        return None,'cabinet_only'
    if row.event == 'contacted' or (row.event == 'reply' and not prefs['reply']):
        return None,'cabinet_only'
    invite = False
    if row.event == 'done':
        from .reviews import eligible_it, eligible_lesson, review_blocked
        end = start+timedelta(minutes=duration) if start and duration else now
        if end>now:
            return None,'not_due'
        eligible = eligible_it(obj,now) if row.scope=='it' else eligible_lesson(obj,now)
        # Completion itself is cabinet-only; an opted-in review invitation
        # is sent only for a real eligible appointment without a prior review.
        invite = (prefs['review'] and eligible and
                  not getattr(obj,'clientreview' if row.scope=='it' else 'review',None) and
                  (not user or not review_blocked(user)))
        if not invite:
            return None,'review_disabled_or_unavailable'
    # Do not advertise a reply in important mail if that optional preference
    # was switched off before dispatch. Private text remains in the cabinet.
    row.reply_changed = row.reply_changed and prefs['reply']
    return appointment_payload(row,obj,client,language_of(row.scope,obj,user),review=invite),''


def terminal(row, state, reason, **updates):
    Notification.objects.filter(pk=row.pk).update(state=state,reason=reason,lease_until=None,payload={},**updates)


def elapsed_budget(now, cfg):
    # Reserve the current OTP budget; count unique first attempts (including
    # uncertain outcomes) conservatively in rolling 24h and UTC month.
    cap = min(cfg.daily_limit,max(0,100-settings.CLIENT_AUTH_DAILY_LIMIT))
    # A calendar month may intersect 32 of the existing fixed 24-hour
    # OTP windows, including partial windows at the boundaries.
    month_cap = min(1200,max(0,3000-32*settings.CLIENT_AUTH_DAILY_LIMIT))
    month = now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    return (Notification.objects.filter(first_attempt__gte=now-timedelta(days=1)).count() >= cap
            or Notification.objects.filter(first_attempt__gte=month).count() >= month_cap)


def claim(pk):
    with transaction.atomic():
        schedule_policy(lock=True)
        cfg = mail_policy(lock=True)
        now = timezone.now()
        row = Notification.objects.select_for_update().filter(pk=pk,state__in=OPEN,due__lte=now).first()
        if not row or not cfg.enabled or (row.state=='sending' and row.lease_until and row.lease_until>now):
            return None
        # Keep newer events for the same appointment behind an active send.
        if row.event!='newsletter' and Notification.objects.filter(scope=row.scope,reference=row.reference,
                state='sending',lease_until__gt=now).exclude(pk=pk).exists():
            return None
        if row.first_attempt and (now-row.first_attempt>=RETRY_WINDOW or row.attempts>=MAX_ATTEMPTS):
            terminal(row,'attention','retry_window_expired')
            return None
        payload,reason=current_payload(row,cfg,now)
        if not payload:
            if reason in ('missing_admin_email','not_due') and not row.first_attempt:
                Notification.objects.filter(pk=pk).update(state='pending',lease_until=None,due=now+timedelta(hours=1),reason=reason)
            else:
                terminal(row,'attention' if row.first_attempt else 'skipped',reason)
            return None
        if row.first_attempt is None and elapsed_budget(now,cfg):
            Notification.objects.filter(pk=pk).update(state='pending',reason='budget_wait',due=now+timedelta(hours=1),lease_until=None)
            return None
        if row.payload:
            # Do not silently change a retry's recipient or optional CTA.
            # If any content/recipient changed since the uncertain request,
            # manual verification is safer than sending a new message.
            if row.payload != payload:
                terminal(row,'attention','payload_changed')
                return None
            payload=row.payload
        row.first_attempt = row.first_attempt or now
        row.attempts+=1
        row.lease_until=now+LEASE
        row.state='sending'
        row.reason=''
        row.payload=payload
        row.save(update_fields=['first_attempt','attempts','lease_until','state','reason','payload'])
        return row


def process_one(pk):
    row=claim(pk)
    if row is None:
        return False
    try:
        provider_id=send_payload(row.payload,row.key)
    except DeliveryError as exc:
        with transaction.atomic():
            locked=Notification.objects.select_for_update().filter(pk=pk,state='sending',attempts=row.attempts).first()
            if locked is None:
                return False
            now=timezone.now()
            delay=max(BACKOFF[min(row.attempts-1,len(BACKOFF)-1)],exc.retry_after)
            due=now+timedelta(seconds=delay)
            if (not exc.retryable or row.attempts>=MAX_ATTEMPTS or due>=row.first_attempt+RETRY_WINDOW
                    or (row.expires and due>=row.expires)):
                terminal(locked,'attention',exc.code)
            else:
                Notification.objects.filter(pk=pk).update(state='pending',due=due,reason=exc.code,lease_until=None)
        return True
    # If process crashes between HTTP acceptance and this commit, the same
    # key is retried after the lease. Provider guarantees 24h idempotency.
    with transaction.atomic():
        locked=Notification.objects.select_for_update().filter(pk=pk,state='sending',attempts=row.attempts).first()
        if locked:
            if row.event=='newsletter':
                if Newsletter.objects.filter(pk=row.reference).exists() and Subscription.objects.filter(pk=row.subscription_id).exists():
                    NewsletterReceipt.objects.get_or_create(newsletter_id=row.reference,subscription_id=row.subscription_id)
            terminal(locked,'accepted','',accepted_at=timezone.now(),provider_id=provider_id)
    return True


def run_queue(limit=12, max_seconds=15, scope=None):
    """Bounded worker. Same claims used by immediate requests and scheduler."""
    if not mail_policy().enabled:
        return 0
    now=timezone.now()
    # Do not let a large disabled/expired backlog starve current reminders.
    with transaction.atomic():
        schedule_policy(lock=True)
        expired=Notification.objects.filter(expires__lte=now).filter(
            Q(state='pending')|Q(state='sending',lease_until__lte=now))
        if scope:
            expired=expired.filter(scope=scope)
        expired.filter(first_attempt__isnull=True).update(state='skipped',reason='expired',lease_until=None,payload={})
        expired.filter(first_attempt__isnull=False).update(state='attention',reason='expired_after_attempt',lease_until=None,payload={})
    rows=Notification.objects.filter(Q(state='pending',due__lte=now)|Q(state='sending',lease_until__lte=now,due__lte=now))
    if scope:
        rows=rows.filter(scope=scope)
    rows=rows.annotate(priority=Case(When(event='newsletter',then=Value(2)),When(event='reminder',then=Value(1)),default=Value(0),output_field=IntegerField()))
    ids=list(rows.order_by('priority','due','pk').values_list('pk',flat=True)[:limit])
    start=time.monotonic()
    attempted=0
    for pk in ids:
        if time.monotonic()-start>=max_seconds:
            break
        if process_one(pk):
            attempted+=1
    return attempted
