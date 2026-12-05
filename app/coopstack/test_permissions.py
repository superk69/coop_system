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


NON_TEACHER_URL_NAMES = {
    "home", "login", "logout", "register", "password_reset", "password_reset_done", "password_reset_confirm",
    "password_reset_complete", "get-register-modal", "get-forgot-modal", "announcement-list", "announcement-create",
    "download-coop-form", "student-dashboard", "student-news", "student-training", "get-training-modal",
    "student-job", "cancel-job-application", "get-cancel-job-modal", "search-company", "student-report",
    "report-detail-modal", "company-evaluation-list", "get-evaluation-modal", "save-evaluation",
}
KNOWN_TEACHER_ENDPOINTS = {
    "get-student-detail-modal", "get-company-comment-modal", "save-company-comment", "get-approve-modal",
    "approve-training", "get-reject-modal", "reject-training", "get-job-approve-modal", "approve-job",
    "get-job-reject-modal", "reject-job", "get-job-detail-modal", "get-report-detail-modal", "acknowledge-report",
    "get-eval-detail-modal", "acknowledge-evaluation", "create-announcement", "delete-announcement",
    "get-account-modal", "get-account-modal-edit", "save-account", "update-account", "delete-account",
    "auto-gen-accounts",
}


def teacher_urls():
    """(name, url) for every named pattern in coopstack/urls.py that is not public/student/company."""
    from coopstack import urls
    out = []
    for p in urls.urlpatterns:
        if p.name and p.name not in NON_TEACHER_URL_NAMES:
            out.append((p.name, reverse(p.name, kwargs={k: 1 for k in p.pattern.converters})))
    return out


class TeacherEndpointGuardTests(SupervisionTestCase):
    def check_all(self, assertion):
        for name, url in teacher_urls():
            for method in ("get", "post"):
                for headers in ({}, {"HTTP_HX_REQUEST": "true"}):
                    with self.subTest(name=name, method=method, htmx=bool(headers)):
                        assertion(getattr(self.client, method)(url, **headers).status_code)

    def test_teacher_urls_reject_anonymous(self):
        self.check_all(lambda status: self.assertNotEqual(status, 200))

    def test_teacher_urls_reject_student(self):
        self.client.force_login(make_student().user)
        self.check_all(lambda status: self.assertIn(status, (302, 403)))

    def test_guard_covers_known_endpoints(self):
        names = {name for name, _ in teacher_urls()}
        self.assertLessEqual(KNOWN_TEACHER_ENDPOINTS, names)


class TeacherMethodLimitTests(SupervisionTestCase):
    def setUp(self):
        import datetime
        from django.utils import timezone
        from coopstack.models import Announcement, CompanyProfile, TrainingRecord
        from coopstack.views import get_current_year
        from supervision.tests.factories import make_company
        self.client.force_login(make_teacher())
        self.news = Announcement.objects.create(title="ประกาศ", content="เนื้อหา")
        u = User.objects.create_user("acc1", "acc1@x.com", "pass!12345", role=User.Role.COMPANY)
        self.profile = CompanyProfile.objects.create(user=u, company=make_company("บัญชี"),
                                                     academic_year=get_current_year())
        self.training = TrainingRecord.objects.create(
            student=make_student(), topic="อบรม", hours=4, proof_file="x.pdf", status="PENDING",
            date=timezone.localdate() - datetime.timedelta(days=1))

    def test_get_cannot_delete(self):
        from coopstack.models import Announcement, CompanyProfile
        self.assertEqual(self.client.get(reverse("delete-account", args=[self.profile.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("delete-announcement", args=[self.news.pk])).status_code, 405)
        self.assertTrue(CompanyProfile.objects.filter(pk=self.profile.pk).exists())
        self.assertTrue(Announcement.objects.filter(pk=self.news.pk).exists())

    def test_get_cannot_approve(self):
        self.assertEqual(self.client.get(reverse("approve-training", args=[self.training.pk])).status_code, 405)
        self.training.refresh_from_db()
        self.assertEqual(self.training.status, "PENDING")

    def test_teacher_can_still_delete_and_approve(self):
        from coopstack.models import Announcement
        r = self.client.delete(reverse("delete-announcement", args=[self.news.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Announcement.objects.filter(pk=self.news.pk).exists())
        r = self.client.post(reverse("approve-training", args=[self.training.pk]), {"approved_hours": "4", "teacher_comment": ""},
                             HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.training.refresh_from_db()
        self.assertEqual(self.training.status, "APPROVED")
