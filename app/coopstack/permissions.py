"""Role checks for function views (mostly HTMX endpoints).

Not logged in -> login page (HTMX: 401 + HX-Redirect so htmx replaces the whole page, not a table cell).
Logged in with another role -> 403.
"""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseForbidden

from .models import User


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                login = redirect_to_login(request.get_full_path())
                if request.headers.get("HX-Request"):
                    response = HttpResponse(status=401)
                    response["HX-Redirect"] = login["Location"]
                    return response
                return login
            if request.user.role not in roles:
                return HttpResponseForbidden("ไม่มีสิทธิ์ใช้งานส่วนนี้")
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


teacher_required = role_required(User.Role.TEACHER)
company_required = role_required(User.Role.COMPANY)
