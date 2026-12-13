from django.contrib import admin
from modeltranslation.admin import TranslationAdmin

from .models import AuthorSupport


@admin.register(AuthorSupport)
class SupportAdmin(TranslationAdmin):
    fieldsets = (
        (None, {"fields": ("published", "message")}),
        ("Bizum", {"fields": ("bizum_enabled", "phone")}),
        ("Банковский перевод", {"fields": ("bank_enabled", "beneficiary", "iban")}),
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not AuthorSupport.objects.exists()

    def save_model(self, request, obj, form, change):
        obj.pk = 1
        super().save_model(request, obj, form, change)
