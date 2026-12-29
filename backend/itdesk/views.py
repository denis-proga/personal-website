from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo

from django import forms
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from uuid import UUID
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.translation import override
from django.utils import timezone
from lessons.models import CalendarSlot
from lessons.booking_protection import check as check_booking, error as booking_error, browser_response
from lessons.schedule import MADRID, policy, spec, parse_start, eligible, month_availability, public_week, booking_paused, end_of, fits, intervals
from projects.models import Project
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from lessons.views import owner, throttled
from lessons.reviews import published, submit_it, REVIEW_VERSION
from . import rerouting, routing
from .service_area import province_problem
from .models import ContactLanguage, PageText, ClientReview, Inquiry, Service, LANGUAGES


class RequestForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = ('service','mode','name','email','language','city','details','preferred')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['service'].required = True
        self.fields['mode'].choices = [(value, label) for value, label in self.fields['mode'].choices if value != 'callback']

    def clean_language(self):
        code = self.cleaned_data['language']
        if not ContactLanguage.objects.filter(code=code, visible=True).exists():
            raise forms.ValidationError('Unavailable',code='unavailable')
        return code

    def clean_service(self):
        service = self.cleaned_data['service']
        if not service or not service.visible:
            raise forms.ValidationError('Unavailable',code='unavailable')
        return service

    def clean(self):
        data = super().clean()
        if data.get('mode') == 'visit' and not data.get('city'):
            self.add_error('city',forms.ValidationError('Required',code='required'))
        return data


# New clients use a separate endpoint so that an older server can never
# silently discard an address or phone number while deployments overlap.
ADDRESS_FIELDS = ('province','street','street_number','postal_code','address_kind',
    'block','staircase','floor','door','address_extra')
APARTMENT_FIELDS = ('block','staircase','floor','door')


class DetailedRequestForm(RequestForm):
    full_visit_address = False
    project_method = False

    class Meta(RequestForm.Meta):
        fields = RequestForm.Meta.fields + ('consultation_mode',) + ADDRESS_FIELDS

    def clean_preferred(self):
        value = self.cleaned_data['preferred']
        if not value:
            return value
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', value):
                raise ValueError
            local = datetime.strptime(value, '%Y-%m-%d %H:%M')
            madrid = ZoneInfo('Europe/Madrid')
            aware = local.replace(tzinfo=madrid)
            # Reject nonexistent local times during the spring DST change.
            if aware.astimezone(ZoneInfo('UTC')).astimezone(madrid).replace(tzinfo=None) != local:
                raise ValueError
            if aware <= timezone.now():
                raise ValueError
        except (ValueError, OverflowError):
            raise forms.ValidationError('Choose a valid future Madrid date and time.',code='futureTime')
        return value

    def clean(self):
        data = super().clean()
        mode = data.get('mode')
        meeting = mode == 'advice' or (mode == 'project' and self.project_method)
        if meeting:
            if not data.get('consultation_mode') and 'consultation_mode' not in self.errors:
                self.add_error('consultation_mode',forms.ValidationError('Required',code='required'))
        else:
            data['consultation_mode'] = ''
        home = (meeting and data.get('consultation_mode') == 'home') or (mode == 'visit' and self.full_visit_address)
        if home:
            for field in ('city','province','street','street_number','address_kind'):
                if not data.get(field) and field not in self.errors:
                    self.add_error(field,forms.ValidationError('Required',code='required'))
            if data.get('address_kind') == 'house':
                for field in APARTMENT_FIELDS:
                    data[field] = ''
            return data
        # Never store address data for online work, even from a crafted request.
        if mode != 'visit':
            data['city'] = ''
        for field in ADDRESS_FIELDS:
            data[field] = ''
        return data


class PolishedRequestForm(DetailedRequestForm):
    full_visit_address = True

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['preferred'].required = True

    def clean_language(self):
        # The site language, not an editable catalogue preference, is sent by
        # the new client. The model still limits it to the five supported codes.
        return self.cleaned_data['language']


class BookingRequestForm(PolishedRequestForm):
    project_method = True

    def clean(self):
        data = super().clean()
        # Online formats have already dropped the address at this point.
        if data.get('province') and data.get('mode') in ('visit','advice','project'):
            problem = province_problem(data['province'])
            if problem:
                self.add_error('province',forms.ValidationError('Choose a served province.',code=problem))
        return data


class CallbackForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = ('name','email','language','phone','details')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['phone'].required = True

    def clean_phone(self):
        phone = self.cleaned_data['phone']
        digits = re.sub(r'[^0-9]', '', phone)
        if not re.fullmatch(r'\+?[0-9 ()\-.]+', phone) or not 7 <= len(digits) <= 15:
            raise forms.ValidationError('Enter a valid telephone number.')
        return phone

    def save(self, commit=True):
        self.instance.mode = 'callback'
        self.instance.service = None
        return super().save(commit=commit)


class PolishedCallbackForm(CallbackForm):
    def clean_phone(self):
        from .phone import normalize_phone
        try:
            return normalize_phone(self.cleaned_data['phone'])
        except ValueError:
            raise forms.ValidationError('Enter a valid telephone number.',code='phone')


@never_cache
@require_GET
def catalog(request):
    lang = request.GET.get('lang')
    lang = lang if lang in dict(LANGUAGES) else 'en'
    with override(lang):
        services = [{'id':s.pk, 'title':s.title, 'skills':s.skills.splitlines(), 'audience':s.audience,
            'examples':[{'title':p.title,'slug':p.slug} for p in s.examples.all() if p.slug]}
            for s in Service.objects.filter(visible=True).prefetch_related('examples')]
        projects = list(Project.objects.exclude(slug__isnull=True).exclude(slug='').order_by('order','pk')[:3])
        cases = [{'title':p.title,'slug':p.slug,'description':p.short_description} for p in projects]
    page = PageText.objects.filter(language=lang).values('heading','introduction','area').first()
    slots = CalendarSlot.objects.filter(service='it', open=True, inquiry__isnull=True, start__gt=timezone.now()).order_by('start')
    if booking_paused():
        slots = slots.none()
    from .location_search import configured
    return JsonResponse({'bookingPaused':booking_paused(),'routingEnabled':bool(routing.policy_snapshot()),'routingProvider':routing.provider(),'locationSearchVersion':2 if configured() else 0,'reviewVersion':REVIEW_VERSION, 'requestVersion':2, 'requestFormVersion':3, 'bookingVersion':1, 'bookingProtectionVersion':1, 'profileVersion':1, 'scheduleVersion':1, 'services':services, 'page':page,'cases':cases,'languages':list(ContactLanguage.objects.filter(visible=True).order_by('pk').values_list('code',flat=True)),'slots':list(slots.values_list('start',flat=True)[:50]), 'reviews':list(published('it')
        .order_by('-pk').values_list('text',flat=True)[:30]), 'csrf':get_token(request)})


@require_POST
def submit(request):
    return save_request(request, RequestForm)


@require_POST
def submit_v2(request):
    form_class = CallbackForm if request.POST.get("mode") == "callback" else DetailedRequestForm
    return save_request(request, form_class)


@require_POST
def submit_v3(request):
    form_class = PolishedCallbackForm if request.POST.get('mode') == 'callback' else PolishedRequestForm
    return save_request(request, form_class, detailed_errors=True)


@never_cache
@require_GET
def availability(request):
    try:
        month = request.GET.get('month','')
        if not re.fullmatch(r'\d{4}-\d{2}', month):
            raise ValueError
        first = date.fromisoformat(month+'-01')
        until = (first.replace(day=28)+timedelta(days=4)).replace(day=1)
        mode = request.GET.get('mode','')
        method = request.GET.get('consultation_mode','')
        _, travel, _ = spec(mode, method)
        if first.year < 1900 or first.year >= 9999:
            raise ValueError
    except (ValueError, OverflowError):
        return JsonResponse({}, status=400)
    result = month_availability(first, until, mode, method, policy(), routing=bool(travel and routing.policy_snapshot()))
    if result.get('routing'):
        result['routingProvider'] = routing.provider()
    return JsonResponse(result)


@never_cache
@require_GET
def weekly_schedule(request):
    offset = request.GET.get('week', '0')
    if not re.fullmatch(r'[0-4]', offset):
        return JsonResponse({}, status=400)
    return JsonResponse(public_week(int(offset), policy()))


def time_conflict(code='timeUnavailable'):
    return JsonResponse({'fields':['preferred'],'errors':{'preferred':code}}, status=409)


@require_POST
def submit_v4(request):
    form_class = PolishedCallbackForm if request.POST.get('mode') == 'callback' else BookingRequestForm
    return save_request(request, form_class, detailed_errors=True, reserve=True)


def book_fits(start, duration, travel, settings, visit, plan, context):
    others = intervals(start, end_of(start, duration))
    if plan:
        others = rerouting.planned(others, context, plan)
    return fits(start, duration, travel, others, settings, visit=visit)


def save_request(request, form_class, detailed_errors=False, reserve=False):
    if not owner(request):
        return booking_error('bookingAuth')
    data = request.POST.copy()
    data['email'] = request.user.email.strip().lower()
    key = None
    if reserve:
        try:
            key = UUID(data.get('request_key',''))
        except (ValueError, AttributeError):
            return JsonResponse({'errors':{'__all__':'invalid'}},status=400)
        existing = Inquiry.objects.filter(request_key=key).first()
        if existing:
            if existing.email != data['email']:
                return JsonResponse({},status=409)
            return JsonResponse({'reference':str(existing.ref),'routingState':existing.slot.routing_state if existing.slot_id else ''},status=200)
    if booking_paused():
        return booking_error('bookingPaused')
    form = form_class(data)
    if not form.is_valid():
        payload = {'fields':list(form.errors)}
        if detailed_errors:
            codes = {}
            for field, errors in form.errors.as_data().items():
                code = errors[0].code
                if field == 'preferred' and code == 'required':
                    code = 'chooseTime'
                elif field == 'email' and code == 'invalid':
                    code = 'email'
                elif code == 'max_length':
                    code = 'tooLong'
                elif code not in ('required','futureTime','phone','unavailable','provinceUnknown','provinceNotServed'):
                    code = 'invalid'
                codes[field] = code
            payload['errors'] = codes
        return JsonResponse(payload,status=400)
    if throttled(request,'it-request',10):
        return JsonResponse({}, status=429)
    inquiry = form.save(commit=False)
    routed_visit = reserve and routing.home_visit(inquiry)
    context = plan = None
    if routed_visit:
        try:
            start = parse_start(inquiry.preferred)
            duration, base_travel, next_day = spec(inquiry.mode, inquiry.consultation_mode)
            with transaction.atomic():
                schedule = policy(lock=True)
                context = routing.capture(inquiry,start,duration)
                if context:
                    _, denied = check_booking(request)
                    if denied is not None:
                        return browser_response(request, denied)
                    if (not eligible(start,duration,0,next_day,schedule,timezone.now())
                            or not fits(start,duration,0,intervals(start,end_of(start,duration)),schedule,visit=True,provisional=True)):
                        return time_conflict()
            plan = routing.calculate(context, data['email'])
        except routing.TooFar:
            return time_conflict('routeTooFar')
        except (ValueError, OverflowError):
            return time_conflict()
    try:
        with transaction.atomic():
            settings = policy(lock=True)
            if key:
                existing = Inquiry.objects.filter(request_key=key).first()
                if existing:
                    if existing.email != data['email']:
                        return JsonResponse({},status=409)
                    return JsonResponse({'reference':str(existing.ref),'routingState':existing.slot.routing_state if existing.slot_id else ''},status=200)
            inquiry.request_key = key
            identity, denied = check_booking(request)
            if denied is not None:
                return browser_response(request, denied)
            inquiry.client_identity = identity
            inquiry.email_verified = True
            if reserve and inquiry.mode != 'callback':
                start = parse_start(inquiry.preferred)
                duration, travel, next_day = spec(inquiry.mode, inquiry.consultation_mode)
                if routed_visit and routing.capture(inquiry,start,duration) != context:
                    return time_conflict('routeTimeUnavailable')
                reserve_travel = plan[:2] if plan else travel
                if (not eligible(start,duration,reserve_travel,next_day,settings,timezone.now())
                        or not book_fits(start,duration,reserve_travel,settings,routed_visit,plan,context)):
                    return time_conflict('routeTimeUnavailable' if plan else 'timeUnavailable')
                # Only calendar reserves are persisted, not Google response data.
                if plan:
                    # Before the new slot is validated: its two trips replace
                    # the neighbors' previous ones.
                    rerouting.book_neighbors(context, plan)
                slot = CalendarSlot(start=start, duration=duration,
                    service='it', open=False, auto_reserved=True, travel_minutes=travel,
                    travel_before_minutes=plan[0] if plan else None,
                    travel_after_minutes=plan[1] if plan else None,
                    routing_state=plan.state if plan else '',
                    **(rerouting.home_reserves(context, plan) if plan else {}))
                slot.trips_planned = True
                slot.save()
                inquiry.slot = slot
                inquiry.status = 'confirmed'
            inquiry.save()
            if reserve and data.get('rememberProfile') == 'true':
                from lessons.profile import remember_inquiry
                remember_inquiry(request.user, inquiry)
            from lessons.notifications import queue_event
            queue_event("it", inquiry, "confirmed" if inquiry.status == "confirmed" else "received", staff=True)
            if plan and plan.state == 'fallback':
                queue_event('it', inquiry, 'route', staff=True, client=False)
    except (ValidationError, IntegrityError, ValueError):
        if reserve and data.get('mode') != 'callback':
            return time_conflict()
        raise
    return browser_response(request, JsonResponse({'reference':str(inquiry.ref),'routingState':inquiry.slot.routing_state if inquiry.slot_id else ''}, status=201))


@never_cache
@require_GET
def requests(request):
    if not owner(request):
        return JsonResponse({'email':'','items':[]})
    items = Inquiry.objects.filter(email=request.user.email.lower()).select_related('slot','clientreview').order_by('-created')
    from lessons.profile import profile_data
    from lessons.client_updates import unread_count
    return JsonResponse({'unreadCount':unread_count(request),'email':request.user.email,'profile':profile_data(request.user),'items':[{'ref':str(i.ref),'service':i.service_id,'mode':i.mode,
        'status':i.status,'details':i.details,'reply':i.reply,'start':i.slot.start if i.slot else None,
        'duration':i.slot.duration if i.slot else None,'reviewed':hasattr(i,'clientreview')} for i in items]})


# Legacy clients use the same validated submission; no text-only bypass.
review = submit_it


@require_POST
@transaction.atomic
def cancel(request, ref):
    from lessons.appointment_policy import can_change_appointment, matches_expected_slot
    if not owner(request):
        return JsonResponse({}, status=401)
    policy(lock=True)
    inquiry = Inquiry.objects.select_for_update().filter(ref=ref, email=request.user.email.lower()).first()
    if not inquiry:
        return JsonResponse({}, status=404)
    if inquiry.status == 'cancelled':
        return JsonResponse({})
    if inquiry.status == 'done':
        return JsonResponse({}, status=409)
    if not matches_expected_slot(request.POST, inquiry.slot):
        return JsonResponse({'code':'appointmentChanged'},status=409)
    if inquiry.slot_id and not can_change_appointment(inquiry.slot.start):
        return JsonResponse({'code':'changeTooLate'}, status=409)
    inquiry.slot = None
    inquiry.status = 'cancelled'
    inquiry.save(update_fields=['slot','status'])
    from lessons.notifications import queue_event
    queue_event("it", inquiry, "cancelled", staff=True)
    return JsonResponse({})
