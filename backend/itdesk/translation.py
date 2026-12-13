from modeltranslation.translator import register, TranslationOptions
from .models import Service


@register(Service)
class ServiceTranslation(TranslationOptions):
    fields = ('title', 'skills')
