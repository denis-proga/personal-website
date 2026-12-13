from django import forms
from django.contrib import admin
from modeltranslation.admin import TranslationAdmin
from PIL import Image, UnidentifiedImageError

from .models import PortfolioDocument

IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class DocumentForm(forms.ModelForm):
    title_ru = forms.CharField(max_length=180, required=False, label="Title [ru]")
    upload = forms.FileField(required=False, help_text="PDF, JPG, PNG or WebP, up to 12 MB.")

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        if not upload:
            if not self.instance.pk:
                raise forms.ValidationError("Choose a file.")
            return upload

        if upload.size > 12 * 1024 * 1024:
            raise forms.ValidationError("Choose a file up to 12 MB.")

        if upload.read(5) == b"%PDF-":
            self.upload_type = "application/pdf"
        else:
            upload.seek(0)
            try:
                with Image.open(upload) as photo:
                    self.upload_type = IMAGE_TYPES[photo.format]
                    photo.verify()
            except (OSError, KeyError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
                raise forms.ValidationError("Choose a valid PDF, JPG, PNG or WebP file.")
        upload.seek(0)
        return upload

    def clean(self):
        cleaned = super().clean()
        if not any((cleaned.get(f"title_{lang}") or "").strip() for lang in ("ru", "uk", "en", "es", "de")):
            raise forms.ValidationError("Enter a title in at least one language.")
        return cleaned


@admin.register(PortfolioDocument)
class PortfolioDocumentAdmin(TranslationAdmin):
    form = DocumentForm
    fields = ("title", "upload", "published", "order")
    list_display = ("__str__", "content_type", "published", "order")
    list_editable = ("published", "order")

    def get_queryset(self, request):
        return super().get_queryset(request).defer("content")

    def save_model(self, request, obj, form, change):
        upload = form.cleaned_data["upload"]
        if upload:
            obj.content = upload.read()
            obj.content_type = form.upload_type
        super().save_model(request, obj, form, change)
