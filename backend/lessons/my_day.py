"""Owner-only phone page: today's clients and lessons, exact times, no blocks.

Work, college and personal events are never shown. They are still read,
because a departure time depends on the place before the appointment.
"""
from datetime import date, timedelta
from urllib.parse import urlencode

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.http import require_GET

from . import day_plan
from .models import CalendarSlot
from .schedule import MADRID, UTC, end_of

DAYS = ('Пн','Вт','Ср','Чт','Пт','Сб','Вс')
LONG_DAYS = ('Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье')
MONTHS = ('января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря')
WEEKS_AHEAD = 12
HOME_STAY = 180


def clock(instant):
    return f'{instant.astimezone(MADRID):%H:%M}'


def length(minutes):
    hours, rest = divmod(minutes, 60)
    return ' '.join(part for part in (f'{hours} ч' if hours else '', f'{rest} мин' if rest else '') if part) or '0 мин'


def monday(day):
    return day - timedelta(days=day.weekday())


def slots_between(first, last):
    """Slots starting on these Barcelona days, both included."""
    return list(CalendarSlot.objects.filter(
        start__gte=day_plan.edge(first, 0).astimezone(UTC), start__lt=day_plan.edge(last + timedelta(days=1), 0).astimezone(UTC))
        .select_related('inquiry', 'inquiry__service').prefetch_related('bookings__direction', 'bookings__owner').order_by('start'))


def place_of(item, visit):
    """Address lines and a map link; the same fields for IT and lessons."""
    building = f'{item.street} {item.street_number}'.strip()
    home = [f'{label} {value}' for label, value in (('корпус', item.block), ('подъезд', item.staircase),
            ('этаж', item.floor), ('дверь', item.door)) if value]
    destination = ', '.join(p for p in (building, item.postal_code, item.city, item.province, 'España') if p)
    return dict(address=', '.join(p for p in (building, item.city) if p) if visit else '',
        inside=' · '.join(home) if visit else '', extra=item.address_extra if visit else '',
        map='https://www.google.com/maps/dir/?' + urlencode(dict(api=1, destination=destination, travelmode='transit'))
            if visit and building and item.city else '')


def people(booking):
    """'София, 6 лет, A1' for every learner of a lesson booked in the form."""
    def years(age):
        few = age % 10 in (2, 3, 4) and age % 100 not in (12, 13, 14)
        return f'{age} год' if age % 10 == 1 and age % 100 != 11 else f'{age} года' if few else f'{age} лет'
    return [f"{p['name']}, {years(p['age'])}, " + ('уровень неизвестен' if p['level'] == 'unknown' else p['level'])
            for p in booking.participants]


def details(slot):
    """A client appointment for display, or None for anything else."""
    if slot.service == 'blocked':
        return None
    inquiry = getattr(slot, 'inquiry', None)
    if inquiry:
        visit = inquiry.mode == 'visit' or inquiry.consultation_mode == 'home'
        return dict(name=inquiry.name, kind='Выезд' if visit else 'Онлайн', visit=visit,
            service=inquiry.service.title if inquiry.service_id else '', format=inquiry.get_mode_display(),
            **place_of(inquiry, visit),
            task=inquiry.details, email=inquiry.email, phone=inquiry.phone, done=inquiry.status == 'done',
            link=reverse('admin:itdesk_inquiry_change', args=[inquiry.pk]),
            unchecked=slot.routing_state == 'fallback')
    booking = next((b for b in slot.bookings.all() if not b.cancelled), None)
    if booking and booking.participants:
        visit = booking.consultation_mode == 'home'
        contact = booking.contact_name
        if booking.contact_relation:
            contact += f' ({booking.get_contact_relation_display().lower()})'
        return dict(name=booking.learner, kind='Урок на дому' if visit else 'Урок онлайн', visit=visit,
            service=str(booking.direction), **place_of(booking, visit), people=people(booking),
            contact=contact if booking.who != 'me' else '', task=booking.wishes, email=booking.owner.email,
            phone=booking.phone, done=booking.completed, unchecked=slot.routing_state == 'fallback',
            link=reverse('admin:lessons_booking_change', args=[booking.pk]))
    if booking:
        return dict(name=booking.learner, kind='Урок', service=str(booking.direction) + (' · ребёнок' if booking.child else ''),
            done=booking.completed, link=reverse('admin:lessons_booking_change', args=[booking.pk]))
    # An open interval is only an offer; a closed one was added by the owner.
    if slot.open:
        return None
    return dict(name=slot.admin_label or ('Урок' if slot.service == 'lesson' else 'IT-встреча'),
        kind='Урок' if slot.service == 'lesson' else 'IT', link=reverse('admin:lessons_calendarslot_change', args=[slot.pk]))


def hint(slots, index):
    """What to do before this appointment, using the calendar's own reserves."""
    events = [day_plan.event(s) for s in slots]
    item = events[index]
    before = events[:index]
    place = next((n for n in range(index - 1, -1, -1) if events[n].placed), None)
    start = events[place] if place is not None else None
    if item.kind != day_plan.VISIT:
        # Online: a trip to the next client may have to come first.
        if start is None or start.kind != day_plan.VISIT or place != index - 1 or item.placed:
            return ''
        target = next((e for e in events[index + 1:] if e.placed), None)
        if target is None or target.kind != day_plan.VISIT:
            return ''
        trip = day_plan.leg(start, target)
        return f'Сначала дорога к клиенту на {clock(target.start)}: до {length(trip)}' if day_plan.minutes(start.end, item.start) >= trip else ''
    trip = day_plan.leg(start, item) if start else item.before
    if start and start.kind == day_plan.VISIT:
        if place != index - 1:
            arrived = day_plan.minutes(start.end, events[place + 1].start) >= trip
            return 'Ты уже рядом с клиентом' if arrived else ''
        gap = day_plan.minutes(start.end, item.start)
        a, b = slots[place], slots[index]
        out = a.home_after_minutes or a.home_before_minutes
        back = b.home_before_minutes or b.home_after_minutes
        if out and back and gap >= out + HOME_STAY + back:
            return f'Успеваешь домой примерно на {length(gap - out - back)}'
        wait = gap - trip
        return f'Дорога до {length(trip)}' + (f', потом ждать около {length(wait)}' if wait >= 15 else '')
    leave = item.start - timedelta(minutes=trip)
    if before and before[-1].end > leave:
        return ''
    return f'Выехать не позже {clock(leave)}'


def day_items(slots, now):
    items = []
    for index, slot in enumerate(slots):
        item = details(slot)
        if item:
            end = end_of(slot.start, slot.duration)
            items.append(item | dict(start=clock(slot.start), end=clock(end), hint='' if end <= now else hint(slots, index),
                past=end <= now, current=slot.start <= now < end))
    return items


def chosen_day(value, today):
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return today
    # The previous week leaves this page on Monday; history stays in the admin.
    return day if monday(today) <= day < monday(today) + timedelta(weeks=WEEKS_AHEAD + 1) else today


@require_GET
def my_day(request):
    with override('ru'):
        return page(request)


def page(request):
    if not (request.user.is_active and request.user.is_superuser and request.user.is_staff):
        raise PermissionDenied
    now = timezone.now()
    today = now.astimezone(MADRID).date()
    asked = request.GET.get('day', '')
    day = chosen_day(asked, today)
    if asked and day.isoformat() != asked:
        return redirect('my_day')
    first = monday(day)
    week = slots_between(first, first + timedelta(days=6))
    by_day = {first + timedelta(days=n): [] for n in range(7)}
    for slot in week:
        by_day[slot.start.astimezone(MADRID).date()].append(slot)
    home = reverse('my_day')

    def link(target):
        return home if target == today else f'{home}?day={target.isoformat()}'
    days = [dict(name=DAYS[d.weekday()], number=d.day, link=link(d), chosen=d == day, today=d == today,
                 count=sum(details(s) is not None for s in slots), label=f'{LONG_DAYS[d.weekday()]}, {d.day} {MONTHS[d.month-1]}')
            for d, slots in by_day.items()]
    last = first + timedelta(days=6)
    return TemplateResponse(request, 'admin/lessons/my_day.html', dict(
        days=days, items=day_items(by_day[day], now), title=f'{LONG_DAYS[day.weekday()]}, {day.day} {MONTHS[day.month-1]}',
        is_today=day == today, week=f'{first.day} {MONTHS[first.month-1]} – {last.day} {MONTHS[last.month-1]}',
        previous=link(today if first - timedelta(days=7) == monday(today) else first - timedelta(days=7)) if first > monday(today) else '',
        following=link(first + timedelta(days=7)) if first < monday(today) + timedelta(weeks=WEEKS_AHEAD) else '',
        today_link=home))
