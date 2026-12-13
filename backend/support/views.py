from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import AuthorSupport


@never_cache
@require_safe
def author_support(request):
    config = AuthorSupport.objects.filter(published=True).first()
    methods = {}
    if config and config.bizum_enabled and config.phone:
        methods["phone"] = config.phone
    if config and config.bank_enabled and config.iban and config.beneficiary:
        methods.update(iban=config.iban, beneficiary=config.beneficiary)
    if not methods:
        return JsonResponse({})
    languages = settings.MODELTRANSLATION_LANGUAGES
    requested = request.GET.get("lang", "").lower().split("-")[0]
    for code in (requested, *languages):
        if code in languages and (message := getattr(config, f"message_{code}")):
            methods["message"] = message
            break
    return JsonResponse(methods)
