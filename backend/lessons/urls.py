from itdesk.location_search import location_search
from django.urls import path
from . import lesson_booking, views, weekly
from .cabinet import cabinet
from .profile import update_profile
from .reviews import public_reviews, submit_lesson

from lessons.notification_views import update_preferences
from lessons.client_updates import read_updates

urlpatterns = [
    path('location-search/', location_search),
    path('notifications/', update_preferences),
    path('updates/read/', read_updates),
    path('', views.catalog),
    path('session/', views.session_info),
    path('cabinet/', cabinet),
    path('reviews/', public_reviews, {'kind': 'lesson'}),
    path('reviews/submit/<int:pk>/', submit_lesson),
    path('profile/', update_profile),
    path('login/', views.request_code),
    path('verify/', views.verify),
    path('logout/', views.sign_out),
    path('bookings/', views.book),
    path('availability/', lesson_booking.availability),
    path('reserve/', lesson_booking.reserve),
    path('move/<int:pk>/availability/', lesson_booking.move_availability),
    path('move/<int:pk>/', lesson_booking.move),
    path('bookings/<int:pk>/', views.manage_booking),
    path('weekly/start/<int:pk>/', weekly.start),
    path('weekly/stop/<int:pk>/', weekly.finish),
    path('feedback/', views.feedback),
    path('subscription/', views.subscribe),
    path('unsubscribe/<str:token>/', views.unsubscribe),
]
