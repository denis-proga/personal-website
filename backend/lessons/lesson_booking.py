"""Public lesson booking: a free time of the shared calendar, 1 to 2 hours.

The calendar, trips, limits and mail are exactly those of IT appointments.
Lessons opened manually by the owner keep their separate old endpoint.
"""
from datetime import date, timedelta
import json
import re
from uuid import UUID

from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from itdesk import rerouting, reschedule, routing
from itdesk.phone import normalize_phone
from itdesk.service_area import province_problem
from itdesk.views import book_fits, time_conflict

from .booking_protection import browser_response, check, error
from .client_auth import owner
from .models import LANGUAGES, Booking, CalendarSlot, Direction, LessonClientProfile
from .schedule import (LESSON_LENGTHS, booking_paused, eligible, end_of, fits, intervals,
                       month_availability, parse_start, policy, spec)
from .views import throttled

LEVELS = ('A0', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'unknown')
FAMILY = (2, 4)
AGES = (3, 99)
# Below this age another person has to give the data and accept the booking.
OWN_CONSENT_AGE = 14
ADULT = 18
ADDRESS = ('province', 'city', 'street', 'street_number', 'postal_code', 'address_kind',
           'block', 'staircase', 'floor', 'door', 'address_extra')
REQUIRED_ADDRESS = ('province', 'city', 'street', 'street_number', 'address_kind')
APARTMENT = ('block', 'staircase', 'floor', 'door')


def fault(code):
    return forms.ValidationError(code, code=code)


class LessonForm(forms.ModelForm):
    source = forms.ChoiceField(choices=LANGUAGES)
    target = forms.ChoiceField(choices=LANGUAGES)
    duration = forms.TypedChoiceField(choices=[(n, n) for n in LESSON_LENGTHS], coerce=int)
    preferred = forms.CharField(max_length=16)
    participants = forms.CharField(max_length=2000)

    class Meta:
        model = Booking
        fields = ('who', 'consultation_mode', 'contact_name', 'contact_relation', 'guardian_confirmed',
                  'phone', 'wishes', 'language') + ADDRESS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ('who', 'consultation_mode', 'phone', 'language'):
            self.fields[field].required = True

    def clean_phone(self):
        try:
            return normalize_phone(self.cleaned_data['phone'])
        except ValueError:
            raise fault('phone')

    def clean_preferred(self):
        try:
            if parse_start(self.cleaned_data['preferred']) <= timezone.now():
                raise ValueError
        except (ValueError, OverflowError):
            raise fault('futureTime')
        return self.cleaned_data['preferred']

    def clean_participants(self):
        """Names, ages and levels only; anything else is not accepted."""
        try:
            rows = json.loads(self.cleaned_data['participants'])
            if not isinstance(rows, list) or not 1 <= len(rows) <= FAMILY[1] or not all(isinstance(r, dict) for r in rows):
                raise ValueError
        except ValueError:
            raise fault('invalid')
        people = []
        for index, row in enumerate(rows):
            name, age, level = (row.get(key) for key in ('name', 'age', 'level'))
            name = ' '.join(name.split()) if isinstance(name, str) else ''
            if not name or len(name) > 80:
                self.person_errors[f'person-{index}-name'] = 'tooLong' if name else 'required'
            if isinstance(age, str) and age.isascii() and age.isdigit() and len(age) < 4:
                age = int(age)
            if type(age) is not int or not AGES[0] <= age <= AGES[1]:
                self.person_errors[f'person-{index}-age'] = 'age' if age not in (None, '') else 'required'
            if level not in LEVELS:
                self.person_errors[f'person-{index}-level'] = 'required'
            people.append({'name': name, 'age': age, 'level': level})
        if self.person_errors:
            raise fault('invalid')
        return people

    def full_clean(self):
        self.person_errors = {}
        super().full_clean()

    def clean(self):
        data = super().clean()
        if data.get('source') and data.get('source') == data.get('target'):
            self.add_error('target', fault('invalid'))
        self.clean_people(data)
        if data.get('consultation_mode') == 'home':
            for field in REQUIRED_ADDRESS:
                if not data.get(field) and field not in self.errors:
                    self.add_error(field, fault('required'))
            if data.get('address_kind') == 'house':
                for field in APARTMENT:
                    data[field] = ''
            problem = province_problem(data['province']) if data.get('province') else ''
            if problem:
                self.add_error('province', fault(problem))
        else:
            # Never keep an address for an online lesson.
            for field in ADDRESS:
                data[field] = ''
        return data

    def clean_people(self, data):
        who, people = data.get('who'), data.get('participants')
        if not who or not people:
            return
        minor = any(p['age'] < ADULT for p in people)
        if who == 'family':
            if len(people) < FAMILY[0]:
                self.add_error('participants', fault('familySize'))
        elif len(people) != 1:
            self.add_error('participants', fault('invalid'))
        elif who == 'child' and not minor:
            self.person_errors['person-0-age'] = 'childAge'
        elif who == 'me' and people[0]['age'] < OWN_CONSENT_AGE:
            self.person_errors['person-0-age'] = 'askParent'
        if who == 'me':
            data.update(contact_name=people[0]['name'], contact_relation='', guardian_confirmed=False)
        else:
            if not data.get('contact_name') and 'contact_name' not in self.errors:
                self.add_error('contact_name', fault('required'))
            if who == 'child' and not data.get('contact_relation') and 'contact_relation' not in self.errors:
                self.add_error('contact_relation', fault('required'))
            if who != 'child':
                data['contact_relation'] = ''
            if not minor:
                data['guardian_confirmed'] = False
            elif not data.get('guardian_confirmed'):
                self.add_error('guardian_confirmed', fault('required'))
        if self.person_errors:
            self.add_error('participants', fault('invalid'))

    def codes(self):
        known = ('required', 'futureTime', 'phone', 'provinceUnknown', 'provinceNotServed', 'familySize')
        found = {}
        for field, errors in self.errors.as_data().items():
            code = errors[0].code
            if field == 'participants' and self.person_errors:
                continue
            found[field] = ('chooseTime' if field == 'preferred' and code == 'required'
                            else 'tooLong' if code == 'max_length' else code if code in known else 'invalid')
        return found | self.person_errors


def learner_label(people):
    names = ', '.join(p['name'] for p in people)
    return names if len(names) <= 80 else names[:79] + '…'


@never_cache
@require_GET
def availability(request):
    try:
        month = request.GET.get('month', '')
        if not re.fullmatch(r'\d{4}-\d{2}', month):
            raise ValueError
        first = date.fromisoformat(month + '-01')
        if not 1900 <= first.year < 9999:
            raise ValueError
        until = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        length = request.GET.get('duration', '')
        minutes = int(length) if re.fullmatch(r'\d{2,3}', length) else 0
        place = request.GET.get('place', '')
        _, travel, _ = spec('lesson', place, minutes)
    except (ValueError, OverflowError):
        return JsonResponse({}, status=400)
    result = month_availability(first, until, 'lesson', place, policy(), minutes=minutes,
                                routing=bool(travel and routing.policy_snapshot()))
    if result.get('routing'):
        result['routingProvider'] = routing.provider()
    return JsonResponse(result)


def repeated(key, user):
    """The same submission sent twice returns the first result."""
    booking = Booking.objects.select_related('slot').filter(request_key=key).first()
    if not booking:
        return None
    if booking.owner_id != user.pk:
        return JsonResponse({}, status=409)
    return JsonResponse({'reference': booking.pk, 'routingState': booking.slot.routing_state if booking.slot_id else ''})


def pair(form):
    """The chosen languages. A pair is opened on first use, unless hidden."""
    direction, _ = Direction.objects.get_or_create(source=form.cleaned_data['source'], target=form.cleaned_data['target'])
    return direction if direction.visible else None


def remember(user, booking):
    """Only after an accepted booking with an explicit checkbox."""
    profile, _ = LessonClientProfile.objects.get_or_create(owner=user)
    profile.name, profile.phone = booking.contact_name, booking.phone
    profile.language = profile.language or booking.language
    profile.save(update_fields=['name', 'phone', 'language'])


@require_POST
def reserve(request):
    if not owner(request):
        return error('bookingAuth')
    try:
        key = UUID(request.POST.get('request_key', ''))
    except ValueError:
        return JsonResponse({'errors': {'__all__': 'invalid'}}, status=400)
    done = repeated(key, request.user)
    if done:
        return done
    if booking_paused():
        return error('bookingPaused')
    form = LessonForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'errors': form.codes()}, status=400)
    if throttled(request, 'lesson-booking', 10):
        return JsonResponse({}, status=429)
    data = form.cleaned_data
    booking = form.save(commit=False)
    booking.participants = data['participants']
    booking.learner = learner_label(data['participants'])
    booking.child = data['who'] == 'child'
    booking.owner, booking.request_key = request.user, key
    visit = routing.home_visit(booking)
    start = parse_start(data['preferred'])
    duration, travel, next_day = spec('lesson', booking.consultation_mode, data['duration'])
    context = plan = None
    if visit:
        # Limits and a preliminary schedule check come before any paid or
        # counted route request, which itself runs outside database locks.
        with transaction.atomic():
            settings = policy(lock=True)
            context = routing.capture(booking, start, duration)
            if context:
                _, denied = check(request)
                if denied is not None:
                    return browser_response(request, denied)
                if (not eligible(start, duration, 0, next_day, settings, timezone.now())
                        or not fits(start, duration, 0, intervals(start, end_of(start, duration)), settings,
                                    visit=True, provisional=True)):
                    return time_conflict()
        try:
            plan = routing.calculate(context, request.user.email)
        except routing.TooFar:
            return time_conflict('routeTooFar')
    try:
        with transaction.atomic():
            settings = policy(lock=True)
            done = repeated(key, request.user)
            if done:
                return done
            identity, denied = check(request)
            if denied is not None:
                return browser_response(request, denied)
            direction = pair(form)
            if not direction:
                return JsonResponse({'errors': {'target': 'unavailable'}}, status=409)
            if visit and routing.capture(booking, start, duration) != context:
                return time_conflict('routeTimeUnavailable')
            reserve_travel = plan[:2] if plan else travel
            if (not eligible(start, duration, reserve_travel, next_day, settings, timezone.now())
                    or not book_fits(start, duration, reserve_travel, settings, visit, plan, context)):
                return time_conflict('routeTimeUnavailable' if plan else 'timeUnavailable')
            if plan:
                rerouting.book_neighbors(context, plan)
            slot = CalendarSlot(start=start, duration=duration, service='lesson', open=False,
                auto_reserved=True, travel_minutes=travel,
                travel_before_minutes=plan.before if plan else None,
                travel_after_minutes=plan.after if plan else None,
                routing_state=plan.state if plan else '',
                **(rerouting.home_reserves(context, plan) if plan else {}))
            slot.trips_planned = True
            slot.save()
            booking.slot, booking.direction = slot, direction
            booking.client_identity, booking.created = identity, timezone.now()
            booking.save()
            if request.POST.get('rememberProfile') == 'true':
                remember(request.user, booking)
            from .notifications import queue_event
            queue_event('lessons', booking, 'confirmed', staff=True)
            if plan and plan.state == 'fallback':
                queue_event('lessons', booking, 'route', staff=True, client=False)
    except (ValidationError, IntegrityError):
        return time_conflict()
    return browser_response(request, JsonResponse(
        {'reference': booking.pk, 'routingState': slot.routing_state}, status=201))


class LessonSource(reschedule.Source):
    """Lets a client move a lesson with the same rules as an IT appointment."""
    scope, kind = 'lessons', 'lesson'

    def rows(self, request, ref):
        return Booking.objects.filter(pk=ref, owner=request.user)

    def movable(self, item, slot):
        return bool(not item.cancelled and not item.completed and slot and slot.auto_reserved)

    def moved(self, item, preferred):
        pass  # The slot is the only place where the time is kept.


def move_availability(request, pk):
    return reschedule.availability(request, pk, source=LessonSource())


def move(request, pk):
    return reschedule.move(request, pk, source=LessonSource())
