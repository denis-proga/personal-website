from django.http import HttpResponse, JsonResponse
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import ResumeProfile
from .pdf import render_pdf
from .public import public_resume, resume_language


def published_profile(*, with_photo=False):
    profiles = ResumeProfile.objects.filter(pk=1, published=True)
    if not with_photo:
        profiles = profiles.defer("photo")
    return profiles.first()


@require_safe
@never_cache
def resume(request):
    profile = published_profile()
    if not profile:
        return JsonResponse({"available": False})
    return JsonResponse(public_resume(profile, resume_language(request.GET.get("lang", ""))))


@require_safe
@never_cache
def resume_photo(request):
    profile = published_profile(with_photo=True)
    if not profile or not profile.photo or not profile.photo_type:
        return HttpResponse(status=404)
    return HttpResponse(bytes(profile.photo), content_type=profile.photo_type)


@require_safe
@never_cache
def resume_pdf(request):
    profile = published_profile(with_photo=True)
    if not profile:
        return HttpResponse(status=404)

    data = public_resume(profile, resume_language(request.GET.get("lang", "")))
    name = data["name"].replace(" ", "-") or "portfolio"
    filename = f'CV-{name}-{data["language"].upper()}.pdf'
    response = HttpResponse(render_pdf(data, profile.photo), content_type="application/pdf")
    response["Content-Disposition"] = content_disposition_header(True, filename)
    return response
