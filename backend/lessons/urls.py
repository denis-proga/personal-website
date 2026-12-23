from django.urls import path
from . import views
from .cabinet import cabinet
from .profile import update_profile

urlpatterns = [
    path('', views.catalog),
    path('session/', views.session_info),
    path('cabinet/', cabinet),
    path('profile/', update_profile),
    path('login/', views.request_code),
    path('verify/', views.verify),
    path('logout/', views.sign_out),
    path('bookings/', views.book),
    path('bookings/<int:pk>/', views.manage_booking),
    path('feedback/', views.feedback),
    path('subscription/', views.subscribe),
    path('unsubscribe/<str:token>/', views.unsubscribe),
]
