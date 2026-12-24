"""Isolated test settings; never use for the deployed application."""
import os

# Override even an existing local .env/production environment before importing
# settings: tests cannot connect to the live database, mail or Cloudinary.
os.environ.update(
    SECRET_KEY="ci-only-not-a-production-key",
    DEBUG="True",
    DATABASE_URL="sqlite:///:memory:",
    CLOUDINARY_CLOUD_NAME="ci-local",
    CLOUDINARY_API_KEY="ci-local",
    CLOUDINARY_API_SECRET="ci-local",
    PORTFOLIO_SNAPSHOT_ENABLED="False",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    IT_CONTACT_EMAIL="",
    RESEND_API_KEY="",
    CLIENT_AUTH_DAILY_LIMIT="60",
)
os.environ.pop("CLOUDINARY_URL", None)

from .settings import *  # noqa: E402,F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SECURE_SSL_REDIRECT = False
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
PORTFOLIO_SNAPSHOT_ENABLED = False

MAIL_JOB_TOKEN = ''
MAIL_ADMIN_EMAIL = ''

GEOAPIFY_API_KEY = ''
LOCATION_DAILY_LIMIT = 1000

# Unrelated calendar tests must not become dependent on the CI wall clock.
# Dedicated quiet-hours tests explicitly enable and exercise this policy.
BOOKING_NIGHT_PAUSE_ENABLED = False

GOOGLE_ROUTES_API_KEY = ''
GOOGLE_ROUTES_MONTH_LIMIT = 600
GOOGLE_ROUTES_DAY_LIMIT = 50
