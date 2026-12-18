from django.contrib import admin
from projects.catalog_admin import PublishCatalogOnAdminChange
from .models import Booking, CalendarSlot, Direction, Exercise, Feedback, Review, Subscription


class ExerciseInline(admin.StackedInline):
    model = Exercise
    extra = 0


@admin.register(Direction)
class DirectionAdmin(PublishCatalogOnAdminChange, admin.ModelAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ('source', 'target', 'visible')
    list_filter = ('source', 'target', 'visible')
    inlines = [ExerciseInline]


@admin.register(CalendarSlot)
class SlotAdmin(admin.ModelAdmin):
    list_display = ('start', 'duration', 'service', 'open')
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
