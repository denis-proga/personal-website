from django.contrib import admin
from projects.catalog_admin import PublishCatalogOnAdminChange
from modeltranslation.admin import TranslationAdmin
from .models import ClientReview, ContactLanguage, Inquiry, InquiryNotice, PageText, Service


@admin.register(Service)
class ServiceAdmin(PublishCatalogOnAdminChange, TranslationAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ('title', 'audience', 'order', 'visible')
    list_editable = ('order', 'visible')
    filter_horizontal = ('examples',)


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = ('name', 'service', 'mode', 'created', 'status', 'slot')
    list_filter = ('status', 'mode', 'language')
    search_fields = ('name', 'email', 'phone', 'details')
    readonly_fields = ('ref','created','email','name','mode','language','city','details','preferred','service','phone','consultation_mode','province','street',
        'street_number','postal_code','address_kind','block','staircase','floor','door','address_extra')
    def get_readonly_fields(self, request, obj=None):
        if obj and obj.mode == 'callback':
            return tuple(field for field in self.readonly_fields if field != 'service')
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if {'status','slot','reply'}.intersection(form.changed_data):
            InquiryNotice.objects.get_or_create(inquiry=obj, staff=False)

    def has_add_permission(self, request):
        return False


@admin.register(ClientReview)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('inquiry','published')
    readonly_fields = ('inquiry','text')
    def has_add_permission(self, request):
        return False

@admin.register(PageText)
class PageTextAdmin(PublishCatalogOnAdminChange, admin.ModelAdmin):
    actions = ["publish_public_catalogues"]

admin.site.register(ContactLanguage)
