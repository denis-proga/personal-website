from django.test import TestCase

from .models import AuthorSupport


class PublicSupportTests(TestCase):
    def setUp(self):
        self.support = AuthorSupport.objects.create(
            pk=1, published=True, bizum_enabled=True, phone="+34000000000",
            bank_enabled=True, iban="EXAMPLE-TEST-ONLY", beneficiary="Test",
            message_en="Support", message_es="Apoyo",
        )

    def read(self, lang="en"):
        response = self.client.get("/api/support/", {"lang": lang})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()

    def test_only_enabled_methods_are_public(self):
        self.assertEqual(self.read("es")["message"], "Apoyo")
        self.support.bank_enabled = False
        self.support.save()
        self.assertEqual(self.read(), {"phone": "+34000000000", "message": "Support"})
        self.support.bank_enabled = True
        self.support.bizum_enabled = False
        self.support.save()
        self.assertEqual(self.read(), {
            "iban": "EXAMPLE-TEST-ONLY", "beneficiary": "Test", "message": "Support",
        })

    def test_unpublishing_removes_every_field(self):
        self.support.published = False
        self.support.save()
        self.assertEqual(self.read(), {})
