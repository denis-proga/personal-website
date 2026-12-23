"""Compatibility entry point; no legacy notice replay."""
from django.core.management.base import BaseCommand
from django.db import transaction
from lessons.models import Newsletter
from lessons.notifications import queue_newsletter, run_queue
from lessons.schedule import policy


class Command(BaseCommand):
    help = 'Send the new lesson outbox; explicitly activated old newsletters are enqueued once.'

    def handle(self, *args, **options):
        with transaction.atomic():
            policy(lock=True)
            for campaign in Newsletter.objects.filter(ready=True).iterator():
                queue_newsletter(campaign)
        self.stdout.write(f'Attempted: {run_queue(scope="lessons")}')
