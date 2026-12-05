"""Access control: role decorators, teacher endpoint guard, company and student ownership."""
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from coopstack.models import User
from coopstack.permissions import role_required, teacher_required
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_student, make_teacher


@teacher_required
def _teacher_view(request):
    return HttpResponse("ok")


@role_required(User.Role.TEACHER, User.Role.COMPANY)
def _teacher_or_company_view(request):
    return HttpResponse("ok")


class RoleRequiredTests(SupervisionTestCase):
    def call(self, view, user, **headers):
        request = RequestFactory().get("/some/path/", **headers)
        request.user = user
        return view(request)

    def test_anonymous_redirects_to_login(self):
        r = self.call(_teacher_view, AnonymousUser())
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(reverse("login")))
        self.assertIn("next=", r["Location"])

    def test_htmx_anonymous_gets_hx_redirect(self):
        r = self.call(_teacher_view, AnonymousUser(), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r["HX-Redirect"].startswith(reverse("login")))
        self.assertIn("next=", r["HX-Redirect"])

    def test_wrong_role_forbidden(self):
        self.assertEqual(self.call(_teacher_view, make_student().user).status_code, 403)

    def test_right_role_passes(self):
        r = self.call(_teacher_view, make_teacher())
        self.assertEqual((r.status_code, r.content), (200, b"ok"))

    def test_multiple_roles(self):
        company = User.objects.create_user("co1", "co1@x.com", "pass!12345", role=User.Role.COMPANY)
        self.assertEqual(self.call(_teacher_or_company_view, company).status_code, 200)
