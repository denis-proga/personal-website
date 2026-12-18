from datetime import date
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from itdesk.models import PageText, Service
from lessons.models import Direction, Exercise
from projects.models import Project
from projects.catalog_snapshot import publish_catalog_snapshot, public_catalogues


class PublicCatalogSnapshotTests(TestCase):
    def setUp(self):
        Service.objects.all().delete()
        Direction.objects.all().delete()
        PageText.objects.all().delete()
        self.visible = Service.objects.create(
            title_ru="Сети", title_en="Networks", title_es="Redes",
            skills_ru="Wi-Fi\nDNS", skills_en="Wi-Fi\nRouting", skills_es="Wi-Fi\nRed local",
            audience="both", visible=True,
        )
        self.hidden = Service.objects.create(title_ru="NOT-EXPORTED", skills_ru="NOT-EXPORTED",
                                             audience="home", visible=False)
        self.example = Project.objects.create(slug="case", title_ru="Пример", title_en="Case",
                                              title_es="Ejemplo", start_date=date(2026,1,1))
        self.visible.examples.add(self.example)
        PageText.objects.create(language="en", heading="IT", introduction="Public introduction", area="Sabadell")
        self.direction = Direction.objects.create(source="en", target="es", introduction="Public lesson", visible=True)
        Direction.objects.create(source="de", target="ru", introduction="NOT-EXPORTED", visible=False)
        Exercise.objects.create(direction=self.direction, prompt="PRIVATE-EXERCISE", choices="A\nB",
                                answer="A", explanation="Not in backup")

    @patch("projects.catalog_snapshot.upload")
    def test_published_catalogue_matches_live_public_fields_only(self, upload):
        publish_catalog_snapshot()
        payload = json.load(upload.call_args.args[0])
        self.assertEqual(payload["version"], 1)
        self.assertIsInstance(payload["publishedAt"], int)
        self.assertEqual(set(payload), {"version", "publishedAt", "lessons", "it"})
        self.assertEqual(set(payload["it"]), {"ru", "uk", "en", "es", "de"})
        for language in payload["it"]:
            live = self.client.get("/api/it/", {"lang": language}).json()
            self.assertEqual(payload["it"][language], {key: live[key] for key in ("page", "services", "cases")})
        live = self.client.get("/api/lessons/").json()
        self.assertEqual(payload["lessons"]["directions"], [
            {key: d[key] for key in ("id", "source", "target", "intro")} for d in live["directions"]
        ])
        self.assertNotIn("NOT-EXPORTED", json.dumps(payload))
        self.assertNotIn("PRIVATE-EXERCISE", json.dumps(payload))
        self.assertNotIn("csrf", json.dumps(payload))
        self.assertEqual(upload.call_args.kwargs["public_id"], "portfolio-catalogues-v1.json")
        self.assertTrue(upload.call_args.kwargs["overwrite"])
        self.assertTrue(upload.call_args.kwargs["invalidate"])

    def test_hidden_and_deleted_content_does_not_appear_in_next_publication(self):
        self.visible.visible = False
        self.visible.save()
        self.direction.delete()
        payload = public_catalogues()
        self.assertEqual(payload["lessons"]["directions"], [])
        self.assertTrue(all(not data["services"] for data in payload["it"].values()))

    @override_settings(PORTFOLIO_SNAPSHOT_ENABLED=True)
    @patch("projects.catalog_admin.publish_catalog_snapshot")
    def test_list_editable_visibility_changes_publish_once_after_commit(self, publish):
        self.client.force_login(get_user_model().objects.create_superuser("catalog-admin"))
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(reverse("admin:itdesk_service_changelist"), {
                "form-TOTAL_FORMS": 2, "form-INITIAL_FORMS": 2,
                "form-MAX_NUM_FORMS": 1000, "form-MIN_NUM_FORMS": 0,
                "form-0-id": self.visible.pk, "form-0-order": 5,
                "form-1-id": self.hidden.pk, "form-1-order": 6, "form-1-visible": "on",
                "_save": "Save",
            })
            self.assertEqual(response.status_code, 302)
            publish.assert_not_called()
        self.assertEqual(len(callbacks), 1)
        publish.assert_called_once()
        self.visible.refresh_from_db()
        self.hidden.refresh_from_db()
        self.assertFalse(self.visible.visible)
        self.assertTrue(self.hidden.visible)

    @override_settings(PORTFOLIO_SNAPSHOT_ENABLED=True)
    @patch("projects.catalog_admin.publish_catalog_snapshot")
    def test_explicit_publication_action_without_editing_project(self, publish):
        self.client.force_login(get_user_model().objects.create_superuser("publisher"))
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("admin:projects_project_changelist"), {
                "action": "publish_public_catalogues", "_selected_action": self.example.pk,
                "index": "0",
            })
            self.assertEqual(response.status_code, 302)
        publish.assert_called_once()

    @override_settings(PORTFOLIO_SNAPSHOT_ENABLED=True)
    @patch("projects.portfolio_snapshot.upload")
    @patch("projects.catalog_admin.publish_catalog_snapshot", side_effect=RuntimeError("CDN unavailable"))
    def test_catalogue_failure_does_not_stop_existing_project_publication(self, failed, old_upload):
        self.client.force_login(get_user_model().objects.create_superuser("project-editor"))
        # Deleting a project also invokes both independent publication hooks.
        with self.assertLogs("projects.catalog_admin", level="ERROR"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("admin:projects_project_delete", args=[self.example.pk]), {"post":"yes"})
            self.assertEqual(response.status_code, 302)
        failed.assert_called_once()
        old_upload.assert_called_once()
        self.assertEqual(old_upload.call_args.kwargs["public_id"], "portfolio-data-v1.json")
