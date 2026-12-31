from datetime import timedelta
import uuid


from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models, transaction
from django.utils import timezone

from .schedule import MAX_TRAVEL

TRAVEL_CHOICES = [(0, 'Без дороги')] + [(n, f'{n} мин') for n in range(15, MAX_TRAVEL + 1, 15)]
ROUTE_STATES = [('computed','Маршрут рассчитан'), ('fallback','Маршрут не проверен полностью'),
                ('manual','Резерв скорректирован владельцем')]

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


def all_weekdays():
    return list(range(7))


class SchedulePolicy(models.Model):
    opens = models.PositiveSmallIntegerField('Начало дня (минуты от полуночи)', default=360)
    closes = models.PositiveSmallIntegerField('Конец дня (минуты от полуночи)', default=1440)
    working_days = models.JSONField('Рабочие дни (0 = понедельник, 6 = воскресенье)', default=all_weekdays)
    serial = models.PositiveSmallIntegerField(default=1, editable=False)

    def clean(self):
        if not 0 <= self.opens < self.closes <= 1440 or self.opens % 15 or self.closes % 15:
            raise ValidationError('Рабочие часы: интервалы по 15 минут от 0 до 1440.')
        if not isinstance(self.working_days, list) or not all(type(d) is int and 0 <= d <= 6 for d in self.working_days):
            raise ValidationError('Укажите список рабочих дней от 0 до 6.')

    def save(self, *args, **kwargs):
        self.pk = 1
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return 'Общий график (Барселона)'


class TravelPolicy(models.Model):
    """Owner-only routing settings. Never include these addresses in a public API."""
    enabled = models.BooleanField('Включить расчёт общественным транспортом', default=False)
    home_address = models.CharField('Дом: полный адрес', max_length=300, blank=True)
    home_city = models.CharField('Дом: город', max_length=120, blank=True,
        help_text='Нужен, если адрес дома задан координатами. По нему запасная дорога: 45 минут в том же городе, 90 в другой.')
    work_address = models.CharField('Работа: полный адрес', max_length=300, blank=True)
    college_address = models.CharField('Колледж: полный адрес', max_length=300, blank=True)

    def clean(self):
        if self.enabled and not self.home_address.strip():
            raise ValidationError({'home_address':'Укажите полный адрес для расчёта.'})

    @transaction.atomic
    def save(self, *args, **kwargs):
        from .schedule import policy
        policy(lock=True)
        self.pk = 1
        self.clean()
        fields = ('enabled','home_address','work_address','college_address')
        old = TravelPolicy.objects.filter(pk=1).values(*fields).first()
        super().save(*args, **kwargs)
        current = TravelPolicy.objects.filter(pk=1).values(*fields).get()
        if old is not None and current != old:
            from itdesk.rerouting import addresses_changed
            addresses_changed(old, current)

    def __str__(self):
        return 'Маршрутизация (Barcelona)'

    class Meta:
        verbose_name = 'Маршрутизация'
        verbose_name_plural = 'Маршрутизация'


class RouteQuota(models.Model):
    """Bounded durable counters; no provider responses or plaintext identities."""
    month = models.CharField(max_length=7, blank=True)
    month_used = models.PositiveIntegerField(default=0)
    day = models.DateField(null=True, blank=True)
    day_used = models.PositiveIntegerField(default=0)
    clients = models.JSONField(default=dict, blank=True)


class CalendarSlot(models.Model):
    # Shared quarter-hour grid plus travel-aware validation.
    start = models.DateTimeField('Начало (15-минутный интервал)', unique=True)
    service = models.CharField(max_length=8, choices=[('lesson', 'Урок'), ('it', 'IT'), ('blocked', 'Занято')])
    duration = models.PositiveSmallIntegerField('Длительность в минутах', default=30)
    open = models.BooleanField(default=True)

    # Existing rows keep their symmetric buffer. A null override inherits
    # the common value; an explicit zero is a valid independent override.
    travel_minutes = models.PositiveSmallIntegerField('Дорога в одну сторону (общее время)',
        default=None, blank=True, choices=TRAVEL_CHOICES)
    travel_before_minutes = models.PositiveSmallIntegerField('Дорога туда (если отличается)',
        null=True, blank=True, choices=TRAVEL_CHOICES)
    travel_after_minutes = models.PositiveSmallIntegerField('Дорога обратно (если отличается)',
        null=True, blank=True, choices=TRAVEL_CHOICES)
    # Known trips from and to home, kept while another place is a neighbor.
    # They let the calendar close a gap at once if that neighbor disappears.
    home_before_minutes = models.PositiveSmallIntegerField('Дорога из дома', null=True, blank=True, editable=False)
    home_after_minutes = models.PositiveSmallIntegerField('Дорога домой', null=True, blank=True, editable=False)
    routing_state = models.CharField('Проверка маршрута', max_length=10, choices=ROUTE_STATES, blank=True, editable=False)
    category = models.CharField('Тип личной блокировки', max_length=12, blank=True,
        choices=[('work','Работа'), ('college','Колледж'), ('private','Личное')])
    auto_reserved = models.BooleanField(default=False, editable=False)
    admin_label = models.CharField('Личное название события', max_length=120, blank=True)
    route_address = models.CharField('Адрес личного события для маршрута', max_length=300, blank=True,
        help_text='Только для владельца. Пустое поле: стандартное место работы/колледжа или неизвестное место.')
    series = models.UUIDField(null=True, blank=True, editable=False, db_index=True)

    @property
    def travel_pair(self):
        default = self.travel_minutes
        if default is None:
            default = {'work': 30, 'college': 60}.get(self.category, 0)
        return (default if self.travel_before_minutes is None else self.travel_before_minutes,
                default if self.travel_after_minutes is None else self.travel_after_minutes)

    def ticks(self):
        return [self.start + timedelta(minutes=m) for m in range(0, self.duration, 15)]

    @transaction.atomic
    def save(self, *args, **kwargs):
        from .schedule import policy
        from itdesk import rerouting
        policy(lock=True)
        self.clean()
        previous = CalendarSlot.objects.filter(pk=self.pk).first() if self.pk else None
        # A changed time is handled by slot_changed() below, which calculates it.
        if previous and self.routing_state == 'computed' and previous.travel_pair != self.travel_pair:
            self.routing_state = 'fallback'
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'routing_state'}
        super().save(*args, **kwargs)
        self.units.all().delete()
        CalendarUnit.objects.bulk_create([CalendarUnit(slot=self, instant=t) for t in self.ticks()])
        # A new or edited event can change neighboring trips. The booking views
        # have already calculated them and set this flag before saving.
        if not getattr(self, 'trips_planned', False) and (not previous or (previous.start, previous.duration, previous.service, previous.category, previous.travel_pair, previous.route_address) != (
                self.start, self.duration, self.service, self.category, self.travel_pair, self.route_address)):
            rerouting.slot_changed(previous, self)
        if previous and (previous.start,previous.duration) != (self.start,self.duration) and self.service=='it':
            from itdesk.models import Inquiry
            inquiry = Inquiry.objects.filter(slot=self,status='confirmed').first()
            if inquiry:
                from .notifications import queue_event
                inquiry.slot = self
                queue_event('it',inquiry,'rescheduled',previous=(previous.start,previous.duration))
        if previous and (previous.start,previous.duration) != (self.start,self.duration) and self.service=='lesson' and self.auto_reserved:
            booking = Booking.objects.select_related('direction').filter(slot=self,cancelled=False,completed=False).first()
            if booking:
                from .notifications import queue_event
                booking.slot = self
                queue_event('lessons',booking,'rescheduled',previous=(previous.start,previous.duration))


    def clean(self):
        from .schedule import policy, validate_slot
        if not self.start or not self.duration or self.duration % 15 or self.duration > 1440:
            raise ValidationError('Длительность: от 15 до 1440 минут, с шагом 15 минут.')
        if self.start.minute % 15 or self.start.second or self.start.microsecond:
            raise ValidationError('Начало должно совпадать с четвертью часа.')
        if self.category and self.service != 'blocked':
            raise ValidationError('Категории доступны только для личных блокировок.')
        if self.route_address and (self.service != 'blocked' or len(self.route_address) > 300):
            raise ValidationError({'route_address':'Укажите адрес до 300 символов только для личного события.'})
        if self.travel_minutes is None:
            self.travel_minutes = {'work': 30, 'college': 60}.get(self.category, 0)
        allowed = {value for value, _ in TRAVEL_CHOICES}
        if (self.travel_minutes not in allowed
                or any(value is not None and value not in allowed
                       for value in (self.travel_before_minutes, self.travel_after_minutes))):
            raise ValidationError('Выберите допустимое время дороги.')
        from itdesk.models import Inquiry
        if self.pk and (Booking.objects.filter(slot_id=self.pk, cancelled=False).exists() or Inquiry.objects.filter(slot_id=self.pk).exists()):
            old = CalendarSlot.objects.get(pk=self.pk)
            fixed = (self.start, self.service, self.open, self.travel_minutes, self.category, self.auto_reserved)
            previous = (old.start, old.service, old.open, old.travel_minutes, old.category, old.auto_reserved)
            if not (old.routing_state and old.auto_reserved and old.start > timezone.now()):
                fixed += (self.travel_before_minutes, self.travel_after_minutes)
                previous += (old.travel_before_minutes, old.travel_after_minutes)
            if fixed != previous or (self.duration != old.duration and not (old.auto_reserved and self.duration >= old.duration)):
                raise ValidationError('Нельзя перенести или сократить занятую встречу. Автоматическую запись можно только продлить.')
        validate_slot(self, policy())

    def __str__(self):
        from .schedule import MADRID
        return f'{timezone.localtime(self.start,MADRID):%Y-%m-%d %H:%M} · {self.get_service_display()}'


class CalendarUnit(models.Model):
    slot = models.ForeignKey(CalendarSlot, on_delete=models.CASCADE, related_name='units')
    instant = models.DateTimeField(unique=True)


class WeeklySeries(models.Model):
    """A lesson repeated every week. Booked lessons live on without it."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name='Клиент')
    client_identity = models.ForeignKey('ClientIdentity', null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    direction = models.ForeignKey(Direction, on_delete=models.PROTECT, verbose_name='Языки')
    active = models.BooleanField('Повторяется', default=True)
    weekday = models.PositiveSmallIntegerField('День недели', choices=[(0,'Понедельник'), (1,'Вторник'), (2,'Среда'),
        (3,'Четверг'), (4,'Пятница'), (5,'Суббота'), (6,'Воскресенье')])
    clock = models.TimeField('Время (Барселона)')
    duration = models.PositiveSmallIntegerField('Длительность в минутах')
    first_day = models.DateField('Первый урок')
    # The first date that has not been tried yet.
    next_day = models.DateField('Следующая дата для записи')
    skipped = models.JSONField('Пропущенные занятые даты', default=list, blank=True)
    details = models.JSONField('Данные урока', default=dict, editable=False)
    created = models.DateTimeField('Создано', default=timezone.now, editable=False)
    stopped = models.DateTimeField('Остановлено', null=True, blank=True)
    stop_reason = models.CharField('Кто остановил', max_length=8, blank=True, choices=[('client','Клиент'), ('owner','Денис')])

    class Meta:
        verbose_name = 'Еженедельный урок'
        verbose_name_plural = 'Еженедельные уроки'

    def __str__(self):
        return f"{self.details.get('learner', '')} · {self.get_weekday_display()} {self.clock:%H:%M}"


class Booking(models.Model):
    client_identity = models.ForeignKey('ClientIdentity', null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    created = models.DateTimeField(default=timezone.now, null=True, blank=True, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    direction = models.ForeignKey(Direction, on_delete=models.PROTECT)
    # Empty only after cancelling an automatic reservation: its time is free again.
    slot = models.ForeignKey(CalendarSlot, null=True, blank=True, on_delete=models.CASCADE, related_name='bookings')
    language = models.CharField(max_length=2, choices=LANGUAGES, blank=True, default='')
    learner = models.CharField('Имя ученика', max_length=80)
    child = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)
    completed = models.BooleanField('Урок проведён', default=False, db_default=False, help_text='Подтвердите только фактически проведённый урок после его окончания.')
    cancelled_start = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_duration = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    notes = models.TextField('Итог и задание для ученика', blank=True)

    # Lessons booked in the public form. Older rows keep these fields empty.
    # The address has the same field names as an IT request, so that trips are
    # planned by the same code.
    who = models.CharField('Кто учится', max_length=6, choices=[('me','Сам клиент'), ('child','Ребёнок'), ('family','Группа')], blank=True)
    participants = models.JSONField('Ученики', default=list, blank=True)
    contact_name = models.CharField('Кто записал', max_length=80, blank=True)
    contact_relation = models.CharField('Кем приходится ребёнку', max_length=8,
        choices=[('mother','Мама'), ('father','Папа'), ('guardian','Опекун')], blank=True)
    guardian_confirmed = models.BooleanField('Родитель, опекун или есть согласие родителей', default=False, db_default=False)
    phone = models.CharField('Телефон', max_length=40, blank=True)
    wishes = models.TextField('Пожелания', max_length=1000, blank=True)
    consultation_mode = models.CharField('Где', max_length=10, choices=[('online','Онлайн'), ('home','На дому')], blank=True)
    province = models.CharField('Провинция', max_length=120, blank=True)
    city = models.CharField('Город', max_length=120, blank=True)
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
    request_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    series = models.ForeignKey(WeeklySeries, null=True, blank=True, on_delete=models.SET_NULL, related_name='lessons', verbose_name='Еженедельный урок')
    weekly = models.BooleanField('Добавлен автоматически', default=False, db_default=False, editable=False)

    # Read by the shared trip planner next to IT requests.
    mode = 'lesson'

    @property
    def appointment_start(self):
        return self.cancelled_start if self.cancelled and self.cancelled_start is not None else self.slot.start

    @property
    def appointment_duration(self):
        return self.cancelled_duration if self.cancelled and self.cancelled_duration is not None else self.slot.duration

    @transaction.atomic
    def save(self, *args, **kwargs):
        # A cancelled booking may share its former slot with a later booking.
        # Keep the original appointment coordinates independent of slot edits.
        if self.cancelled and self.cancelled_start is None:
            self.cancelled_start = self.slot.start
            self.cancelled_duration = self.slot.duration
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {
                    'cancelled_start', 'cancelled_duration'}
        release = self.slot if self.cancelled and self.slot_id and self.slot.auto_reserved else None
        if release:
            # An automatic reservation belongs to this lesson only.
            self.slot = None
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'slot'}
        super().save(*args, **kwargs)
        if release:
            release.delete()

    def __str__(self):
        from .schedule import MADRID
        return f'{self.learner} · {timezone.localtime(self.appointment_start, MADRID):%Y-%m-%d %H:%M}'

    class Meta:
        constraints = [models.UniqueConstraint(fields=['slot'], condition=models.Q(cancelled=False), name='one_active_booking_per_slot')]


REVIEW_REASONS = [
    ('spam', 'Спам или реклама'), ('abuse', 'Оскорбления или угрозы'),
    ('privacy', 'Раскрытие личных данных'), ('unrelated', 'Отзыв не относится к услуге'),
    ('other', 'Другое'),
]


def validate_half_star(value):
    """Ratings are 1, 1.5, 2 ... 5; the database CHECK only guards the range."""
    if value is not None and (value * 2) % 1:
        raise ValidationError('Оценка выставляется с шагом в ползвезды.')


class ReviewFields(models.Model):
    text = models.TextField(max_length=1500)
    published = models.BooleanField(default=False)
    # Float is exact for halves (x.0 / x.5) and serializes as a plain JSON number.
    rating = models.FloatField('Оценка', null=True, blank=True,
                               validators=[MinValueValidator(1), MaxValueValidator(5), validate_half_star])
    display_name = models.CharField('Публичное имя (пусто — анонимно)', max_length=80, blank=True, db_default='')
    created = models.DateTimeField(default=timezone.now, null=True, editable=False)
    fingerprint = models.CharField(max_length=64, blank=True, db_default='', db_index=True, editable=False)
    moderation_reason = models.CharField(max_length=12, blank=True, db_default='', choices=REVIEW_REASONS + [('legacy', 'Старый отзыв без оценки')])
    moderated_at = models.DateTimeField(null=True, blank=True, editable=False)

    @property
    def state(self):
        return 'published' if self.published else 'hidden' if self.moderation_reason else 'pending'

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(condition=models.Q(rating__isnull=True) | models.Q(rating__gte=1, rating__lte=5),
                                   name='%(app_label)s_%(class)s_rating_range'),
            models.CheckConstraint(condition=models.Q(published=False) | models.Q(rating__isnull=False, created__isnull=False, moderation_reason=''),
                                   name='%(app_label)s_%(class)s_public_valid'),
        ]


class Review(ReviewFields):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE)

    def __str__(self):
        return f'Урок · отзыв #{self.pk}'


class Feedback(models.Model):
    email = models.EmailField()
    text = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)


class Subscription(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subscribed = models.BooleanField(default=False)


class ClientProfile(models.Model):
    """Contact defaults belong to one verified account, never an alias group."""
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, blank=True)
    # Populated only by an explicit opt-in; the profile form allowlists keys.
    address = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = 'Профиль клиента IT'
        verbose_name_plural = 'Профили клиентов IT'

    def __str__(self):
        return self.owner.email


class LessonClientProfile(models.Model):
    """Reusable lesson contacts, independent of the IT visit profile."""
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, blank=True)

    class Meta:
        verbose_name = 'Профиль клиента уроков'
        verbose_name_plural = 'Профили клиентов уроков'

    def __str__(self):
        return self.owner.email


class LoginCode(models.Model):
    email = models.EmailField(primary_key=True)
    digest = models.CharField(max_length=128)
    issued = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    session_digest = models.CharField(max_length=64, blank=True)


class LoginThrottle(models.Model):
    key = models.CharField(primary_key=True, max_length=80)
    until = models.DateTimeField(db_index=True)
    count = models.PositiveIntegerField(default=0)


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


class BookingRules(models.Model):
    """One private policy for both service pages."""
    new_daily = models.PositiveSmallIntegerField('Новый клиент: заявок в день', default=1)
    new_active = models.PositiveSmallIntegerField('Новый клиент: активных заявок', default=1)
    trusted_daily = models.PositiveSmallIntegerField('Проверенный клиент: заявок в день', default=2)
    trusted_active = models.PositiveSmallIntegerField('Проверенный клиент: активных заявок', default=2)
    all_new_daily = models.PositiveSmallIntegerField('Все новые клиенты: заявок в день', default=10)
    all_new_active = models.PositiveSmallIntegerField('Все новые клиенты: активных заявок', default=10)
    browser_accounts = models.PositiveSmallIntegerField('Разных email в браузере за 24 часа до проверки', default=2)
    new_moves = models.PositiveSmallIntegerField('Новый клиент: переносов в день', default=3)
    trusted_moves = models.PositiveSmallIntegerField('Проверенный клиент: переносов в день', default=5)

    class Meta:
        verbose_name = 'Правила записи'
        verbose_name_plural = 'Правила записи'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return 'Общие лимиты IT и уроков'


class ClientIdentity(models.Model):
    email = models.EmailField('Email для лимитов', unique=True)
    status = models.CharField('Доступ', max_length=10, default='new',
        choices=[('new', 'Новый'), ('trusted', 'Проверенный'), ('blocked', 'Заблокирован')])
    daily_override = models.PositiveSmallIntegerField('Индивидуальный дневной лимит', null=True, blank=True)
    active_override = models.PositiveSmallIntegerField('Индивидуальный активный лимит', null=True, blank=True)
    move_override = models.PositiveSmallIntegerField('Индивидуальный лимит переносов в день', null=True, blank=True)
    reviews_blocked = models.BooleanField('Запрет оставлять отзывы', default=False, db_default=False)
    reviews_block_reason = models.CharField('Причина ограничения отзывов', max_length=12, blank=True, db_default='', choices=REVIEW_REASONS)
    reviews_blocked_at = models.DateTimeField(null=True, blank=True, editable=False)
    review_required = models.BooleanField('Требуется проверка', default=False)
    review_reason = models.CharField('Причина проверки', max_length=15, blank=True,
        choices=[('browser','Несколько аккаунтов в браузере'),('capacity','Общий лимит новых клиентов')])
    review_seen = models.DateTimeField('Последний сигнал', null=True, blank=True)
    review_approved_until = models.DateTimeField('Проверка разрешена до', null=True, blank=True)
    note = models.TextField('Заметка администратора', blank=True)

    class Meta:
        verbose_name = 'Клиент: доступ и лимиты'
        verbose_name_plural = 'Клиенты: доступ и лимиты'

    def __str__(self):
        return self.email


class BrowserActivity(models.Model):
    browser = models.CharField(max_length=64, db_index=True)
    identity = models.ForeignKey(ClientIdentity, on_delete=models.CASCADE)
    seen = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('browser', 'identity'), name='unique_browser_identity')]


class TransferEvent(models.Model):
    identity = models.ForeignKey(ClientIdentity, on_delete=models.CASCADE)
    created = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=6, choices=[('it','IT'), ('lesson','Урок')])
    reference = models.CharField(max_length=40)
    previous_start = models.DateTimeField()
    new_start = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=['identity','created'])]
        verbose_name = 'Перенос встречи'
        verbose_name_plural = 'Переносы встреч'


MAIL_SCOPES = [('it', 'IT'), ('lessons', 'Уроки')]
MAIL_EVENTS = [('received', 'Заявка получена'), ('contacted', 'На обсуждении'),
               ('confirmed', 'Подтверждена'), ('rescheduled', 'Время изменено'),
               ('cancelled', 'Отменена'), ('reply', 'Новый ответ'),
               ('reminder', 'Напоминание'), ('done', 'Выполнена'),
               ('review', 'Отзыв на модерацию'), ('route', 'Проверить дорогу'),
               ('weekly', 'Повтор каждую неделю включён'), ('weeklyEnd', 'Повтор остановлен'), ('newsletter', 'Новости уроков')]


class NotificationPreference(models.Model):
    """Exact verified email, independent for each service; never alias identity."""
    email = models.EmailField()
    scope = models.CharField(max_length=8, choices=MAIL_SCOPES)
    reminder = models.BooleanField(default=True)
    review = models.BooleanField(default=False)
    important = models.BooleanField(default=True, db_default=True)
    reply = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('email', 'scope'), name='unique_mail_preferences')]
        verbose_name = 'Настройки уведомлений клиента'
        verbose_name_plural = 'Настройки уведомлений клиентов'

    def __str__(self):
        return f'{self.get_scope_display()} · {self.email}'


UPDATE_EVENTS = ('received', 'contacted', 'confirmed', 'rescheduled', 'duration',
                 'cancelled', 'reply', 'replyRemoved', 'done', 'review', 'details', 'profileReset')


class ClientUpdate(models.Model):
    """Unread-only private updates, independent of email delivery and quotas.

    Appointment ownership is derived from the actual related record, not from
    a canonicalized anti-abuse email. Reading removes just the observed rows.
    """
    scope = models.CharField(max_length=8, choices=MAIL_SCOPES)
    section = models.CharField(max_length=16, default='appointment', choices=[
        ('appointment','Встреча'), ('profile','Личные данные'), ('notifications','Уведомления')])
    inquiry = models.ForeignKey('itdesk.Inquiry', null=True, blank=True, on_delete=models.CASCADE)
    booking = models.ForeignKey(Booking, null=True, blank=True, on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    event = models.CharField(max_length=16, choices=[(e,e) for e in UPDATE_EVENTS])
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=['scope','section','owner'])]
        constraints = [models.CheckConstraint(condition=(
            models.Q(scope='it',section='appointment',inquiry__isnull=False,booking__isnull=True,owner__isnull=True)
            | models.Q(scope='lessons',section='appointment',inquiry__isnull=True,booking__isnull=False,owner__isnull=True)
            | models.Q(section__in=['profile','notifications'],inquiry__isnull=True,booking__isnull=True,owner__isnull=False)
        ), name='client_update_one_private_target')]


class NotificationPolicy(models.Model):
    enabled = models.BooleanField('Отправлять уведомления о встречах', default=True,
        help_text='Коды входа не зависят от этой настройки. При выключении очередь приостанавливается.')
    staff_new = models.BooleanField('Новые заявки и записи', default=True)
    staff_changes = models.BooleanField('Переносы и отмены клиентом', default=True)
    staff_reviews = models.BooleanField('Новые отзывы на модерацию', default=True)
    reminders = models.BooleanField('Автоматические напоминания', default=True)
    reminder_hours = models.PositiveSmallIntegerField('Когда напоминать',
        choices=[(24, 'За 24 часа'), (12, 'За 12 часов'), (6, 'За 6 часов')], default=24)
    last_dispatch_at = models.DateTimeField(null=True, blank=True, editable=False)
    daily_limit = models.PositiveSmallIntegerField('Лимит дополнительных писем за 24 часа',
        default=40, validators=[MinValueValidator(1), MaxValueValidator(40)],
        help_text='Общий лимит IT и уроков. Коды входа имеют отдельный резерв; фактический лимит может быть ниже.')
    class Meta:
        verbose_name = 'Правила почтовых уведомлений'
        verbose_name_plural = 'Правила почтовых уведомлений'

    def save(self, *args, **kwargs):
        self.pk = 1
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return 'Resend · IT и уроки'


class Notification(models.Model):
    """Durable event journal and outbox; no booking text, addresses or OTPs."""
    key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    scope = models.CharField(max_length=8, choices=MAIL_SCOPES)
    reference = models.CharField(max_length=64, db_index=True)
    event = models.CharField(max_length=16, choices=MAIL_EVENTS)
    staff = models.BooleanField(default=False)
    # Snapshot of the actual appointment; null for an unassigned request.
    start = models.DateTimeField(null=True, blank=True)
    duration = models.PositiveSmallIntegerField(null=True, blank=True)
    previous_start = models.DateTimeField(null=True, blank=True)
    previous_duration = models.PositiveSmallIntegerField(null=True, blank=True)
    expected_status = models.CharField(max_length=12, blank=True)
    reply_changed = models.BooleanField(default=False)
    # Only for explicit opted-in newsletter campaigns.
    subscription_id = models.PositiveBigIntegerField(null=True, blank=True)
    created = models.DateTimeField(default=timezone.now)
    due = models.DateTimeField(db_index=True)
    expires = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=12, default='pending', choices=[
        ('pending','В очереди'), ('sending','Отправляется'), ('accepted','Принято Resend'),
        ('skipped','Не отправлено'), ('attention','Требует проверки')], db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    first_attempt = models.DateTimeField(null=True, blank=True, db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    provider_id = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=64, blank=True)
    # Freeze identical transport inputs before first send for safe retries.
    # Cleared on terminal outcomes. Never exposed to public clients or logs.
    payload = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        verbose_name = 'Письмо'
        verbose_name_plural = 'Журнал почтовых уведомлений'
        indexes = [models.Index(fields=('state','due')), models.Index(fields=('scope','reference','event','staff'))]
        constraints = [models.UniqueConstraint(fields=('reference','subscription_id'),
            condition=models.Q(event='newsletter'), name='one_mail_per_newsletter_subscription')]

    def __str__(self):
        return f'{self.get_scope_display()} · {self.get_event_display()} · {self.reference}'
