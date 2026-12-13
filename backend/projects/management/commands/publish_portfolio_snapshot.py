from django.core.management.base import BaseCommand, CommandError

from ...portfolio_snapshot import publish_portfolio_snapshot


class Command(BaseCommand):
    help = "Export the public projects and stack to Cloudinary."

    def handle(self, *args, **options):
        try:
            published = publish_portfolio_snapshot()
        except Exception as exc:
            raise CommandError("Could not publish the portfolio snapshot to Cloudinary.") from exc
        self.stdout.write(self.style.SUCCESS(published["secure_url"]))
