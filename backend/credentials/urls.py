from django.urls import path

from . import views

urlpatterns = [
    path("", views.documents, name="portfolio-documents"),
    path("<int:pk>/file/", views.document_file, name="portfolio-document-file"),
]
