from datetime import datetime
import re
from zoneinfo import ZoneInfo

from django import forms
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.translation import override
from django.utils import timezone
from lessons.models import CalendarSlot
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
            raise forms.ValidationError('Unavailable')
        return code

    def clean_service(self):
        service = self.cleaned_data['service']
        if not service or not service.visible:
            raise forms.ValidationError('Unavailable')
        return service

    def clean(self):
        data = super().clean()
        if data.get('mode') == 'visit' and not data.get('city'):
            self.add_error('city','Required')
        return data


# New clients use a separate endpoint so that an older server can never
# silently discard an address or phone number while deployments overlap.
ADDRESS_FIELDS = ('province','street','street_number','postal_code','address_kind',
    'block','staircase','floor','door','address_extra')
APARTMENT_FIELDS = ('block','staircase','floor','door')


class DetailedRequestForm(RequestForm):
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
            raise forms.ValidationError('Choose a valid future Madrid date and time.')
        return value

    def clean(self):
        data = super().clean()
        mode = data.get('mode')
        if mode == 'advice':
            if not data.get('consultation_mode'):
                self.add_error('consultation_mode','Required')
            if data.get('consultation_mode') == 'home':
                for field in ('city','province','street','street_number','address_kind'):
                    if not data.get(field):
                        self.add_error(field,'Required')
                if data.get('address_kind') == 'house':
                    for field in APARTMENT_FIELDS:
                        data[field] = ''
                return data
        else:
            data['consultation_mode'] = ''
        # Hidden address data must not accidentally be stored for online work.
        if mode != 'visit':
            data['city'] = ''
        for field in ADDRESS_FIELDS:
            data[field] = ''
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
    return JsonResponse({'requestVersion':2, 'services':services, 'page':page,'cases':cases,'languages':list(ContactLanguage.objects.filter(visible=True).order_by('pk').values_list('code',flat=True)),'slots':list(slots.values_list('start',flat=True)[:50]), 'reviews':list(ClientReview.objects.filter(published=True)
        .order_by('-pk').values_list('text',flat=True)[:30]), 'csrf':get_token(request)})


@require_POST
def submit(request):
    return save_request(request, RequestForm)


@require_POST
def submit_v2(request):
    form_class = CallbackForm if request.POST.get("mode") == "callback" else DetailedRequestForm
    return save_request(request, form_class)


def save_request(request, form_class):
    data = request.POST.copy()
    data['email'] = (request.user.email if owner(request) else data.get('email','')).strip().lower()
    form = form_class(data)
    if not form.is_valid():
        return JsonResponse({'fields':list(form.errors)},status=400)
    if throttled(request,'it-request',10):
        return JsonResponse({}, status=429)
    with transaction.atomic():
        inquiry = form.save()
        InquiryNotice.objects.create(inquiry=inquiry, staff=True)
    return JsonResponse({'reference':str(inquiry.ref)}, status=201)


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
    if not owner(request):
        return JsonResponse({}, status=401)
    inquiry = Inquiry.objects.select_for_update().filter(ref=ref, email=request.user.email.lower()).first()
    if not inquiry:
        return JsonResponse({}, status=404)
    if inquiry.status == 'cancelled':
        return JsonResponse({})
    if inquiry.status == 'done' or (inquiry.slot_id and inquiry.slot.start <= timezone.now()):
        return JsonResponse({}, status=409)
    inquiry.slot = None
    inquiry.status = 'cancelled'
    inquiry.save(update_fields=['slot','status'])
    InquiryNotice.objects.create(inquiry=inquiry, staff=True)
    return JsonResponse({})
