from django.core.validators import FileExtensionValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify
from cloudinary_storage.storage import RawMediaCloudinaryStorage

class TechStack(models.Model):
    name = models.CharField(max_length=100)
    icon = models.FileField(
        upload_to='stacks/',
        blank=True,
        null=True,
        storage=RawMediaCloudinaryStorage(),
        validators=[FileExtensionValidator(allowed_extensions=['svg', 'png', 'jpg', 'jpeg', 'webp'])],
    )
    pdf_file = models.FileField(
        upload_to='pdfs/',
        blank=True,
        null=True,
        storage=RawMediaCloudinaryStorage(),
    )
    order = models.IntegerField(default=0)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['order']


class Project(models.Model):
    AI_CHOICES = [
        ('full_ai', 'Full AI with understanding'),
        ('half_ai', 'Half AI / Half self'),
        ('no_ai', 'Fully self-made'),
    ]

    title = models.CharField(max_length=200)
    # Адрес страницы проекта: /projects/<slug>. Заполняется сам при сохранении
    # (из английского названия), поле можно поправить вручную.
    slug = models.SlugField(max_length=120, unique=True, null=True, blank=True)
    # Короткое описание для карточки: 1-2 предложения, показывается целиком,
    # без обрезки. Лимит 200 знаков задаёт и форма в админке.
    short_description = models.TextField(
        max_length=200,
        blank=True,
        help_text='1-2 предложения для карточки проекта, до 200 знаков. Показывается целиком.',
    )
    # Полное описание проекта: оно появляется на странице проекта (блок about)
    description = models.TextField()
    image = models.ImageField(upload_to='projects/')
    git_url = models.URLField(blank=True)
    live_url = models.URLField(blank=True)
    hours_spent = models.FloatField(default=0)
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    ai_type = models.CharField(max_length=20, choices=AI_CHOICES)
    client_name = models.CharField(max_length=200, blank=True)
    stacks = models.ManyToManyField(TechStack, blank=True)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # Адрес страницы делаем автоматически, чтобы его не придумывать руками
        if not self.slug:
            base = slugify(self.title_en or '') or 'project'
            slug, n = base, 2
            while Project.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f'{base}-{n}', n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['order']


class ProjectImage(models.Model):
    """Картинка галереи проекта: грань 3D-куба на странице проекта."""
    MAX_PER_PROJECT = 6

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='gallery')
    image = models.ImageField(upload_to='projects/gallery/')
    caption = models.CharField(max_length=200, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f'{self.project_id}: {self.image.name}'

    def clean(self):
        # Куб шестигранный: больше шести картинок на проект не нужно и не
        # поместится. Админка ограничивает это и в форме (max_num), здесь
        # защита на случай добавления через API или shell.
        if self.project_id:
            others = ProjectImage.objects.filter(project_id=self.project_id).exclude(pk=self.pk)
            if others.count() >= self.MAX_PER_PROJECT:
                raise ValidationError(f'У проекта уже {self.MAX_PER_PROJECT} картинок: больше нельзя.')