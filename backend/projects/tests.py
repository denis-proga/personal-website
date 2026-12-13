from datetime import date
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Project, TechStack
from .portfolio_snapshot import publish_portfolio_snapshot


class PortfolioSnapshotTests(TestCase):
    @patch("projects.portfolio_snapshot.upload")
    def test_snapshot_matches_public_api_after_rename(self, upload):
        stack = TechStack.objects.create(name="Git/GitHub", order=1)
        project = Project.objects.create(slug="demo", title_en="Demo", start_date=date(2026, 1, 1))
        project.stacks.add(stack)

        publish_portfolio_snapshot()

        snapshot = json.load(upload.call_args.args[0])
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual(snapshot["stacks"], self.client.get("/api/stacks/").json())
        self.assertEqual(snapshot["projects"], self.client.get("/api/projects/").json())
        self.assertEqual(snapshot["projects"][0]["stacks"][0]["name"], "Git/GitHub")
        self.assertEqual(upload.call_args.kwargs["public_id"], "portfolio-data-v1.json")
        self.assertTrue(upload.call_args.kwargs["overwrite"])
        self.assertTrue(upload.call_args.kwargs["invalidate"])

    @override_settings(PORTFOLIO_SNAPSHOT_ENABLED=True)
    @patch("projects.admin.publish_portfolio_snapshot")
    def test_admin_schedules_publish_after_saving(self, publish):
        self.client.force_login(get_user_model().objects.create_superuser("snapshot-admin"))
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(reverse("admin:projects_techstack_add"), {
                "name": "Git/GitHub",
                "order": 1,
                "_save": "Save",
            })
            self.assertEqual(response.status_code, 302)
            publish.assert_not_called()

        self.assertEqual(len(callbacks), 1)
        publish.assert_called_once()
