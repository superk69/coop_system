"""Role checks for function views (mostly HTMX endpoints).

Not logged in -> login page (HTMX: 401 + HX-Redirect so htmx replaces the whole page, not a table cell).
Logged in with another role -> 403.
"""
from functools import wraps
from urllib.parse import urlsplit

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseForbidden

from .models import User


def _htmx_page(request):
    """Path (+query) of the page the htmx request came from, so login returns there and not to a fragment."""
    current = urlsplit(request.headers.get("HX-Current-URL", ""))
    if not current.path:
        return request.get_full_path()
    return current.path + (f"?{current.query}" if current.query else "")


def login_required_response(request):
    """Response for an anonymous user: login redirect, or 401 + HX-Redirect for htmx requests."""
    if request.headers.get("HX-Request"):
        response = HttpResponse(status=401)
        response["HX-Redirect"] = redirect_to_login(_htmx_page(request))["Location"]
        return response
    return redirect_to_login(request.get_full_path())


class HtmxLoginMixin:
    """For LoginRequiredMixin views: htmx requests of an expired session reload the whole page to login."""

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return login_required_response(self.request)
        return super().handle_no_permission()


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return login_required_response(request)
            if request.user.role not in roles:
                return HttpResponseForbidden("ไม่มีสิทธิ์ใช้งานส่วนนี้")
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


teacher_required = role_required(User.Role.TEACHER)
company_required = role_required(User.Role.COMPANY)
