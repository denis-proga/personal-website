from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator

from .models import Notification, NotificationPolicy
from .notifications import admin_email, configured, scheduler_configured, mail_policy, refresh_reminder_times
from .schedule import MADRID, policy


class MailPolicyForm(forms.ModelForm):
    class Meta:
        model=NotificationPolicy
        fields=('enabled','staff_new','staff_changes','staff_reviews','reminders','reminder_hours','daily_limit')


@admin.register(NotificationPolicy)
class NotificationPolicyAdmin(admin.ModelAdmin):
    def has_add_permission(self,request):
        return False

    def has_delete_permission(self,request,obj=None):
        return False

    def change_view(self,request,object_id,form_url='',extra_context=None):
        if request.method!='GET' and request.method!='HEAD':
            raise PermissionDenied
        return HttpResponseRedirect(reverse('admin:lessons_notificationpolicy_changelist'))

    @method_decorator(never_cache)
    def changelist_view(self,request,extra_context=None):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        editable=self.has_change_permission(request)
        cfg=mail_policy()
        if request.method=='POST':
            if not editable:
                raise PermissionDenied
            with transaction.atomic():
                policy(lock=True)
                cfg=mail_policy(lock=True)
                form=MailPolicyForm(request.POST,instance=cfg)
                old_hours=cfg.reminder_hours
                if form.is_valid():
                    cfg=form.save()
                    if old_hours!=cfg.reminder_hours:
                        refresh_reminder_times(cfg)
                    messages.success(request,'Настройки уведомлений сохранены.')
                    return HttpResponseRedirect(reverse('admin:lessons_notificationpolicy_changelist'))
        else:
            form=MailPolicyForm(instance=cfg)
        if not editable:
            for field in form.fields.values():
                field.disabled=True
        now=timezone.now()
        journal=self.admin_site._registry[Notification]
        can_journal=journal.has_view_or_change_permission(request)
        ctx={**self.admin_site.each_context(request),'title':'Почтовые уведомления',
             'opts':self.model._meta,'form':form,'editable':editable,'configured':configured(),
             'recipient':admin_email(),'scheduler_configured':scheduler_configured(),'cfg':cfg,'can_journal':can_journal,
             'accepted':Notification.objects.filter(accepted_at__gte=now-timedelta(days=1)).count() if can_journal else None,
             'queued':Notification.objects.filter(state__in=('pending','sending')).count() if can_journal else None,
             'attention':Notification.objects.filter(state='attention').count() if can_journal else None,
             'recent':Notification.objects.order_by('-created','-pk')[:12] if can_journal else []}
        return TemplateResponse(request,'admin/lessons/notificationpolicy/dashboard.html',ctx)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display=('local_created','scope','event','recipient_type','state','attempts','reason')
    list_filter=('scope','event','staff','state')
    search_fields=('reference','key','provider_id')
    date_hierarchy='created'
    ordering=('-created','-pk')
    actions=None
    # No mutation or resend button: unknown outcomes require checking Resend
    # with the provider ID/key, never an unsafe replay.
    fields=('key','scope','reference','event','staff','created','due','expires','state',
            'attempts','first_attempt','accepted_at','provider_id','reason','start','duration',
            'previous_start','previous_duration')
    readonly_fields=fields
    def has_add_permission(self,request): return False
    def has_delete_permission(self,request,obj=None): return False
    def has_change_permission(self,request,obj=None): return False
    @admin.display(description='Создано (Барселона)',ordering='created')
    def local_created(self,obj):return timezone.localtime(obj.created,MADRID).strftime('%d.%m.%Y %H:%M')
    @admin.display(description='Получатель',ordering='staff')
    def recipient_type(self,obj):return 'Администратор' if obj.staff else 'Клиент'
