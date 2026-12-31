"""Private weekly schedule editor. All writes use the shared calendar lock
and CalendarSlot validation; the public schedule remains anonymous."""
import json
import uuid
from datetime import date, datetime, time, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from itdesk.models import ClientReview, Inquiry
from .models import Booking, CalendarSlot, Review
from .schedule import (
    DISPLAY_CLOSE, DISPLAY_OPEN, MADRID, UTC, end_of, intervals,
    parse_start, policy, slot_problems, within_hours,
)

MAX_WEEKS = 12


class CalendarInputError(ValueError):
    pass


KINDS = {
    'work': ('Работа', 'blocked', 'work', 30),
    'college': ('Колледж', 'blocked', 'college', 60),
    'it': ('IT-встреча', 'it', '', 0),
    'lesson': ('Языковой урок', 'lesson', '', 0),
    'private': ('Личное время', 'blocked', 'private', 0),
}


def _authorize(request):
    # This calendar reveals all client and personal appointments.
    if not (request.user.is_active and request.user.is_staff and request.user.is_superuser):
        raise PermissionDenied


def _monday(day):
    return day - timedelta(days=day.weekday())


def _date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise CalendarInputError('Укажите дату.')
    result = date.fromisoformat(value)
    # Keep date arithmetic and database ranges representable.
    if not 1900 <= result.year <= 9998:
        raise CalendarInputError('Дата вне допустимого диапазона.')
    return result


def _midnight(day):
    return datetime.combine(day, time(), tzinfo=MADRID)


def _clock(minute):
    return f'{minute // 60:02d}:{minute % 60:02d}'


def _local(instant):
    return instant.astimezone(MADRID)


def _kind(slot):
    return (slot.category or 'private') if slot.service == 'blocked' else slot.service


def _linked(slot):
    # Cancelled lesson records are history: the quick editor stays conservative.
    return (slot.auto_reserved or slot.bookings.exists()
            or hasattr(slot, 'inquiry'))


def _editable(slot, now):
    return (not _linked(slot) and slot.start >= now
            and not (slot.service != 'blocked' and slot.open)
            and _local(slot.start).minute % 30 == 0 and slot.duration % 30 == 0
            and DISPLAY_OPEN <= _local(slot.start).hour * 60 + _local(slot.start).minute
            and _local(slot.start).hour * 60 + _local(slot.start).minute + slot.duration <= DISPLAY_CLOSE)


def _bounds(slot):
    return (slot.start - timedelta(minutes=slot.travel_pair[0]),
            end_of(slot.start, slot.duration) + timedelta(minutes=slot.travel_pair[1]))


def _completion(slot, inquiry, booking, now):
    """Expose the exact linked appointment only in the private owner calendar."""
    if inquiry and slot.service == 'it' and inquiry.mode != 'callback' and inquiry.status in ('confirmed', 'done'):
        kind, obj, done = 'it', inquiry, inquiry.status == 'done'
    elif booking and slot.service == 'lesson' and not booking.cancelled:
        kind, obj, done = 'lesson', booking, booking.completed
    else:
        return None
    state = 'done' if done else 'ready' if end_of(slot.start, slot.duration) <= now else 'waiting'
    return {'kind': kind, 'id': obj.pk, 'state': state}


def _complete(request, model_admin, slot, payload, now):
    """Manual completion, never implied by the clock. Caller holds calendar lock."""
    if (payload.get('expectedStart') != _local(slot.start).isoformat()
            or payload.get('expectedDuration') != slot.duration):
        raise ValidationError('Время встречи изменилось. Обновите календарь.')
    appointment_id = _integer(payload, 'completionId', 1, 2**63-1)
    if payload.get('kind') == 'it' and slot.service == 'it':
        obj = Inquiry.objects.select_for_update().filter(slot=slot, pk=appointment_id,
            status__in=('confirmed', 'done')).exclude(mode='callback').first()
        field, value, scope = 'status', 'done', 'it'
        published = ClientReview.objects.filter(inquiry_id=appointment_id, published=True)
    elif payload.get('kind') == 'lesson' and slot.service == 'lesson':
        obj = Booking.objects.select_for_update().filter(slot=slot, pk=appointment_id, cancelled=False).first()
        field, value, scope = 'completed', True, 'lessons'
        published = Review.objects.filter(booking_id=appointment_id, published=True)
    else:
        obj = None
    if obj is None:
        raise ValidationError('Запись изменилась или отменена. Обновите календарь.')
    if end_of(slot.start, slot.duration) > now:
        raise ValidationError('Подтвердить выполнение можно только после окончания встречи.')
    if getattr(obj, field) == value:
        return 0
    setattr(obj, field, value)
    obj.save(update_fields=[field])
    from .notifications import queue_event
    queue_event(scope, obj, 'done')
    if published.exists():
        from projects.review_admin import schedule_review_snapshot
        schedule_review_snapshot(request)
    model_admin.admin_site._registry[type(obj)].log_change(request, obj, 'Выполнение подтверждено в календаре')
    return 1


def week_data(first, now=None):
    now = now or timezone.now()
    # Read neighboring events too, including travel that crosses a date boundary.
    first = _monday(first)
    midnight, until = _midnight(first), _midnight(first + timedelta(days=7))
    slots = [slot for slot in intervals(midnight.astimezone(UTC), until.astimezone(UTC))
             if _bounds(slot)[0] < until and _bounds(slot)[1] > midnight]
    # Explicit, private-only fields; nothing is added to public_week or catalogues.
    slots = CalendarSlot.objects.filter(pk__in=[s.pk for s in slots]).select_related(
        'inquiry', 'inquiry__service').prefetch_related('bookings__direction').order_by('start')
    events = []
    for slot in slots:
        kind = _kind(slot)
        inquiry = getattr(slot, 'inquiry', None)
        bookings = list(slot.bookings.all())
        active = next((b for b in bookings if not b.cancelled), None)
        booking = active or (bookings[0] if bookings else None)
        title = slot.admin_label or KINDS[kind][0]
        if inquiry:
            title = inquiry.name
            detail = inquiry.get_mode_display()
            if inquiry.consultation_mode:
                detail += ' · ' + inquiry.get_consultation_mode_display()
            link = reverse('admin:itdesk_inquiry_change', args=[inquiry.pk])
        elif booking:
            title = booking.learner
            detail = str(booking.direction) + (' · Отменён' if booking.cancelled else '')
            if booking.consultation_mode:
                detail += ' · ' + booking.get_consultation_mode_display()
            link = reverse('admin:lessons_booking_change', args=[booking.pk])
        else:
            detail = 'Открытый интервал' if slot.open and slot.service != 'blocked' else KINDS[kind][0]
            link = reverse('admin:lessons_calendarslot_change', args=[slot.pk])
        start, end = _local(slot.start), _local(end_of(slot.start, slot.duration))
        # ISO instants retain offsets even across daylight-saving changes.
        events.append({
            'id': slot.pk, 'kind': kind, 'title': title, 'detail': detail,
            'label': slot.admin_label, 'routeAddress': slot.route_address, 'start': start.isoformat(), 'end': end.isoformat(),
            'date': start.date().isoformat(), 'minute': start.hour * 60 + start.minute,
            'duration': slot.duration, 'travel': slot.travel_minutes,
            'travelBefore': slot.travel_before_minutes, 'travelAfter': slot.travel_after_minutes,
            'series': bool(slot.series), 'editable': _editable(slot, now), 'link': link,
            'completion': _completion(slot, inquiry, active, now),
            'routingState': slot.routing_state,
            'deleteLink': reverse('admin:lessons_calendarslot_delete', args=[slot.pk]),
            'extend': reverse('admin:lessons_calendarslot_change', args=[slot.pk])
                      if (inquiry or active) and slot.auto_reserved else '',
        })
    settings = policy()
    return {'weekStart': first.isoformat(), 'today': _local(now).date().isoformat(),
            'now': _local(now).isoformat(), 'opens': DISPLAY_OPEN, 'closes': DISPLAY_CLOSE,
            'workOpens': settings.opens, 'workCloses': settings.closes,
            'workingDays': settings.working_days,
            'days': [(first + timedelta(days=i)).isoformat() for i in range(7)],
            'events': events}


@require_GET
def calendar_page(request, model_admin):
    _authorize(request)
    context = {
        **model_admin.admin_site.each_context(request),
        'opts': CalendarSlot._meta,
        'is_nav_sidebar_enabled': False,
        'title': 'Календарь расписания',
        'calendar_data': week_data(_local(timezone.now()).date()),
    }
    return TemplateResponse(request, 'admin/lessons/calendarslot/calendar.html', context)


@require_GET
def calendar_data(request):
    _authorize(request)
    try:
        day = _date(request.GET.get('week', _local(timezone.now()).date().isoformat()))
        return JsonResponse(week_data(day))
    except (ValueError, OverflowError):
        return JsonResponse({'error': 'Некорректная дата недели.'}, status=400)


def _integer(payload, key, low, high, step=1):
    value = payload.get(key)
    if type(value) is not int or not low <= value <= high or value % step:
        raise CalendarInputError('Проверьте время, длительность и число повторений.')
    return value


def _selection(payload, *, edit=False):
    kind = payload.get('kind')
    if not isinstance(kind, str) or kind not in KINDS:
        raise CalendarInputError('Выберите категорию.')
    _, service, category, default_travel = KINDS[kind]
    travel = _integer(payload, 'travel', 0, 120, 30) if 'travel' in payload else default_travel
    before = None if payload.get('travelBefore') is None else _integer(payload, 'travelBefore', 0, 120, 30)
    after = None if payload.get('travelAfter') is None else _integer(payload, 'travelAfter', 0, 120, 30)
    start = _integer(payload, 'start', DISPLAY_OPEN, DISPLAY_CLOSE - 30, 30)
    end = _integer(payload, 'end', DISPLAY_OPEN + 30, DISPLAY_CLOSE, 30)
    if end <= start:
        raise CalendarInputError('Окончание должно быть позже начала.')
    if start - (travel if before is None else before) < DISPLAY_OPEN or end + (travel if after is None else after) > DISPLAY_CLOSE:
        raise CalendarInputError('Событие вместе с дорогой должно помещаться в день 06:00–00:00.')
    weeks = 1 if edit else _integer(payload, 'weeks', 1, MAX_WEEKS)
    raw = payload.get('dates')
    if not isinstance(raw, list) or not 1 <= len(raw) <= (1 if edit else 7):
        raise CalendarInputError('Выберите дни недели.')
    dates = sorted({_date(d) for d in raw})
    if len(dates) != len(raw) or any(_monday(d) != _monday(dates[0]) for d in dates):
        raise CalendarInputError('Дни должны относиться к одной неделе.')
    label = payload.get('label', '')
    if not isinstance(label, str) or len(label) > 120:
        raise CalendarInputError('Название не должно превышать 120 символов.')
    route_address = payload.get('routeAddress')
    if route_address is not None:
        if not isinstance(route_address, str) or len(route_address) > 300:
            raise CalendarInputError('Адрес не должен превышать 300 символов.')
        route_address = route_address.strip()
        if route_address and service != 'blocked':
            raise CalendarInputError('Адрес можно привязать только к личному событию.')
    return service, category, travel, before, after, start, end, weeks, dates, label.strip(), route_address


def _start(day, minute):
    return parse_start(f'{day.isoformat()} {_clock(minute)}')


def _validate(slot, settings, now):
    local = _local(slot.start)
    if slot.start < now:
        raise ValidationError(f'{local:%d.%m.%Y %H:%M}: прошедшее время недоступно для редактирования.')
    if slot.service != 'blocked' and not within_hours(slot.start, slot.duration, slot.travel_pair, settings):
        raise ValidationError(f'{local:%d.%m.%Y %H:%M}: встреча и дорога не помещаются в рабочий день.')
    # Same whole-day rules as public and normal admin bookings. Show useful
    # conflict coordinates, not personal data, and recheck in model.save().
    for problem in slot_problems(slot, settings):
        other = next((e for e in (problem.first, problem.second) if e and e.key != slot.pk), None)
        if other is None:
            raise ValidationError(f'{local:%d.%m.%Y %H:%M}: встреча и дорога не помещаются в рабочий день.')
        raise ValidationError(
            f'{local:%d.%m.%Y %H:%M}: конфликт с событием '
            f'{_local(other.start):%d.%m.%Y %H:%M}–{_local(other.end):%H:%M} '
            f'(включая время на дорогу).'
        )


@require_POST
def calendar_mutate(request, model_admin):
    _authorize(request)
    try:
        if len(request.body) > 16000:
            raise CalendarInputError('Слишком большой запрос.')
        payload = json.loads(request.body)
        if not isinstance(payload, dict):
            raise CalendarInputError('Некорректный запрос.')
        action = payload.get('action')
        if action not in ('create', 'edit', 'delete', 'delete_series', 'complete'):
            raise CalendarInputError('Выберите действие.')
        with transaction.atomic():
            settings = policy(lock=True)
            now = timezone.now()
            if action == 'create':
                service, category, travel, before, after, start, end, weeks, dates, label, route_address = _selection(payload)
                series = uuid.uuid4() if weeks > 1 else None
                count = 0
                for i in range(weeks):
                    for day in dates:
                        slot = CalendarSlot(
                            start=_start(day + timedelta(weeks=i), start), duration=end-start,
                            service=service, category=category, travel_minutes=travel,
                            travel_before_minutes=before, travel_after_minutes=after,
                            open=False, admin_label=label, series=series, route_address=route_address or '',
                        )
                        _validate(slot, settings, now)
                        slot.save()
                        model_admin.log_addition(request, slot, 'Создано в календаре')
                        count += 1
            else:
                pk = _integer(payload, 'id', 1, 2**63-1)
                slot = CalendarSlot.objects.select_for_update().filter(pk=pk).first()
                if action == 'complete':
                    if not slot:
                        raise ValidationError('Событие удалено. Обновите календарь.')
                    count = _complete(request, model_admin, slot, payload, now)
                    return JsonResponse({'ok': True, 'count': count})
                if not slot or not _editable(slot, now):
                    raise ValidationError('Событие изменилось или связано с заявкой. Обновите календарь.')
                if action == 'edit':
                    service, category, travel, before, after, start, end, _, dates, label, route_address = _selection(payload, edit=True)
                    slot.start, slot.duration = _start(dates[0], start), end-start
                    slot.service, slot.category, slot.travel_minutes = service, category, travel
                    slot.travel_before_minutes, slot.travel_after_minutes = before, after
                    slot.open, slot.admin_label = False, label
                    if service != 'blocked':
                        slot.route_address = ''
                    elif route_address is not None:
                        slot.route_address = route_address
                    _validate(slot, settings, now)
                    slot.save()
                    model_admin.log_change(request, slot, 'Изменено в календаре')
                    count = 1
                else:
                    if action == 'delete_series':
                        if not slot.series:
                            raise CalendarInputError('У события нет серии.')
                        # Preserve past occurrences and protect every linked booking.
                        targets = list(CalendarSlot.objects.select_for_update().filter(
                            series=slot.series, start__gte=now).order_by('start'))
                    else:
                        targets = [slot]
                    if any(not _editable(target, now) for target in targets):
                        raise ValidationError('В серии есть защищённая встреча. Ничего не удалено.')
                    model_admin.log_deletions(request, targets)
                    count = len(targets)
                    for target in targets:
                        target.delete()
        return JsonResponse({'ok': True, 'count': count})
    except CalendarInputError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except (ValueError, TypeError, OverflowError):
        return JsonResponse({'error': 'Проверьте выбранные даты, время и параметры события.'}, status=400)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=409)
    except IntegrityError:
        return JsonResponse({'error': 'Расписание изменилось. Обновите календарь; изменения не сохранены.'}, status=409)
