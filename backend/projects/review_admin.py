"""Publish after a committed supported admin edit, with explicit recovery."""
import logging

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from .review_snapshot import publish_review_snapshot

logger = logging.getLogger(__name__)


def schedule_review_snapshot(request, *, manual=False):
    if not settings.PORTFOLIO_SNAPSHOT_ENABLED:
        if manual:
            messages.warning(request, 'Публикация JSON отключена в настройках.')
        return
    if getattr(request, '_public_reviews_scheduled', False):
        return
    request._public_reviews_scheduled = True

    def publish():
        try:
            publish_review_snapshot()
        except Exception:
            logger.exception('Could not publish public reviews')
            messages.warning(request, 'Изменения в Django сохранены, но JSON отзывов не обновлён. '
                             'Попытка убрать старую копию выполнена; CDN может ещё показывать её. '
                             'Нажмите «Обновить публичный JSON» в модерации.')
        else:
            messages.success(request, 'Публичный JSON отзывов обновлён.')

    transaction.on_commit(publish)
