from modeltranslation.translator import TranslationOptions, register

from .models import PortfolioDocument


@register(PortfolioDocument)
class DocumentTranslation(TranslationOptions):
    fields = ("title",)
    required_languages = ()
