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

    def test_htmx_next_is_the_page_not_the_fragment(self):
        r = self.call(_teacher_view, AnonymousUser(), HTTP_HX_REQUEST="true",
                      HTTP_HX_CURRENT_URL="http://testserver/teacher/verify-training/?page=2")
        self.assertIn("next=/teacher/verify-training/%3Fpage%3D2", r["HX-Redirect"])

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
    "report-detail-modal", "student-report-resubmit", "student-final-report", "student-final-report-resubmit", "company-evaluation-list", "get-evaluation-modal", "save-evaluation",
}
KNOWN_TEACHER_ENDPOINTS = {
    "get-student-detail-modal", "get-company-comment-modal", "save-company-comment", "get-approve-modal",
    "approve-training", "get-reject-modal", "reject-training", "get-job-approve-modal", "approve-job",
    "get-job-reject-modal", "reject-job", "get-job-detail-modal", "get-report-detail-modal", "acknowledge-report", "reject-report",
    "get-eval-detail-modal", "acknowledge-evaluation", "create-announcement", "delete-announcement",
    "get-account-modal", "get-account-modal-edit", "save-account", "update-account", "delete-account",
    "auto-gen-accounts", "get-final-report-modal", "acknowledge-final-report", "reject-final-report",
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


SCORE_FIELDS = [f"q{i}_{j}" for i in range(1, 6) for j in range(1, 4)]


class CompanyEvaluationOwnershipTests(SupervisionTestCase):
    def setUp(self):
        from coopstack.models import CompanyProfile
        from supervision.tests.factories import make_company, make_job
        self.company_a, self.company_b = make_company("บริษัท A"), make_company("บริษัท B")
        self.user = User.objects.create_user("coa", "coa@x.com", "pass!12345", role=User.Role.COMPANY)
        CompanyProfile.objects.create(user=self.user, company=self.company_a)
        self.job_a = make_job(make_student("660001", "a@ubu.ac.th"), self.company_a)
        self.job_b = make_job(make_student("660002", "b@ubu.ac.th"), self.company_b)
        self.client.force_login(self.user)

    def modal(self, job):
        return self.client.get(reverse("get-evaluation-modal", args=[job.pk]), HTTP_HX_REQUEST="true")

    def save(self, job, score="5"):
        data = {f: score for f in SCORE_FIELDS} | {"strengths": "ขยัน", "weaknesses": "ไม่มี"}
        return self.client.post(reverse("save-evaluation", args=[job.pk]), data, HTTP_HX_REQUEST="true")

    def test_own_job_modal_ok(self):
        self.assertEqual(self.modal(self.job_a).status_code, 200)

    def test_other_company_modal_404(self):
        self.assertEqual(self.modal(self.job_b).status_code, 404)

    def test_other_company_modal_creates_nothing(self):
        from coopstack.models import Evaluation
        before = Evaluation.objects.count()
        self.modal(self.job_b)
        self.assertEqual(Evaluation.objects.count(), before)

    def test_other_company_save_404(self):
        from coopstack.models import Evaluation
        ev = Evaluation.objects.create(job_application=self.job_b)
        self.assertEqual(self.save(self.job_b).status_code, 404)
        ev.refresh_from_db()
        self.assertEqual((ev.q1_1, ev.status), (0, "DRAFT"))

    def test_own_job_save_ok(self):
        from coopstack.models import Evaluation
        self.modal(self.job_a)
        self.assertEqual(self.save(self.job_a).status_code, 200)
        self.assertEqual(Evaluation.objects.get(job_application=self.job_a).status, "SUBMITTED")

    def test_pending_job_404(self):
        from supervision.tests.factories import make_job
        pending = make_job(make_student("660003", "c@ubu.ac.th"), self.company_a, status="PENDING")
        self.assertEqual(self.modal(pending).status_code, 404)

    def test_company_without_profile_gets_404(self):
        other = User.objects.create_user("cob", "cob@x.com", "pass!12345", role=User.Role.COMPANY)
        self.client.force_login(other)
        self.assertEqual(self.modal(self.job_a).status_code, 404)

    def test_teacher_and_anonymous_blocked(self):
        self.client.force_login(make_teacher())
        self.assertEqual(self.modal(self.job_a).status_code, 403)
        self.client.logout()
        self.assertNotEqual(self.modal(self.job_a).status_code, 200)

    def test_get_save_405(self):
        r = self.client.get(reverse("save-evaluation", args=[self.job_a.pk]))
        self.assertEqual(r.status_code, 405)


class StudentReportOwnershipTests(SupervisionTestCase):
    def setUp(self):
        from coopstack.models import WeeklyReport
        from supervision.tests.factories import make_job
        self.a, self.b = make_student("660001", "a@ubu.ac.th"), make_student("660002", "b@ubu.ac.th")
        self.report_a = WeeklyReport.objects.create(job_application=make_job(self.a), week_number=1,
                                                    work_summary="งาน A")
        self.report_b = WeeklyReport.objects.create(job_application=make_job(self.b), week_number=1,
                                                    work_summary="งาน B")
        self.client.force_login(self.a.user)

    def test_own_report_ok(self):
        r = self.client.get(reverse("report-detail-modal", args=[self.report_a.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)

    def test_other_students_report_404(self):
        r = self.client.get(reverse("report-detail-modal", args=[self.report_b.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 404)


class BaseViewHtmxLoginTests(SupervisionTestCase):
    """Class-based teacher/student/company views also answer htmx requests of an expired session with HX-Redirect."""

    def test_teacher_list_htmx_anonymous(self):
        r = self.client.get(reverse("teacher-verify-train"), {"page": "2"}, HTTP_HX_REQUEST="true",
                            HTTP_HX_CURRENT_URL="http://testserver/teacher/verify-training/")
        self.assertEqual(r.status_code, 401)
        self.assertIn("next=/teacher/verify-training/", r["HX-Redirect"])

    def test_supervision_modal_htmx_anonymous(self):
        r = self.client.post("/supervision/teacher/appointments/1/cancel/", HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r["HX-Redirect"].startswith(reverse("login")))

    def test_full_page_still_redirects(self):
        r = self.client.get(reverse("teacher-verify-train"))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(reverse("login")))


class CompanyYearScopeTests(SupervisionTestCase):
    def test_last_years_account_cannot_evaluate_this_years_student(self):
        from coopstack.models import CompanyProfile, Evaluation
        from supervision.tests.factories import make_company, make_job
        company = make_company("บริษัท A")
        job = make_job(make_student(), company)
        old = User.objects.create_user("old", "old@x.com", "pass!12345", role=User.Role.COMPANY)
        CompanyProfile.objects.create(user=old, company=company, academic_year=job.academic_year - 1)
        self.client.force_login(old)
        r = self.client.get(reverse("get-evaluation-modal", args=[job.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Evaluation.objects.filter(job_application=job).exists())

    def test_list_matches_by_company_not_name(self):
        from coopstack.models import CompanyMaster, CompanyProfile
        from supervision.tests.factories import make_job
        a = CompanyMaster.objects.create(name="ชื่อซ้ำ", address="ก")
        b = CompanyMaster.objects.create(name="ชื่อซ้ำ", address="ข")
        job_a, job_b = make_job(make_student("660001", "a@ubu.ac.th"), a), make_job(make_student("660002", "b@ubu.ac.th"), b)
        u = User.objects.create_user("coa", "coa@x.com", "pass!12345", role=User.Role.COMPANY)
        CompanyProfile.objects.create(user=u, company=a, academic_year=job_a.academic_year)
        self.client.force_login(u)
        ids = [s.pk for s in self.client.get(reverse("company-evaluation-list")).context["students"]]
        self.assertEqual(ids, [job_a.pk])
