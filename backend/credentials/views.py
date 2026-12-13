from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import PortfolioDocument

LANGUAGES = ("es", "ru", "en", "uk", "de")


def document_title(document, language):
    for code in dict.fromkeys((language, *LANGUAGES)):
        title = (getattr(document, f"title_{code}", "") or "").strip()
        if title:
            return title
    return document.title


@never_cache
@require_safe
def documents(request):
    language = request.GET.get("lang", "").lower().split("-")[0]
    entries = PortfolioDocument.objects.filter(published=True).defer("content")
    data = [
        {"id": entry.pk, "title": document_title(entry, language), "type": entry.content_type}
        for entry in entries
    ]
    return JsonResponse(data, safe=False)


@never_cache
@require_safe
def document_file(request, pk):
    entries = PortfolioDocument.objects.filter(published=True)
    if request.method == "HEAD":
        entries = entries.defer("content")
    entry = entries.filter(pk=pk).first()
    if not entry:
        return HttpResponse(status=404)

    content = b"" if request.method == "HEAD" else bytes(entry.content)
    response = HttpResponse(content, content_type=entry.content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response
