"""Admin hook for independent public catalogue publication."""
import logging

from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction

from .catalog_snapshot import publish_catalog_snapshot

logger = logging.getLogger(__name__)


class PublishCatalogOnAdminChange:
    def schedule_catalog(self, request, *, manual=False):
        if not settings.PORTFOLIO_SNAPSHOT_ENABLED:
            if manual:
                self.message_user(request, "Snapshot publication is disabled.", level=messages.WARNING)
            return
        # The list-editable workflow may save several records in one request.
        # Publish once, after its transaction and all inline/M2M saves commit.
        if getattr(request, "_public_catalog_scheduled", False):
            return
        request._public_catalog_scheduled = True

        def publish():
            try:
                publish_catalog_snapshot()
            except Exception:
                logger.exception("Could not publish public catalogues")
                self.message_user(
                    request, "Saved in Django, but the public catalogue copy could not be updated. "
                    "Retry using the Publish public catalogues action.",
                    level=messages.WARNING,
                )
            else:
                if manual:
                    self.message_user(request, "Public IT and language catalogues published.", level=messages.SUCCESS)

        transaction.on_commit(publish)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        self.schedule_catalog(request)

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        self.schedule_catalog(request)

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        self.schedule_catalog(request)

    @admin.action(permissions=["change"], description="Publish public catalogues (IT and languages)")
    def publish_public_catalogues(self, request, queryset):
        self.schedule_catalog(request, manual=True)
