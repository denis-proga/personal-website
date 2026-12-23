"""Independent, read-only snapshot of moderated public reviews.

Never serialize models or request/session data. The live review API is
always authoritative. A failed replacement attempts to invalidate the old
copy so moderation changes are not silently left public on the CDN.
"""
from io import BytesIO
import logging
from threading import Lock

from cloudinary.uploader import upload, destroy
from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.renderers import JSONRenderer

from lessons.reviews import published, public_review_items, review_distribution

PUBLIC_ID = 'portfolio-reviews-v1.json'
MAX_ITEMS = 500
logger = logging.getLogger(__name__)
_local_lock = Lock()


def public_review_snapshot():
    data = {'version': 1, 'publishedAt': int(timezone.now().timestamp() * 1000)}
    for key, kind in (('it', 'it'), ('lessons', 'lesson')):
        qs = published(kind)
        distribution, total, average = review_distribution(qs)
        items = public_review_items(qs, kind, ('-created', '-pk'), 0, MAX_ITEMS)
        # Do not silently publish an inconsistent count/list if an edit raced
        # the two reads. The later queued publication will rebuild the copy.
        if len(items) != min(total, MAX_ITEMS):
            raise RuntimeError('Public reviews changed during export; retry publication.')
        data[key] = dict(total=total, average=average, distribution=distribution,
                         complete=total <= MAX_ITEMS, items=items)
    return data


def publish_review_snapshot():
    cloud = settings.CLOUDINARY_STORAGE
    options = dict(resource_type='raw', invalidate=True, cloud_name=cloud['CLOUD_NAME'],
                   api_key=cloud['API_KEY'], api_secret=cloud['API_SECRET'], timeout=8)
    # Serialize publishers, not booking writes. PostgreSQL's transaction lock
    # also covers multiple workers; the local lock is for SQLite/local use.
    with _local_lock, transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(%s)', [6817560298])
        try:
            return upload(BytesIO(JSONRenderer().render(public_review_snapshot())),
                          public_id=PUBLIC_ID, filename=PUBLIC_ID, overwrite=True, **options)
        except Exception:
            # On a failed replacement, removing this derived public copy is
            # safer than knowingly retaining possibly withdrawn reviews. This
            # never deletes source records. CDN invalidation is not instant.
            try:
                destroy(PUBLIC_ID, **options)
            except Exception:
                logger.exception('Could not invalidate previous public review snapshot')
            raise
