from django.urls import path
from . import views
from . import reschedule

urlpatterns = [
    path('', views.catalog),
    path('request/', views.submit),
    path('request-v2/', views.submit_v2),
    path('request-v3/', views.submit_v3),
    path('request-v4/', views.submit_v4),
    path('availability/', views.availability),
    path('schedule/', views.weekly_schedule),
    path('mine/', views.requests),
    path('cancel/<uuid:ref>/', views.cancel),
    path('review/<uuid:ref>/', views.review),
    path('move/<uuid:ref>/availability/', reschedule.availability),
    path('move/<uuid:ref>/', reschedule.move),
]
