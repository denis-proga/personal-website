from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from itdesk.models import InquiryNotice

SUBJECTS = {
    'ru':'Обновление IT-заявки', 'uk':'Оновлення IT-заявки',
    'en':'IT request update', 'es':'Actualización de tu solicitud', 'de':'Aktualisierung deiner IT-Anfrage',
}


class Command(BaseCommand):
    help = 'Send pending IT desk notifications using the configured SMTP service.'

    def handle(self, *args, **options):
        pending = InquiryNotice.objects.all() if settings.IT_CONTACT_EMAIL else InquiryNotice.objects.filter(staff=False)
        for pk in pending.order_by('pk').values_list('pk',flat=True)[:100]:
            try:
                with transaction.atomic():
                    notice = InquiryNotice.objects.select_for_update().filter(pk=pk).first()
                    if not notice:
                        continue
                    inquiry = notice.inquiry
                    if notice.staff:
                        recipient = settings.IT_CONTACT_EMAIL
                        if not recipient:
                            continue
                        subject = 'IT desk'
                        link = f'{settings.LESSON_API_ORIGIN}/admin/itdesk/inquiry/{inquiry.pk}/change/'
                    else:
                        recipient = inquiry.email
                        subject = SUBJECTS.get(inquiry.language, SUBJECTS['en'])
                        link = 'https://deniscodes.com/it'
                    ref = str(inquiry.ref)[:8]
                    send_mail(f'DenisCodes · {subject} #{ref}', f'{subject} #{ref}\n\n{link}', None, [recipient])
                    notice.delete()
            except (OSError, SMTPException):
                self.stderr.write(f'SMTP unavailable for notice {pk}; retained for retry.')
                break
