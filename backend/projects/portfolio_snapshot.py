from io import BytesIO

from cloudinary.uploader import upload
from django.conf import settings
from rest_framework.renderers import JSONRenderer

from .models import Project, TechStack
from .serializers import ProjectSerializer, TechStackSerializer

PUBLIC_ID = "portfolio-data-v1.json"


def publish_portfolio_snapshot():
    """Publish only fields already exposed by the public portfolio API."""
    payload = {
        "version": 1,
        "stacks": TechStackSerializer(TechStack.objects.all(), many=True).data,
        "projects": ProjectSerializer(
            Project.objects.prefetch_related("stacks", "gallery"), many=True,
        ).data,
    }
    cloud = settings.CLOUDINARY_STORAGE
    return upload(
        BytesIO(JSONRenderer().render(payload)),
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
