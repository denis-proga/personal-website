from django.core.management.base import BaseCommand, CommandError
from projects.review_snapshot import publish_review_snapshot


class Command(BaseCommand):
    help = 'Publish the independent public IT and language review JSON to Cloudinary.'

    def handle(self, *args, **options):
        try:
            publish_review_snapshot()
        except Exception as exc:
            raise CommandError('Public review snapshot publication failed.') from exc
        self.stdout.write(self.style.SUCCESS('Public reviews published.'))
