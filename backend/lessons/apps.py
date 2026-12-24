from django.apps import AppConfig


class LessonsConfig(AppConfig):
    name = 'lessons'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from . import deletion  # noqa: F401
