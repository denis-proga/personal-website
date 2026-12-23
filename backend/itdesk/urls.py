from django.urls import path
from . import views
from . import reschedule
from .location_search import location_search
from lessons.cabinet import cabinet
from lessons.profile import update_profile
from lessons.client_auth import request_code, verify, sign_out
from lessons.reviews import public_reviews, submit_it

from lessons.notification_views import update_preferences
from lessons.client_updates import read_updates

urlpatterns = [
    path('location-search/', location_search),
    path('notifications/', update_preferences),
    path('updates/read/', read_updates),
    path('', views.catalog),
    path('cabinet/', cabinet),
    path('profile/', update_profile),
    path('login/', request_code),
    path('verify/', verify),
    path('logout/', sign_out),
    path('request/', views.submit),
    path('request-v2/', views.submit_v2),
    path('request-v3/', views.submit_v3),
    path('request-v4/', views.submit_v4),
    path('availability/', views.availability),
    path('schedule/', views.weekly_schedule),
    path('mine/', views.requests),
    path('cancel/<uuid:ref>/', views.cancel),
    path('review/<uuid:ref>/', views.review),
    path('reviews/', public_reviews, {'kind': 'it'}),
    path('reviews/submit/<uuid:ref>/', submit_it),
    path('move/<uuid:ref>/availability/', reschedule.availability),
    path('move/<uuid:ref>/', reschedule.move),
]
