"""Private, explicitly saved reusable contact defaults."""
from django import forms
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from itdesk.phone import normalize_phone
from .client_auth import owner
from .models import ClientProfile, LessonClientProfile, LANGUAGES

ADDRESS_LENGTHS = {'city':120, 'province':120, 'street':160, 'street_number':20,
    'postal_code':16, 'address_kind':10, 'block':30, 'staircase':30,
    'floor':20, 'door':20, 'address_extra':250}
REQUIRED_ADDRESS = ('city','province','street','street_number','address_kind')
APARTMENT_FIELDS = ('block','staircase','floor','door')


def profile_data(user, scope='it'):
    if scope == 'lessons':
        profile = LessonClientProfile.objects.filter(owner=user).first()
        return {'name':profile.name if profile else user.get_full_name(), 'phone':profile.phone if profile else '',
                'language':profile.language if profile else '', 'saveAddress':False, 'address':{}}
    profile = ClientProfile.objects.filter(owner=user).first()
    if not profile:
        return {'name':user.get_full_name(), 'phone':'', 'language':'', 'saveAddress':False, 'address':{}}
    address = {key:profile.address[key] for key in ADDRESS_LENGTHS
               if isinstance(profile.address.get(key), str) and profile.address[key]}
    return {'name':profile.name, 'phone':profile.phone, 'language':profile.language,
            'saveAddress':bool(address), 'address':address}


def remember_inquiry(user, inquiry):
    """Only invoked after an accepted request with an explicit checkbox."""
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.select_for_update().get(pk=user.pk)
    profile, _ = ClientProfile.objects.get_or_create(owner=user)
    profile.name = inquiry.name
    if not profile.language:
        profile.language = inquiry.language
    if inquiry.phone:
        profile.phone = inquiry.phone
    if (inquiry.mode == 'visit' or
            inquiry.mode in ('advice','project') and inquiry.consultation_mode == 'home'):
        address = {key:getattr(inquiry,key) for key in ADDRESS_LENGTHS if getattr(inquiry,key)}
        if all(address.get(key) for key in REQUIRED_ADDRESS):
            profile.address = address
    profile.save(update_fields=['name','language','phone','address'])


class ProfileForm(forms.Form):
    name = forms.CharField(max_length=100, required=False)
    phone = forms.CharField(max_length=40, required=False)
    language = forms.ChoiceField(choices=[('', '')]+LANGUAGES, required=False)
    saveAddress = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Discard address data altogether when opt-in is absent.
        if self.data.get('saveAddress') == 'true':
            for key, limit in ADDRESS_LENGTHS.items():
                self.fields[key] = forms.CharField(max_length=limit,
                    required=key in REQUIRED_ADDRESS)

    def clean_phone(self):
        value = self.cleaned_data['phone']
        if not value:
            return ''
        try:
            return normalize_phone(value)
        except ValueError:
            raise forms.ValidationError('Invalid phone', code='phone')

    def clean(self):
        data = super().clean()
        if data.get('saveAddress') and data.get('address_kind') not in ('house','apartment','other'):
            if 'address_kind' not in self.errors:
                self.add_error('address_kind', forms.ValidationError('Invalid building', code='invalid'))
        return data


@never_cache
@require_POST
@transaction.atomic
def update_profile(request):
    if not owner(request):
        return JsonResponse({'code':'bookingAuth'}, status=401)
    # Serialize profile changes against the same account, including first
    # creation; never accept an owner, email or quota value from the payload.
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
    scope = request.client_scope
    if scope == 'lessons':
        if request.POST.get('action') != 'save' or request.POST.get('saveAddress') != 'false':
            return JsonResponse({'code':'profileInvalid'}, status=400)
        form = ProfileForm(request.POST)
        if not form.is_valid():
            return JsonResponse({'code':'profileInvalid', 'errors':{
                key: errors[0].code for key, errors in form.errors.as_data().items()}}, status=400)
        data = form.cleaned_data
        LessonClientProfile.objects.update_or_create(owner=user, defaults={
            key: data[key] for key in ('name','phone','language')})
        return JsonResponse({'ok':True})
    if request.POST.get('action') == 'clearAddress':
        ClientProfile.objects.filter(owner=user).update(address={})
        return JsonResponse({'ok':True})
    if request.POST.get('action') != 'save' or request.POST.get('saveAddress') not in ('true','false'):
        return JsonResponse({'code':'profileInvalid'}, status=400)
    form = ProfileForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'code':'profileInvalid', 'errors':{
            key: errors[0].code for key, errors in form.errors.as_data().items()}}, status=400)
    data = form.cleaned_data
    address = {key:data[key] for key in ADDRESS_LENGTHS if data.get(key)} if data['saveAddress'] else {}
    if address.get('address_kind') == 'house':
        for key in APARTMENT_FIELDS:
            address.pop(key, None)
    ClientProfile.objects.update_or_create(owner=user, defaults={
        'name':data['name'],'phone':data['phone'],'language':data['language'],'address':address})
    return JsonResponse({'ok':True})
