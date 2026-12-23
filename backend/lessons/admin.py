from django.contrib import admin
from django import forms
from django.db import transaction
from django.urls import path
from .schedule import MADRID, policy
from django.utils import timezone
from projects.catalog_admin import PublishCatalogOnAdminChange
from .models import Booking, CalendarSlot, Direction, Exercise, Feedback, Review, Subscription, SchedulePolicy


class ExerciseInline(admin.StackedInline):
    model = Exercise
    extra = 0


@admin.register(Direction)
class DirectionAdmin(PublishCatalogOnAdminChange, admin.ModelAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ('source', 'target', 'visible')
    list_filter = ('source', 'target', 'visible')
    inlines = [ExerciseInline]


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


@admin.register(CalendarSlot)
class SlotAdmin(admin.ModelAdmin):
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

    list_display = ('local_start', 'duration', 'service', 'category', 'travel_display', 'open')
    def get_readonly_fields(self, request, obj=None):
        return ('start','service','open','travel_minutes','travel_before_minutes','travel_after_minutes','category') if obj and obj.auto_reserved else ()
    list_filter = ('service', 'open')
    date_hierarchy = 'start'


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('learner', 'direction', 'slot', 'cancelled')
    readonly_fields = ('owner', 'learner', 'child', 'direction', 'slot', 'cancelled')

    def has_add_permission(self, request):
        return False


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('booking', 'published')
    readonly_fields = ('booking', 'text')


admin.site.register(Feedback)
admin.site.register(Subscription)

from .models import Newsletter
admin.site.register(Newsletter)
