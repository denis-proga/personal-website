from django.contrib import admin
from django.utils.html import format_html
from modeltranslation.admin import TranslationAdmin
from .models import Project, ProjectImage, TechStack


@admin.register(TechStack)
class TechStackAdmin(admin.ModelAdmin):
    list_display = ['name', 'order']
    ordering = ['order']


class ProjectImageInline(admin.TabularInline):
    """Галерея проекта: до шести скриншотов, это грани 3D-куба."""
    model = ProjectImage
    extra = 0
    max_num = ProjectImage.MAX_PER_PROJECT
    fields = ['image', 'preview', 'caption', 'order']
    readonly_fields = ['preview']
    ordering = ['order', 'id']

    def preview(self, obj):
        if obj and obj.image:
            return format_html('<img src="{}" style="height:60px;border-radius:4px">', obj.image.url)
        return '-'

    preview.short_description = 'Превью'


@admin.register(Project)
class ProjectAdmin(TranslationAdmin):
    list_display = ['title', 'slug', 'client_name', 'ai_type', 'hours_spent', 'start_date', 'order']
    list_filter = ['ai_type']
    filter_horizontal = ['stacks']
    ordering = ['order']
    inlines = [ProjectImageInline]

    class Media:
        # Счётчик знаков под полем «короткое описание»
        js = ('projects/admin_counter.js',)
