from modeltranslation.translator import TranslationOptions, register

from .models import AuthorSupport


@register(AuthorSupport)
class SupportTranslation(TranslationOptions):
    fields = ("message",)
