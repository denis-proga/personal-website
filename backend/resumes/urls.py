from django.urls import path

from . import views

urlpatterns = [
    path("", views.resume, name="resume-api"),
    path("photo/", views.resume_photo, name="resume-photo"),
    path("pdf/", views.resume_pdf, name="resume-pdf"),
]
