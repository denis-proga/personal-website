import uuid

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from lessons.models import CalendarSlot, LANGUAGES, ReviewFields
from projects.models import Project


class Service(models.Model):
    title = models.CharField(max_length=140)
    skills = models.TextField('Услуги, по одной на строку')
    audience = models.CharField(max_length=12, choices=[('home', 'Дом'), ('business', 'Бизнес'), ('both', 'Для всех')])
    order = models.PositiveIntegerField(default=0)
    visible = models.BooleanField(default=True)
    examples = models.ManyToManyField(Project, blank=True, verbose_name='Примеры работ')

    class Meta:
        ordering = ['order', 'pk']

    def __str__(self):
        return self.title


class Inquiry(models.Model):
    client_identity = models.ForeignKey('lessons.ClientIdentity', null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    email_verified = models.BooleanField(default=False, editable=False)
    ref = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    service = models.ForeignKey(Service, on_delete=models.PROTECT, null=True, blank=True)
    mode = models.CharField(max_length=10, choices=[('visit','Выезд'), ('remote','Удалённо'), ('project','Проект'), ('advice','Консультация'), ('callback','Помощь с заявкой')])
    name = models.CharField(max_length=100)
    email = models.EmailField()
    language = models.CharField(max_length=2, choices=LANGUAGES)
    city = models.CharField(max_length=120, blank=True)
    phone = models.CharField('Телефон', max_length=40, blank=True)
    consultation_mode = models.CharField('Способ встречи', max_length=10,
        choices=[('online','Онлайн'), ('home','На дому')], blank=True)
    province = models.CharField('Провинция', max_length=120, blank=True)
    street = models.CharField('Улица', max_length=160, blank=True)
    street_number = models.CharField('Номер дома', max_length=20, blank=True)
    postal_code = models.CharField('Почтовый индекс', max_length=16, blank=True)
    address_kind = models.CharField('Тип здания', max_length=10,
        choices=[('house','Частный дом'), ('apartment','Квартира'), ('other','Другое')], blank=True)
    block = models.CharField('Корпус / блок', max_length=30, blank=True)
    staircase = models.CharField('Подъезд / лестница', max_length=30, blank=True)
    floor = models.CharField('Этаж', max_length=20, blank=True)
    door = models.CharField('Дверь / квартира', max_length=20, blank=True)
    address_extra = models.CharField('Дополнение к адресу', max_length=250, blank=True)
    details = models.TextField(max_length=3000)
    preferred = models.CharField('Когда удобно (время Мадрида)', max_length=160, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12, choices=[('new','Получена'), ('contacted','Обсуждение'),
        ('confirmed','Подтверждена'), ('done','Выполнена'), ('cancelled','Отменена')], default='new')
    slot = models.OneToOneField(CalendarSlot, on_delete=models.CASCADE, null=True, blank=True,
        limit_choices_to={'service':'it'}, help_text='Интервал IT в общем календаре. Время встречи — по Барселоне.')
    # Retain appointment history when cancellation releases/deletes the slot.
    cancelled_start = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_duration = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    request_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    reply = models.TextField('Ответ клиенту в кабинете', blank=True)

    @transaction.atomic
    def save(self, *args, **kwargs):
        from lessons.schedule import policy
        policy(lock=True)
        old = Inquiry.objects.filter(pk=self.pk).select_related('slot').first() if self.pk else None
        release = old.slot if old and old.slot_id and old.slot.auto_reserved else None
        if old and old.status == 'cancelled' and self.status != 'cancelled':
            self.cancelled_start = None
            self.cancelled_duration = None
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {
                    'cancelled_start', 'cancelled_duration'}
        if old and old.slot_id and self.status == 'cancelled':
            self.cancelled_start = old.slot.start
            self.cancelled_duration = old.slot.duration
            self.slot = None
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {
                    'cancelled_start','cancelled_duration','slot','status'}
        if release:
            if self.status == 'cancelled':
                self.slot = None
                if kwargs.get('update_fields') is not None:
                    kwargs['update_fields'] = set(kwargs['update_fields']) | {'slot','status'}
            elif self.slot_id != release.pk or self.status not in ('confirmed','done'):
                raise ValidationError('Автоматическую запись можно отменить или завершить.')
        super().save(*args, **kwargs)
        if release and self.status == 'cancelled':
            release.delete()
        if (old and old.status != 'done' and self.status == 'done' and self.email_verified
                and self.client_identity_id and self.mode != 'callback'):
            from lessons.models import ClientIdentity
            ClientIdentity.objects.filter(pk=self.client_identity_id, status='new', review_required=False).update(status='trusted')

    def clean(self):
        old = Inquiry.objects.filter(pk=self.pk).select_related('slot').first() if self.pk else None
        if old and old.slot_id and old.slot.auto_reserved and self.status != 'cancelled':
            if self.slot_id != old.slot_id or self.status not in ('confirmed','done'):
                raise ValidationError('Автоматическую запись можно отменить или завершить.')
        if self.status == 'cancelled':
            self.slot = None
        if self.status == 'confirmed' and not self.slot_id:
            raise ValidationError({'slot':'Для подтверждения выберите интервал IT.'})
        if self.slot_id and (self.slot.service != 'it' or self.status not in ('confirmed','done')):
            raise ValidationError({'slot':'Интервал назначается подтверждённой или выполненной заявке.'})
        if self.slot_id and (self.mode == 'visit' or self.mode in ('advice','project') and self.consultation_mode == 'home') and self.slot.travel_minutes != 60:
            raise ValidationError({'slot':'Для выезда выберите интервал с 60 минутами на дорогу.'})
        if self.slot_id and self.status == 'confirmed' and self.slot.start <= timezone.now():
            if not Inquiry.objects.filter(pk=self.pk, status='confirmed',slot=self.slot).exists():
                raise ValidationError({'slot':'Выберите будущий интервал.'})

    def __str__(self):
        return f'{self.name} · {self.service or self.get_mode_display()}'


class ClientReview(ReviewFields):
    inquiry = models.OneToOneField(Inquiry, on_delete=models.CASCADE)

    def __str__(self):
        return f'IT · отзыв #{self.pk}'


class PageText(models.Model):
    language = models.CharField(max_length=2, choices=LANGUAGES, unique=True)
    heading = models.CharField(max_length=100)
    introduction = models.TextField()
    area = models.CharField(max_length=140)

    def __str__(self):
        return self.get_language_display()


class ContactLanguage(models.Model):
    code = models.CharField(max_length=2, choices=LANGUAGES, unique=True)
    visible = models.BooleanField(default=True)
    def __str__(self):
        return self.get_code_display()


class InquiryNotice(models.Model):
    inquiry = models.ForeignKey(Inquiry, on_delete=models.CASCADE)
    staff = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class LocationBudget(models.Model):
    """Single durable quota row, isolated from bookings and login counters."""
    day = models.DateField(null=True, blank=True)
    daily_used = models.PositiveIntegerField(default=0)
    burst_started = models.DateTimeField(null=True, blank=True)
    burst_used = models.PositiveSmallIntegerField(default=0)
