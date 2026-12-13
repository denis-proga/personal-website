from modeltranslation.translator import TranslationOptions, register

from .models import ResumeEntry, ResumeProfile, ResumeSection


@register(ResumeProfile)
class ProfileTranslation(TranslationOptions):
    fields = ("name", "role", "location")


@register(ResumeSection)
class SectionTranslation(TranslationOptions):
    fields = ("heading",)


@register(ResumeEntry)
class EntryTranslation(TranslationOptions):
    fields = ("title", "subtitle", "period", "description", "bullets")
