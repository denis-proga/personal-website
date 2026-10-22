from rest_framework import serializers
from .models import Project, ProjectImage, TechStack


class TechStackSerializer(serializers.ModelSerializer):
    class Meta:
        model = TechStack
        fields = ['id', 'name', 'icon', 'pdf_file', 'order']


class ProjectImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectImage
        fields = ['id', 'image', 'caption', 'order']


class ProjectSerializer(serializers.ModelSerializer):
    stacks = TechStackSerializer(many=True, read_only=True)
    # Не больше шести граней куба; порядок задаёт поле order
    gallery = serializers.SerializerMethodField()

    def get_gallery(self, obj):
        # prefetch_related в views уже загрузил галерею, поэтому срез делаем в Python
        items = list(obj.gallery.all())[:ProjectImage.MAX_PER_PROJECT]
        return ProjectImageSerializer(items, many=True, context=self.context).data

    class Meta:
        model = Project
        fields = [
            'id', 'slug',
            # По языковой версии на каждое переводимое поле — теневые
            # колонки от django-modeltranslation. Фронт сам выбирает нужную
            # при рендере, без повторного запроса при смене языка сайта.
            'title_ru', 'title_uk', 'title_en', 'title_es', 'title_de',
            'description_ru', 'description_uk', 'description_en',
            'description_es', 'description_de',
            'short_description_ru', 'short_description_uk', 'short_description_en',
            'short_description_es', 'short_description_de',
            'image', 'gallery',
            'git_url', 'live_url', 'hours_spent',
            'start_date', 'end_date', 'ai_type',
            'client_name', 'stacks', 'order',
            'created_at',
        ]
