from zoneinfo import ZoneInfo
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from lessons.models import MailNotice, Newsletter, NewsletterReceipt, Subscription


class Command(BaseCommand):
    help = 'Send due lesson notifications and opted-in newsletters.'

    def handle(self, *args, **options):
        for pk in MailNotice.objects.filter(sent=None, scheduled__lte=timezone.now()).values_list('pk', flat=True):
            with transaction.atomic():
                notice = MailNotice.objects.select_for_update().filter(pk=pk, sent=None).first()
                if not notice:
                    continue
                b = notice.booking
                date = b.appointment_start.astimezone(ZoneInfo('Europe/Madrid')).strftime('%d.%m.%Y %H:%M')
                send_mail(f'DenisCodes · {notice.kind}', f'{b.learner}\n{b.direction}\n{date} (Madrid)\nhttps://deniscodes.com/lessons', None, [b.owner.email])
                notice.sent = timezone.now()
                notice.save(update_fields=['sent'])
        for campaign in Newsletter.objects.filter(ready=True):
            for pk in Subscription.objects.filter(subscribed=True).values_list('pk', flat=True):
                with transaction.atomic():
                    sub = Subscription.objects.select_for_update().filter(pk=pk, subscribed=True).first()
                    if not sub:
                        continue
                    _, created = NewsletterReceipt.objects.get_or_create(newsletter=campaign, subscription=sub)
                    if created:
                        token = signing.dumps(sub.pk, salt='lesson-news')
                        link = f'{settings.LESSON_API_ORIGIN}/api/lessons/unsubscribe/{token}/'
                        send_mail(campaign.subject, f'{campaign.body}\n\nUnsubscribe: {link}', None, [sub.owner.email])
            campaign.ready = False
            campaign.save(update_fields=['ready'])
