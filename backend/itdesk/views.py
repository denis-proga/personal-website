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
from lessons.schedule import MADRID, policy, spec, parse_start, eligible, month_availability, public_week
from projects.models import Project
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from lessons.views import owner, throttled
from .models import InquiryNotice, ContactLanguage, PageText, ClientReview, Inquiry, Service, LANGUAGES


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


# The private callback accepts explicitly selected international prefixes.
CALLING_CODES = set(
    '1 7 20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 '
    '64 65 66 81 82 84 86 90 91 92 93 94 95 98 211 212 213 216 218 220 221 222 223 224 225 226 227 228 229 230 231 232 '
    '233 234 235 236 237 238 239 240 241 242 243 244 245 246 247 248 249 250 251 252 253 254 255 256 257 258 260 261 262 263 264 265 '
    '266 267 268 269 290 291 297 298 299 350 351 352 353 354 355 356 357 358 359 370 371 372 373 374 375 376 377 378 380 381 382 383 '
    '385 386 387 389 420 421 423 500 501 502 503 504 505 506 507 508 509 590 591 592 593 594 595 596 597 598 599 670 672 673 674 675 '
    '676 677 678 679 680 681 682 683 685 686 687 688 689 690 691 692 850 852 853 855 856 880 886 960 961 962 963 964 965 966 967 968 '
    '970 971 972 973 974 975 976 977 992 993 994 995 996 998 '
.split())
NATIONAL_LENGTHS = {'34':9,'380':9,'7':10,'1':10,'33':9,'351':9,'48':9,'52':10,'57':10,'56':9}


class PolishedCallbackForm(CallbackForm):
    def clean_phone(self):
        value = self.cleaned_data['phone']
        match = re.fullmatch(r'\+([0-9]{1,3}) ([0-9 ]+)',value)
        if match:
            code,number = match.groups()
            digits = number.replace(' ','')
            exact = NATIONAL_LENGTHS.get(code)
            if (code in CALLING_CODES and 7 <= len(code)+len(digits) <= 15
                    and len(digits)>=4 and (exact is None or len(digits)==exact)):
                return '+'+code+' '+' '.join(number.split())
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
    return JsonResponse({'requestVersion':2, 'requestFormVersion':3, 'bookingVersion':1, 'bookingProtectionVersion':1, 'scheduleVersion':1, 'services':services, 'page':page,'cases':cases,'languages':list(ContactLanguage.objects.filter(visible=True).order_by('pk').values_list('code',flat=True)),'slots':list(slots.values_list('start',flat=True)[:50]), 'reviews':list(ClientReview.objects.filter(published=True)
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
        spec(mode, method)
        if first.year < 1900 or first.year >= 9999:
            raise ValueError
    except (ValueError, OverflowError):
        return JsonResponse({}, status=400)
    return JsonResponse(month_availability(first, until, mode, method, policy()))


@never_cache
@require_GET
def weekly_schedule(request):
    offset = request.GET.get('week', '0')
    if not re.fullmatch(r'[0-4]', offset):
        return JsonResponse({}, status=400)
    return JsonResponse(public_week(int(offset), policy()))


def time_conflict():
    return JsonResponse({'fields':['preferred'],'errors':{'preferred':'timeUnavailable'}}, status=409)


@require_POST
def submit_v4(request):
    form_class = PolishedCallbackForm if request.POST.get('mode') == 'callback' else BookingRequestForm
    return save_request(request, form_class, detailed_errors=True, reserve=True)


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
            return JsonResponse({'reference':str(existing.ref)},status=200)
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
                elif code not in ('required','futureTime','phone','unavailable'):
                    code = 'invalid'
                codes[field] = code
            payload['errors'] = codes
        return JsonResponse(payload,status=400)
    if throttled(request,'it-request',10):
        return JsonResponse({}, status=429)
    try:
        with transaction.atomic():
            settings = policy(lock=True)
            if key:
                existing = Inquiry.objects.filter(request_key=key).first()
                if existing:
                    if existing.email != data['email']:
                        return JsonResponse({},status=409)
                    return JsonResponse({'reference':str(existing.ref)},status=200)
            inquiry = form.save(commit=False)
            inquiry.request_key = key
            identity, denied = check_booking(request)
            if denied is not None:
                return browser_response(request, denied)
            inquiry.client_identity = identity
            inquiry.email_verified = True
            if reserve and inquiry.mode != 'callback':
                start = parse_start(inquiry.preferred)
                duration, travel, next_day = spec(inquiry.mode, inquiry.consultation_mode)
                if not eligible(start,duration,travel,next_day,settings,timezone.now()):
                    return time_conflict()
                # No slot is published to the lesson/legacy IT lists.
                inquiry.slot = CalendarSlot.objects.create(start=start, duration=duration,
                    service='it', open=False, auto_reserved=True, travel_minutes=travel)
                inquiry.status = 'confirmed'
            inquiry.save()
            InquiryNotice.objects.create(inquiry=inquiry, staff=True)
    except (ValidationError, IntegrityError, ValueError):
        if reserve and data.get('mode') != 'callback':
            return time_conflict()
        raise
    return browser_response(request, JsonResponse({'reference':str(inquiry.ref)}, status=201))


@never_cache
@require_GET
def requests(request):
    if not owner(request):
        return JsonResponse({'email':'','items':[]})
    items = Inquiry.objects.filter(email=request.user.email.lower()).select_related('slot','clientreview').order_by('-created')
    return JsonResponse({'email':request.user.email,'items':[{'ref':str(i.ref),'service':i.service_id,'mode':i.mode,
        'status':i.status,'details':i.details,'reply':i.reply,'start':i.slot.start if i.slot else None,
        'duration':i.slot.duration if i.slot else None,'reviewed':hasattr(i,'clientreview')} for i in items]})


@require_POST
def review(request, ref):
    if not owner(request):
        return JsonResponse({},status=401)
    inquiry = Inquiry.objects.filter(ref=ref, email=request.user.email.lower(),status='done').first()
    if not inquiry:
        return JsonResponse({},status=404)
    text = request.POST.get('text','').strip()
    if not 1 <= len(text) <= 1500:
        return JsonResponse({},status=400)
    _,created = ClientReview.objects.get_or_create(inquiry=inquiry, defaults={'text':text})
    return JsonResponse({},status=201 if created else 409)


@require_POST
@transaction.atomic
def cancel(request, ref):
    from lessons.appointment_policy import can_change_appointment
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
    if inquiry.slot_id and not can_change_appointment(inquiry.slot.start):
        return JsonResponse({'code':'changeTooLate'}, status=409)
    inquiry.slot = None
    inquiry.status = 'cancelled'
    inquiry.save(update_fields=['slot','status'])
    InquiryNotice.objects.create(inquiry=inquiry, staff=True)
    return JsonResponse({})
