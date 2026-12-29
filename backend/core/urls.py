from django.contrib import admin
from support.views import author_support
from lessons.my_day import my_day
from lessons.notification_views import dispatch_mail
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    # Before the admin catch-all; the same private login protects it.
    path('admin/my-day/', admin.site.admin_view(my_day), name='my_day'),
    path('admin/', admin.site.urls),
    path('api/internal/mail-dispatch/', dispatch_mail),
    path('api/', include([
        path('', include('projects.urls')),
        path('documents/', include('credentials.urls')),
        path('support/', author_support),
        path('lessons/', include('lessons.urls')),
        path('it/', include('itdesk.urls')),
        path('resume/', include('resumes.urls')),
    ])),
    path('api/auth/', include('rest_framework.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)