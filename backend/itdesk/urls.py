from django.urls import path
from . import views

urlpatterns = [
    path('', views.catalog),
    path('request/', views.submit),
    path('request-v2/', views.submit_v2),
    path('request-v3/', views.submit_v3),
    path('request-v4/', views.submit_v4),
    path('availability/', views.availability),
    path('mine/', views.requests),
    path('cancel/<uuid:ref>/', views.cancel),
    path('review/<uuid:ref>/', views.review),
]
