from django.db import models


class ResumeProfile(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    published = models.BooleanField(default=False, help_text="Controls the public résumé, PDF and photo.")
    name = models.CharField(max_length=180, blank=True)
    role = models.CharField(max_length=240, blank=True)
    location = models.CharField(max_length=240, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    photo = models.BinaryField(blank=True, null=True, editable=False)
    photo_type = models.CharField(max_length=24, blank=True, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="one_resume_profile"),
        ]

    def __str__(self):
        return "Public résumé"


class ResumeSection(models.Model):
    class Column(models.TextChoices):
        LEFT = "left", "Left"
        RIGHT = "right", "Right"

    class Layout(models.TextChoices):
        TEXT = "text", "Paragraphs"
        NOTE = "note", "Highlighted note"
        LIST = "list", "Bullet list"
        TAGS = "tags", "Skill tags"
        LEVELS = "levels", "Name and level"
        ENTRIES = "entries", "Detailed entries"

    label = models.CharField(max_length=120, help_text="Internal name, visible only in admin.")
    heading = models.CharField(max_length=160, blank=True)
    column = models.CharField(max_length=5, choices=Column.choices, default=Column.LEFT)
    layout = models.CharField(max_length=8, choices=Layout.choices, default=Layout.ENTRIES)
    order = models.PositiveIntegerField(default=0)
    visible = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.label


class ResumeEntry(models.Model):
    section = models.ForeignKey(ResumeSection, on_delete=models.CASCADE, related_name="entries")
    order = models.PositiveIntegerField(default=0)
    visible = models.BooleanField(default=True)
    title = models.CharField(max_length=300, blank=True)
    subtitle = models.CharField(max_length=300, blank=True, help_text="Level, organization or technology stack.")
    period = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    bullets = models.TextField(blank=True, help_text="Write each bullet on its own line.")

    class Meta:
        ordering = ["order", "pk"]
