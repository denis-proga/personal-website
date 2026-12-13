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

    def clean_language(self):
        code = self.cleaned_data['language']
        if not ContactLanguage.objects.filter(code=code, visible=True).exists():
            raise forms.ValidationError('Unavailable')
        return code

    def clean_service(self):
        service = self.cleaned_data['service']
        if not service.visible:
            raise forms.ValidationError('Unavailable')
        return service

    def clean(self):
        data = super().clean()
        if data.get('mode') == 'visit' and not data.get('city'):
            self.add_error('city','Required')
        return data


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
    return JsonResponse({'services':services, 'page':page,'cases':cases,'languages':list(ContactLanguage.objects.filter(visible=True).order_by('pk').values_list('code',flat=True)),'slots':list(slots.values_list('start',flat=True)[:50]), 'reviews':list(ClientReview.objects.filter(published=True)
        .order_by('-pk').values_list('text',flat=True)[:30]), 'csrf':get_token(request)})


@require_POST
def submit(request):
    data = request.POST.copy()
    data['email'] = (request.user.email if owner(request) else data.get('email','')).strip().lower()
    form = RequestForm(data)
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
