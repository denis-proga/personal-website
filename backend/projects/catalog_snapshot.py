"""Publish public service descriptions separately from the portfolio snapshot.

No request/session serializer is used: only explicitly selected public fields
are exported. Booking availability and account operations always use Django.
"""
from io import BytesIO

from cloudinary.uploader import upload
from django.conf import settings
from django.utils import timezone
from django.utils.translation import override
from rest_framework.renderers import JSONRenderer

from itdesk.models import PageText, Service
from lessons.models import Direction, LANGUAGES
from .models import Project

PUBLIC_ID = "portfolio-catalogues-v1.json"


def public_catalogues():
    directions = [
        {"id": d.pk, "source": d.source, "target": d.target, "intro": d.introduction}
        for d in Direction.objects.filter(visible=True).order_by("source", "target")
    ]
    services = list(Service.objects.filter(visible=True).prefetch_related("examples"))
    projects = list(Project.objects.exclude(slug__isnull=True).exclude(slug="").order_by("order", "pk")[:3])
    pages = {
        row["language"]: {key: row[key] for key in ("heading", "introduction", "area")}
        for row in PageText.objects.values("language", "heading", "introduction", "area")
    }

    it = {}
    for language, _ in LANGUAGES:
        with override(language):
            it[language] = {
                "page": pages.get(language),
                "services": [
                    {"id": s.pk, "title": s.title, "skills": s.skills.splitlines(), "audience": s.audience,
                     "examples": [{"title": p.title, "slug": p.slug} for p in s.examples.all() if p.slug]}
                    for s in services
                ],
                "cases": [
                    {"title": p.title, "slug": p.slug, "description": p.short_description}
                    for p in projects
                ],
            }
    return {
        "version": 1,
        "publishedAt": int(timezone.now().timestamp() * 1000),
        "lessons": {"directions": directions},
        "it": it,
    }


def publish_catalog_snapshot():
    cloud = settings.CLOUDINARY_STORAGE
    return upload(
        BytesIO(JSONRenderer().render(public_catalogues())),
        resource_type="raw",
        public_id=PUBLIC_ID,
        filename=PUBLIC_ID,
        overwrite=True,
        invalidate=True,
        cloud_name=cloud["CLOUD_NAME"],
        api_key=cloud["API_KEY"],
        api_secret=cloud["API_SECRET"],
        timeout=8,
    )
