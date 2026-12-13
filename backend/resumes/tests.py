from django.test import TestCase
from django.urls import reverse

from .models import ResumeEntry, ResumeProfile, ResumeSection


class PublicResumeTests(TestCase):
    def test_existing_translations_are_loaded_from_database(self):
        for language in ("ru", "uk", "en", "es", "de"):
            with self.subTest(language=language), self.assertNumQueries(3):
                response = self.client.get(reverse("resume-api"), {"lang": language})
                data = response.json()
                self.assertEqual(data["language"], language)
                self.assertTrue(data["name"])
                self.assertTrue(data["hasPhoto"])
                self.assertEqual(len(data["sections"]), 9)
                self.assertIn("no-store", response.headers["Cache-Control"])

    def test_hidden_entries_and_empty_sections_are_omitted(self):
        section = ResumeSection.objects.create(
            label="Licences", heading_es="Permisos", layout="levels", order=1,
        )
        entry = ResumeEntry.objects.create(section=section, title_es="Carnet B", subtitle_es="Vigente")

        def first_block():
            response = self.client.get(reverse("resume-api"), {"lang": "es"})
            return response.json()["sections"][0]

        self.assertEqual(first_block()["entries"][0]["title"], "Carnet B")
        entry.visible = False
        entry.save()
        self.assertNotEqual(first_block()["id"], section.pk)

        entry.visible = True
        entry.save()
        section.visible = False
        section.save()
        self.assertNotEqual(first_block()["id"], section.pk)

    def test_unpublishing_hides_every_public_resource(self):
        pdf = self.client.get(reverse("resume-pdf"), {"lang": "uk"})
        self.assertEqual(pdf.headers["Content-Type"], "application/pdf")
        self.assertIn("attachment", pdf.headers["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        photo = self.client.get(reverse("resume-photo"))
        self.assertEqual(photo.headers["Content-Type"], "image/jpeg")
        self.assertTrue(photo.content.startswith(b"\xff\xd8"))

        ResumeProfile.objects.update(published=False)

        response = self.client.get(reverse("resume-api"))
        self.assertEqual(response.json(), {"available": False})
        self.assertIn("no-store", response.headers["Cache-Control"])
        for url in ("resume-pdf", "resume-photo"):
            response = self.client.get(reverse(url))
            self.assertEqual(response.status_code, 404)
            self.assertIn("no-store", response.headers["Cache-Control"])
