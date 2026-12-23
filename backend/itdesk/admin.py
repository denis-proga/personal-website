from django.contrib import admin
from django import forms
from django.db import transaction
from django.urls import reverse
from django.utils.html import format_html
from lessons.schedule import policy
from lessons.admin_reviews import ReviewModerationAdmin
from projects.catalog_admin import PublishCatalogOnAdminChange
from projects.review_admin import schedule_review_snapshot
from modeltranslation.admin import TranslationAdmin
from .models import ClientReview, ContactLanguage, Inquiry, PageText, Service


@admin.register(Service)
class ServiceAdmin(PublishCatalogOnAdminChange, TranslationAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ('title', 'audience', 'order', 'visible')
    list_editable = ('order', 'visible')
    filter_horizontal = ('examples',)


class InquiryAdminForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = '__all__'

    def clean(self):
        if transaction.get_connection().in_atomic_block:
            policy(lock=True)
        return super().clean()


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    form = InquiryAdminForm
    list_display = ('name', 'service', 'mode', 'created', 'status', 'slot')
    list_filter = ('status', 'mode', 'language')
    search_fields = ('name', 'email', 'phone', 'details')
    readonly_fields = ('ref','created','email_verified','client_identity','email','name','mode','language','city','details','preferred','service','phone','consultation_mode','province','street',
        'street_number','postal_code','address_kind','block','staircase','floor','door','address_extra')
    def get_readonly_fields(self, request, obj=None):
        if obj and obj.slot_id and obj.slot.auto_reserved:
            return self.readonly_fields + ('slot','calendar_link')
        if obj and obj.mode == 'callback':
            return tuple(field for field in self.readonly_fields if field != 'service')
        return self.readonly_fields

    @admin.display(description='Продолжительность встречи')
    def calendar_link(self, obj):
        if not obj.slot_id:
            return '—'
        return format_html('<a href="{}">Продлить интервал ({} мин)</a>',
                           reverse('admin:lessons_calendarslot_change',args=[obj.slot_id]), obj.slot.duration)

    def save_model(self, request, obj, form, change):
        from lessons.notifications import queue_event, snapshot, retire
        from lessons.models import Notification
        old = Inquiry.objects.select_related('slot').filter(pk=obj.pk).first()
        before = snapshot('it',old) if old else None
        super().save_model(request, obj, form, change)
        after = snapshot('it',obj)
        if old:
            reply = bool(obj.reply and old.reply != obj.reply)
            if before[0] != after[0]:
                event = {'new':'received','contacted':'contacted','confirmed':'confirmed','done':'done','cancelled':'cancelled'}.get(after[0])
                if event:
                    queue_event('it',obj,event,reply=reply)
            elif after[0]=='confirmed' and before[1:] != after[1:]:
                queue_event('it',obj,'rescheduled',previous=before[1:],reply=reply)
            elif reply:
                queue_event('it',obj,'reply')
            if old.reply and not obj.reply:
                from lessons.client_updates import record_update
                record_update('it',obj,'replyRemoved')
                retire(Notification.objects.filter(scope='it',reference=str(obj.pk),event='reply'),'reply_removed')
        if {'status','slot'}.intersection(form.changed_data) and ClientReview.objects.filter(inquiry=obj, published=True).exists():
            schedule_review_snapshot(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False if obj and obj.slot_id and obj.slot.auto_reserved else super().has_delete_permission(request,obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected',None)
        return actions


@admin.register(ClientReview)
class ReviewAdmin(ReviewModerationAdmin):
    pass

@admin.register(PageText)
class PageTextAdmin(PublishCatalogOnAdminChange, admin.ModelAdmin):
    actions = ["publish_public_catalogues"]

admin.site.register(ContactLanguage)
