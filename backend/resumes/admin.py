from django import forms
from django.contrib import admin
from modeltranslation.admin import TabbedTranslationAdmin, TranslationStackedInline

from .models import ResumeEntry, ResumeProfile, ResumeSection


class ResumeProfileForm(forms.ModelForm):
    upload_photo = forms.ImageField(required=False, help_text="JPEG, PNG or WebP, up to 2 MB.")
    remove_photo = forms.BooleanField(required=False)

    def clean_upload_photo(self):
        image = self.cleaned_data["upload_photo"]
        if image and (image.size > 2 * 1024 * 1024 or image.image.format not in {"JPEG", "PNG", "WEBP"}):
            raise forms.ValidationError("Choose a JPEG, PNG or WebP file up to 2 MB.")
        return image


@admin.register(ResumeProfile)
class ResumeProfileAdmin(TabbedTranslationAdmin):
    form = ResumeProfileForm
    fields = ("published", "name", "role", "location", "email", "phone",
              "has_photo", "upload_photo", "remove_photo")
    readonly_fields = ("has_photo",)
    list_display = ("__str__", "published", "has_photo")

    @admin.display(boolean=True, description="Photo saved")
    def has_photo(self, obj):
        return bool(obj and obj.photo_type)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not ResumeProfile.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        image = form.cleaned_data["upload_photo"]
        if image:
            obj.photo = image.read()
            obj.photo_type = image.content_type
        elif form.cleaned_data["remove_photo"]:
            obj.photo = None
            obj.photo_type = ""
        super().save_model(request, obj, form, change)


class ResumeEntryInline(TranslationStackedInline):
    model = ResumeEntry
    extra = 0


@admin.register(ResumeSection)
class ResumeSectionAdmin(TabbedTranslationAdmin):
    list_display = ("label", "column", "layout", "order", "visible")
    list_editable = ("order", "visible")
    list_filter = ("column", "layout", "visible")
    inlines = (ResumeEntryInline,)
