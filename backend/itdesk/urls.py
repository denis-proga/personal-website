from django.urls import path
from . import views

urlpatterns = [
    path('', views.catalog),
    path('request/', views.submit),
    path('mine/', views.requests),
    path('cancel/<uuid:ref>/', views.cancel),
    path('review/<uuid:ref>/', views.review),
]
