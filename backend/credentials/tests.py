from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import PortfolioDocument


class DocumentGalleryTests(TestCase):
    def test_admin_upload_and_unpublish(self):
        admin = get_user_model().objects.create_superuser("documents-admin")
        self.client.force_login(admin)
        photo = BytesIO()
        Image.new("RGB", (20, 20), color="ivory").save(photo, format="PNG")
        response = self.client.post(reverse("admin:credentials_portfoliodocument_add"), {
            "title_es": "Diploma",
            "upload": SimpleUploadedFile("diploma.png", photo.getvalue(), content_type="image/png"),
            "order": 10,
            "published": "on",
        })
        self.assertEqual(response.status_code, 302)
        entry = PortfolioDocument.objects.get()
        self.client.logout()

        response = self.client.get(reverse("portfolio-documents"), {"lang": "en-US"})
        self.assertEqual(response.json(), [{"id": entry.pk, "title": "Diploma", "type": "image/png"}])
        self.assertIn("no-store", response.headers["Cache-Control"])
        attachment = reverse("portfolio-document-file", args=[entry.pk])
        response = self.client.get(attachment)
        self.assertEqual(response.content, photo.getvalue())
        self.assertEqual(response.headers["Content-Type"], "image/png")

        PortfolioDocument.objects.filter(pk=entry.pk).update(published=False)
        self.assertEqual(self.client.get(reverse("portfolio-documents")).json(), [])
        self.assertEqual(self.client.get(attachment).status_code, 404)
        self.assertEqual(self.client.head(attachment).status_code, 404)
