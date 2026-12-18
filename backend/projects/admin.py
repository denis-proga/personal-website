import logging

from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.utils.html import format_html
from modeltranslation.admin import TranslationAdmin
from .models import Project, ProjectImage, TechStack
from .portfolio_snapshot import publish_portfolio_snapshot
from .catalog_admin import PublishCatalogOnAdminChange

logger = logging.getLogger(__name__)


class PublishSnapshotOnAdminChange:
    def schedule_snapshot(self, request):
        if not settings.PORTFOLIO_SNAPSHOT_ENABLED:
            return

        def publish():
            try:
                publish_portfolio_snapshot()
            except Exception:
                logger.exception("Could not publish the portfolio snapshot")
                self.message_user(
                    request, "Saved in Django, but the public snapshot could not be updated. "
                    "Retry with manage.py publish_portfolio_snapshot.", level=messages.WARNING,
                )

        transaction.on_commit(publish)

    def response_add(self, request, obj, post_url_continue=None):
        self.schedule_snapshot(request)
        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request, obj):
        self.schedule_snapshot(request)
        return super().response_change(request, obj)

    def response_delete(self, request, obj_display, obj_id):
        self.schedule_snapshot(request)
        return super().response_delete(request, obj_display, obj_id)

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        self.schedule_snapshot(request)



@admin.register(TechStack)
class TechStackAdmin(PublishSnapshotOnAdminChange, admin.ModelAdmin):
    list_display = ['name', 'order']
    ordering = ['order']


class ProjectImageInline(admin.TabularInline):
    """Галерея проекта: до шести скриншотов, это грани 3D-куба."""
    model = ProjectImage
    extra = 0
    max_num = ProjectImage.MAX_PER_PROJECT
    fields = ['image', 'preview', 'caption', 'order']
    readonly_fields = ['preview']
    ordering = ['order', 'id']

    def preview(self, obj):
        if obj and obj.image:
            return format_html('<img src="{}" style="height:60px;border-radius:4px">', obj.image.url)
        return '-'

    preview.short_description = 'Превью'


@admin.register(Project)
class ProjectAdmin(PublishCatalogOnAdminChange, PublishSnapshotOnAdminChange, TranslationAdmin):
    actions = ["publish_public_catalogues"]
    list_display = ['title', 'slug', 'client_name', 'ai_type', 'hours_spent', 'start_date', 'order']
    list_filter = ['ai_type']
    filter_horizontal = ['stacks']
    ordering = ['order']
    inlines = [ProjectImageInline]

    class Media:
        # Счётчик знаков под полем «короткое описание»
        js = ('projects/admin_counter.js',)
