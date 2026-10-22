from django.db import migrations
from django.utils.text import slugify


def fill_slugs(apps, schema_editor):
    """Адреса страниц для проектов, которые уже есть в базе (у новых slug
    ставится сам при сохранении)."""
    Project = apps.get_model('projects', 'Project')
    used = set(Project.objects.exclude(slug__isnull=True).values_list('slug', flat=True))
    for project in Project.objects.filter(slug__isnull=True).order_by('id'):
        base = slugify(project.title_en or '') or f'project-{project.pk}'
        slug, n = base, 2
        while slug in used:
            slug, n = f'{base}-{n}', n + 1
        used.add(slug)
        project.slug = slug
        project.save(update_fields=['slug'])


class Migration(migrations.Migration):

    dependencies = [
        ('projects', '0005_gallery_slug_short_description'),
    ]

    operations = [
        # Обратного хода нет: пустые slug после отката ничему не мешают
        migrations.RunPython(fill_slugs, migrations.RunPython.noop),
    ]
