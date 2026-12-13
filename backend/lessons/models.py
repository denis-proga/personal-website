from datetime import timedelta


from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

LANGUAGES = [('ru', 'Русский'), ('uk', 'Українська'), ('en', 'English'), ('es', 'Español'), ('de', 'Deutsch')]


class Direction(models.Model):
    source = models.CharField('Объясняю на', max_length=2, choices=LANGUAGES)
    target = models.CharField('Преподаю', max_length=2, choices=LANGUAGES)
    introduction = models.TextField('Описание на языке объяснений', blank=True)
    visible = models.BooleanField('Открыто для записи', default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('source', 'target'), name='unique_teaching_direction'),
            models.CheckConstraint(condition=~models.Q(source=models.F('target')), name='different_teaching_languages'),
        ]

    def __str__(self):
        return f'{self.get_source_display()} → {self.get_target_display()}'


class Exercise(models.Model):
    direction = models.ForeignKey(Direction, on_delete=models.CASCADE, related_name='exercises')
    prompt = models.CharField(max_length=350)
    image_url = models.URLField(blank=True)
    kind = models.CharField(max_length=8, choices=[('choice', 'Выбор ответа'), ('dialog', 'Реплика в диалоге'), ('phrase', 'Собрать фразу')], default='choice')
    audience = models.CharField(max_length=8, choices=[('all','Все'), ('child','Дети'), ('adult','Взрослые')], default='all')
    choices = models.TextField('Варианты ответа, по одному на строку')
    answer = models.CharField('Правильный вариант', max_length=250)
    explanation = models.TextField('Объяснение ответа')
    order = models.PositiveIntegerField(default=0)
    visible = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'pk']

    def clean(self):
        options = self.options()
        if self.kind == 'phrase':
            from collections import Counter
            if not self.answer.strip() or Counter(self.answer.split()) != Counter(options):
                raise ValidationError('Для сборки фразы укажите каждое слово ответа отдельной строкой.')
        elif len(set(options)) < 2 or self.answer not in options:
            raise ValidationError('Нужны два разных варианта и точное совпадение правильного ответа.')

    def options(self):
        return [s.strip() for s in self.choices.splitlines() if s.strip()]

    def __str__(self):
        return self.prompt


class CalendarSlot(models.Model):
    # A single shared half-hour grid prevents overlap, including concurrent edits.
    start = models.DateTimeField('Начало (получасовой интервал)', unique=True)
    service = models.CharField(max_length=8, choices=[('lesson', 'Урок'), ('it', 'IT'), ('blocked', 'Занято')])
    duration = models.PositiveSmallIntegerField('Длительность в минутах', default=30, choices=[(n, str(n)) for n in (15, 30, 45, 60, 90, 120, 180)])
    open = models.BooleanField(default=True)

    def ticks(self):
        return [self.start + timedelta(minutes=m) for m in range(0, self.duration, 15)]

    @transaction.atomic
    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)
        self.units.all().delete()
        CalendarUnit.objects.bulk_create([CalendarUnit(slot=self, instant=t) for t in self.ticks()])


    def clean(self):
        if self.start and (self.start.minute % 15 or self.start.second or self.start.microsecond):
            raise ValidationError('Начало должно совпадать с четвертью часа.')
        if self.start and self.duration and CalendarUnit.objects.filter(instant__in=self.ticks()).exclude(slot_id=self.pk).exists():
            raise ValidationError('Этот интервал пересекается с другим занятием или блокировкой.')
        if self.pk and (Booking.objects.filter(slot_id=self.pk, cancelled=False).exists() or hasattr(self, "inquiry")):
            old = CalendarSlot.objects.get(pk=self.pk)
            if (self.start, self.service, self.open, self.duration) != (old.start, old.service, old.open, old.duration):
                raise ValidationError('Сначала отмените существующую запись.')

    def __str__(self):
        return f'{timezone.localtime(self.start):%Y-%m-%d %H:%M} · {self.get_service_display()}'


class CalendarUnit(models.Model):
    slot = models.ForeignKey(CalendarSlot, on_delete=models.CASCADE, related_name='units')
    instant = models.DateTimeField(unique=True)


class Booking(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    direction = models.ForeignKey(Direction, on_delete=models.PROTECT)
    slot = models.ForeignKey(CalendarSlot, on_delete=models.PROTECT, related_name='bookings')
    learner = models.CharField('Имя ученика', max_length=80)
    child = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)
    notes = models.TextField('Итог и задание для ученика', blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['slot'], condition=models.Q(cancelled=False), name='one_active_booking_per_slot')]


class Review(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE)
    text = models.TextField(max_length=1500)
    published = models.BooleanField(default=False)


class Feedback(models.Model):
    email = models.EmailField()
    text = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)


class Subscription(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subscribed = models.BooleanField(default=False)


class LoginCode(models.Model):
    email = models.EmailField(primary_key=True)
    digest = models.CharField(max_length=128)
    issued = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class MailNotice(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE)
    kind = models.CharField(max_length=20)
    scheduled = models.DateTimeField()
    sent = models.DateTimeField(null=True, blank=True)


class Newsletter(models.Model):
    subject = models.CharField(max_length=180)
    body = models.TextField()
    ready = models.BooleanField('Отправить подписчикам', default=False)


class NewsletterReceipt(models.Model):
    newsletter = models.ForeignKey(Newsletter, on_delete=models.CASCADE)
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('newsletter', 'subscription'), name='unique_newsletter_recipient')]
