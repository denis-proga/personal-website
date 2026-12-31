from django.core.management.base import BaseCommand
from lessons.notifications import run_queue


class Command(BaseCommand):
    help = 'Process a bounded batch of due notifications, in both services.'

    def handle(self,*args,**options):
        from lessons.weekly import extend_due
        extend_due()
        self.stdout.write(f'Attempted: {run_queue()}')
