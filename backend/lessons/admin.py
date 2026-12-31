from datetime import timedelta

from django.contrib import admin
from django import forms
from django.db import transaction
from django.urls import path
from .schedule import MADRID, policy, end_of
from .admin_reviews import ReviewModerationAdmin
from .admin_deletion import OwnerDeletionAdmin, register_user_admin
from django.utils import timezone
from .weekly import stop_untrusted
from projects.catalog_admin import PublishCatalogOnAdminChange
from projects.review_admin import schedule_review_snapshot
from .models import (Booking, CalendarSlot, Direction, Exercise, Feedback, Review, Subscription, SchedulePolicy, TravelPolicy,
                     RouteQuota, WeeklySeries)


class ExerciseInline(admin.StackedInline):
    model = Exercise
    extra = 0


@admin.register(Direction)
class DirectionAdmin(PublishCatalogOnAdminChange, admin.ModelAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ('source', 'target', 'visible')
    list_filter = ('source', 'target', 'visible')
    inlines = [ExerciseInline]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and 'target' in form.changed_data and Review.objects.filter(booking__direction=obj, published=True).exists():
            schedule_review_snapshot(request)


class SlotForm(forms.ModelForm):
    class Meta:
        model = CalendarSlot
        fields = '__all__'

    def clean(self):
        # Django admin wraps the whole POST in an atomic transaction.
        if transaction.get_connection().in_atomic_block:
            policy(lock=True)
        return super().clean()


@admin.register(SchedulePolicy)
class SchedulePolicyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TravelPolicy)
class TravelPolicyAdmin(admin.ModelAdmin):
    readonly_fields = ('provider_status','usage',)
    list_display = ('__str__','enabled')

    def has_module_permission(self, request):
        return request.user.is_superuser
    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser
    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Поставщик маршрутов')
    def provider_status(self, obj):
        from django.conf import settings
        from itdesk.routing import provider
        if provider() == 'tmb':
            configured = bool(settings.TMB_APP_ID and settings.TMB_APP_KEY and settings.GEOAPIFY_API_KEY)
            return 'TMB + Geoapify: настроены (соединение не проверялось)' if configured else 'TMB + Geoapify: не настроены; используется резерв'
        if provider() == 'google':
            return 'Google: настроен (соединение не проверялось)' if settings.GOOGLE_ROUTES_API_KEY else 'Google: не настроен; используется резерв'
        return 'Неизвестный поставщик; используется резерв'

    @admin.display(description='Расход запросов (UTC, текущий период)')
    def usage(self, obj):
        from itdesk.routing import limits
        row = RouteQuota.objects.get(pk=1)
        today = timezone.now().date()
        day = row.day_used if row.day == today else 0
        month = row.month_used if row.month == today.strftime('%Y-%m') else 0
        day_limit, month_limit = limits()
        return f'{day}/{day_limit} сегодня; {month}/{month_limit} в месяц'


@admin.register(CalendarSlot)
class SlotAdmin(OwnerDeletionAdmin):
    form = SlotForm
    change_list_template = 'admin/lessons/calendarslot/change_list.html'

    def get_urls(self):
        from . import admin_calendar
        return [
            path('calendar/', self.admin_site.admin_view(
                lambda request: admin_calendar.calendar_page(request, self)),
                name='lessons_calendarslot_calendar'),
            path('calendar/data/', self.admin_site.admin_view(admin_calendar.calendar_data),
                name='lessons_calendarslot_calendar_data'),
            path('calendar/mutate/', self.admin_site.admin_view(
                lambda request: admin_calendar.calendar_mutate(request, self)),
                name='lessons_calendarslot_calendar_mutate'),
        ] + super().get_urls()


    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        with timezone.override(MADRID):
            response = super().changeform_view(request,object_id,form_url,extra_context)
            if hasattr(response,'render'):
                response.render()
            return response

    def changelist_view(self, request, extra_context=None):
        with timezone.override(MADRID):
            response = super().changelist_view(request,extra_context)
            if hasattr(response,'render'):
                response.render()
            return response

    @admin.display(description='Начало (Барселона)', ordering='start')
    def local_start(self, obj):
        return timezone.localtime(obj.start,MADRID).strftime('%Y-%m-%d %H:%M')

    @admin.display(description='Дорога туда / обратно (мин)')
    def travel_display(self, obj):
        return ' / '.join(str(value) for value in obj.travel_pair)

    list_display = ('local_start', 'duration', 'service', 'category', 'travel_display', 'routing_state', 'open')
    def get_exclude(self, request, obj=None):
        excluded = tuple(super().get_exclude(request, obj) or ())
        return excluded if request.user.is_superuser else excluded + ('route_address',)

    def lookup_allowed(self, lookup, value, request):
        if lookup.split('__')[0] == 'route_address' and not request.user.is_superuser:
            return False
        return super().lookup_allowed(lookup, value, request)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.auto_reserved:
            base = ('start','service','open','travel_minutes','category','routing_state')
            if request.user.is_superuser and obj.routing_state and obj.start > timezone.now():
                return base
            return base + ('travel_before_minutes','travel_after_minutes')
        return ('routing_state',)

    def save_model(self, request, obj, form, change):
        if change and obj.routing_state and {'travel_before_minutes','travel_after_minutes'}.intersection(form.changed_data):
            obj.routing_state = 'manual'
        super().save_model(request,obj,form,change)
    list_filter = ('service', 'open', 'routing_state')
    date_hierarchy = 'start'


class BookingCompletionForm(forms.ModelForm):
    def clean(self):
        cleaned = super().clean()
        if cleaned.get('cancelled') and cleaned.get('completed'):
            raise forms.ValidationError('Нельзя одновременно отменить и подтвердить проведение урока.')
        return cleaned

    def clean_completed(self):
        completed = self.cleaned_data['completed']
        obj = self.instance
        if completed and (obj.cancelled or end_of(obj.appointment_start, obj.appointment_duration) > timezone.now()):
            raise forms.ValidationError('Можно подтвердить только фактически проведённый урок после окончания.')
        return completed


@admin.register(Booking)
class BookingAdmin(OwnerDeletionAdmin):
    list_display = ('learner', 'direction', 'appointment', 'consultation_mode', 'cancelled', 'completed')
    list_filter = ('completed','cancelled','consultation_mode','who','weekly')
    list_select_related = ('direction', 'slot')
    fieldsets = (
        (None, {'fields': ('appointment','direction','learner','people','wishes','notes','completed','cancelled')}),
        ('Кто записал', {'fields': ('who','contact_name','contact_relation','guardian_confirmed','phone','owner','language')}),
        ('Где', {'fields': ('consultation_mode','province','city','street','street_number','postal_code','address_kind',
                             'block','staircase','floor','door','address_extra')}),
        ('Служебное', {'classes': ('collapse',), 'fields': ('slot','series','child','created','client_identity')}),
    )

    @admin.display(description='Время (Барселона)', ordering='slot__start')
    def appointment(self, obj):
        start = timezone.localtime(obj.appointment_start, MADRID)
        return f'{start:%d.%m.%Y %H:%M}, {obj.appointment_duration} мин'

    @admin.display(description='Ученики')
    def people(self, obj):
        from .my_day import people
        return '\n'.join(people(obj)) or '—'
    form = BookingCompletionForm

    def save_model(self, request, obj, form, change):
        policy(lock=True)
        previous_row = Booking.objects.filter(pk=obj.pk).values('completed','notes','cancelled').first()
        previous = previous_row['completed'] if previous_row else False
        fields = [field for field in form.changed_data if field in ('notes','completed','cancelled')]
        # A stale edit must not reopen an already cancelled appointment.
        if previous_row and previous_row['cancelled']:
            obj.cancelled = True
            fields = [field for field in fields if field != 'cancelled']
        obj.save(update_fields=fields)
        if previous_row and not previous_row['cancelled'] and obj.cancelled:
            from .notifications import queue_event
            queue_event('lessons',obj,'cancelled')
        elif obj.completed and not previous:
            from .notifications import queue_event
            queue_event('lessons',obj,'done')
        elif previous and not obj.completed:
            from .notifications import retire
            from .models import Notification
            retire(Notification.objects.filter(scope='lessons',reference=str(obj.pk),event='done'),'completion_reverted')
            from .client_updates import record_update
            record_update('lessons',obj,'confirmed')
        if previous_row and previous_row['notes'] != obj.notes:
            from .client_updates import record_update
            record_update('lessons',obj,'details')
        if {'completed','cancelled'}.intersection(form.changed_data) and Review.objects.filter(booking=obj, published=True).exists():
            schedule_review_snapshot(request)

    readonly_fields = ('owner', 'learner', 'child', 'direction', 'slot', 'series', 'created', 'client_identity', 'language',
        'appointment', 'people', 'who', 'contact_name', 'contact_relation', 'guardian_confirmed', 'phone', 'wishes',
        'consultation_mode', 'province', 'city', 'street', 'street_number', 'postal_code', 'address_kind',
        'block', 'staircase', 'floor', 'door', 'address_extra')

    def get_readonly_fields(self, request, obj=None):
        # Only the owner may cancel an already booked lesson from Django,
        # without the public 24-hour restriction. Never reopen cancelled rows.
        if not request.user.is_superuser or (obj and (obj.cancelled or obj.completed)):
            return self.readonly_fields + ('cancelled',)
        return self.readonly_fields

    def has_add_permission(self, request):
        return False


@admin.register(WeeklySeries)
class WeeklySeriesAdmin(admin.ModelAdmin):
    """The owner may stop a series or free its time, never edit its dates."""
    list_display = ('__str__', 'direction', 'owner', 'active', 'next_day', 'stop_reason')
    list_filter = ('active',)
    list_select_related = ('direction', 'owner')
    actions = ['stop_series', 'cancel_series']
    fields = readonly_fields = ('owner', 'direction', 'active', 'weekday', 'clock', 'duration', 'first_day', 'next_day',
                                'future', 'skipped', 'created', 'stopped', 'stop_reason')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Будущие уроки')
    def future(self, obj):
        rows = obj.lessons.filter(cancelled=False, slot__start__gt=timezone.now()).select_related('slot').order_by('slot__start')
        return ', '.join(f'{timezone.localtime(b.slot.start, MADRID):%d.%m %H:%M}' for b in rows) or '—'

    @admin.action(description='Остановить повтор, забронированные уроки оставить')
    @transaction.atomic
    def stop_series(self, request, queryset):
        from .weekly import stop
        policy(lock=True)
        self.message_user(request, f'Остановлено: {stop(queryset, "owner")}')

    @admin.action(description='Остановить повтор и отменить все будущие уроки')
    @transaction.atomic
    def cancel_series(self, request, queryset):
        from .weekly import cancel_future
        policy(lock=True)
        self.message_user(request, f'Отменено уроков: {cancel_future(queryset)}')


@admin.register(Review)
class ReviewAdmin(ReviewModerationAdmin):
    pass


admin.site.register(Feedback)
admin.site.register(Subscription)

from .models import Newsletter
@admin.register(Newsletter)
class NewsletterAdmin(admin.ModelAdmin):
    list_display = ('subject','ready')

    def get_readonly_fields(self, request, obj=None):
        from .models import Notification
        if obj and Notification.objects.filter(event='newsletter',reference=str(obj.pk)).exists():
            return ('subject','body','ready')
        return ()

    def save_model(self, request, obj, form, change):
        policy(lock=True)
        super().save_model(request,obj,form,change)
        if obj.ready:
            from .notifications import queue_newsletter
            queue_newsletter(obj)
            obj.ready = False



from .models import BookingRules, ClientIdentity, ClientProfile, LessonClientProfile, TransferEvent


@admin.register(BookingRules)
class BookingRulesAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ClientIdentity)
class ClientIdentityAdmin(OwnerDeletionAdmin):
    delete_confirmation_template = 'admin/lessons/clientidentity/delete_confirmation.html'
    delete_selected_confirmation_template = 'admin/lessons/clientidentity/delete_selected_confirmation.html'
    list_display = ('email','status','review_required','review_reason','review_seen','daily_override','active_override','move_override')
    list_filter = ('status','review_required')
    search_fields = ('email',)
    readonly_fields = ('email','review_required','review_reason','review_seen','review_approved_until','reviews_blocked','reviews_block_reason','reviews_blocked_at')
    actions = ['approve_review','make_trusted','block_clients','make_new']

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        # Only write the fields the administrator actually changed. A note
        # edit must not erase a review flagged while this page was open.
        fields = set(form.changed_data)
        if 'status' in fields and obj.status == 'trusted':
            obj.review_required = False
            obj.review_approved_until = None
            fields.update(('review_required','review_approved_until'))
        if fields:
            obj.save(update_fields=fields)
        if 'status' in fields:
            stop_untrusted()

    @admin.action(description='Разрешить повторную попытку (24 часа), сохранив лимиты')
    def approve_review(self, request, queryset):
        queryset.exclude(status='blocked').update(review_required=False,
            review_approved_until=timezone.now()+timedelta(days=1))

    @admin.action(description='Проверенный клиент: снять проверку')
    def make_trusted(self, request, queryset):
        queryset.update(status='trusted',review_required=False,review_approved_until=None)

    @admin.action(description='Заблокировать новые записи')
    def block_clients(self, request, queryset):
        queryset.update(status='blocked',review_approved_until=None)
        stop_untrusted()

    @admin.action(description='Вернуть статус нового клиента')
    def make_new(self, request, queryset):
        queryset.update(status='new',review_required=False,review_approved_until=None)
        stop_untrusted()

@admin.register(ClientProfile)
class ClientProfileAdmin(admin.ModelAdmin):
    list_display = ('owner','name','language')
    search_fields = ('owner__email','name')
    readonly_fields = ('owner','name','phone','language','address')
    def has_add_permission(self, request):
        return False


    @transaction.atomic
    def delete_model(self, request, obj):
        from .client_updates import record_section
        record_section('lessons' if isinstance(obj,LessonClientProfile) else 'it',obj.owner,'profile','profileReset')
        super().delete_model(request,obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        from .client_updates import record_section
        for obj in queryset.select_related('owner').iterator(chunk_size=200):
            record_section('lessons' if isinstance(obj,LessonClientProfile) else 'it',obj.owner,'profile','profileReset')
        super().delete_queryset(request,queryset)


@admin.register(LessonClientProfile)
class LessonClientProfileAdmin(ClientProfileAdmin):
    readonly_fields = ('owner','name','phone','language')




@admin.register(TransferEvent)
class TransferEventAdmin(OwnerDeletionAdmin):
    list_display = ('identity','kind','previous_start','new_start','created')
    list_filter = ('kind',)
    readonly_fields = ('identity','kind','reference','previous_start','new_start','created')
    def has_add_permission(self, request):
        return False


register_user_admin()

from . import admin_notifications  # registers the private mail policy and read-only journal
