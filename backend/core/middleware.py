from django.http import JsonResponse
from django.utils.crypto import constant_time_compare, salted_hmac


HEADER = "X-Emostock-Session"
TRANSITIONS = frozenset({
    "/api/bootstrap/", "/api/auth/login/", "/api/auth/verify/",
    "/api/auth/change-initial-password/", "/api/auth/logout/",
    "/api/account/password/",
})


def session_binding(request):
    """Non-authenticating, opaque per-session identifier (never the session cookie)."""
    if not request.user.is_authenticated or not request.user.is_active or not request.session.session_key:
        return ""
    value = f"{request.user.pk}:{request.session.session_key}"
    return salted_hmac("emostock.browser-session.v1", value, algorithm="sha256").hexdigest()


class PrivateAPICacheMiddleware:
    """Do not cache business data; reject stale browser sessions before any view runs."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/"):
            return self.get_response(request)

        # Compatibility with direct API clients and ordinary download links:
        # Django authentication, CSRF and endpoint permissions remain mandatory.
        # The SPA sends this additional binding on authenticated requests to
        # prevent an old tab operating with a different account's cookie.
        expected = request.headers.get(HEADER)
        if expected is not None:
            actual = session_binding(request)
            if not actual or not constant_time_compare(expected, actual):
                response = JsonResponse({
                    "code": "session_changed",
                    "detail": "Votre session a changé ou a expiré. Rechargez l’application.",
                }, status=409)
                response["Cache-Control"] = "private, no-store"
                return response

        response = self.get_response(request)
        response["Cache-Control"] = "private, no-store"
        # Login and password changes can rotate the Django session key. The
        # current tab learns the new binding from these successful transitions.
        if request.path in TRANSITIONS and 200 <= response.status_code < 300:
            binding = session_binding(request)
            if binding:
                response[HEADER] = binding
        return response
