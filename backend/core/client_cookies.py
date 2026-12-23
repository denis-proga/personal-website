"""Preserve Django's session/CSRF middleware, isolate its cookies per service.

The route, not a caller-controlled header or body field, selects the namespace.
The default admin/session cookies are never accepted as client-service cookies.
The shared signed booking-risk cookie is deliberately untouched.
"""
from django.conf import settings


def client_scope(path):
    if path.startswith('/api/it/'):
        return 'it'
    if path.startswith('/api/lessons/'):
        return 'lessons'
    return None


def scoped_cookie(scope, name):
    return f'dc_{scope}_{name}'


class ClientServiceCookies:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        scope = client_scope(request.path_info)
        if not scope:
            return self.get_response(request)
        request.client_scope = scope
        names = (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME)
        # Present only the matching client's cookie to the standard middleware.
        for name in names:
            value = request.COOKIES.get(scoped_cookie(scope, name))
            request.COOKIES.pop(name, None)
            if value is not None:
                request.COOKIES[name] = value
        response = self.get_response(request)
        for name in names:
            if name in response.cookies:
                original = response.cookies.pop(name)
                target = scoped_cookie(scope, name)
                response.cookies[target] = original.value
                response.cookies[target].update(original)
                response.cookies[target]['path'] = f'/api/{scope}/'
        return response
