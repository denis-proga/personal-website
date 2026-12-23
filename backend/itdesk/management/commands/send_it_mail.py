"""Compatibility entry point; legacy untyped notices must never be replayed."""
from django.core.management.base import BaseCommand
from lessons.notifications import run_queue


class Command(BaseCommand):
    help = 'Process due IT messages in the new durable outbox.'

    def handle(self,*args,**options):
        self.stdout.write(f'Attempted: {run_queue(scope="it")}')
