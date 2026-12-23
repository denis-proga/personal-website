"""Test-only helpers for fixtures that previously used a shared force_login.

Actual OTP flows are separately tested with unmodified django.test.Client.
"""
from django.conf import settings
from django.test import Client as DjangoClient, TestCase as DjangoTestCase
from core.client_cookies import scoped_cookie
from .client_auth import SESSION_SCOPE


class Client(DjangoClient):
    def force_login(self, user, backend=None, *, scopes=('it','lessons')):
        # Each fixture session has a distinct server-side session key.
        for scope in scopes:
            self.cookies.pop(settings.SESSION_COOKIE_NAME, None)
            super().force_login(user, backend)
            session = self.session
            session[SESSION_SCOPE] = scope
            session.save()
            self.cookies[scoped_cookie(scope, settings.SESSION_COOKIE_NAME)] = session.session_key
        self.cookies.pop(settings.SESSION_COOKIE_NAME, None)
        super().force_login(user, backend)


class TestCase(DjangoTestCase):
    client_class = Client
