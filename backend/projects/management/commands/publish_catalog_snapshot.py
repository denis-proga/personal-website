from django.core.management.base import BaseCommand, CommandError

from ...catalog_snapshot import publish_catalog_snapshot


class Command(BaseCommand):
    help = "Export public IT and language catalogue descriptions to Cloudinary."

    def handle(self, *args, **options):
        try:
            published = publish_catalog_snapshot()
        except Exception as exc:
            raise CommandError("Could not publish the public catalogue snapshot.") from exc
        self.stdout.write(self.style.SUCCESS(published["secure_url"]))
