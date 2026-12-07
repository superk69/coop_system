from django.test import SimpleTestCase
from django.urls import reverse

from coopstack.models import WeeklyReport
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_job, make_student, make_teacher


def add_reports(job, n):
    for w in range(1, n + 1):
        WeeklyReport.objects.create(job_application=job, week_number=w, work_summary="งาน")


class WeeksAndReportCountTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        self.job = make_job(self.student)
        add_reports(self.job, 4)

    def test_dashboard_shows_submitted_report_count(self):
        self.client.force_login(self.student.user)
        html = self.client.get(reverse("student-dashboard")).content.decode()
        start = html.index('id="dashboard-report-count"')
        self.assertIn("4", html[start:start + 200])
        self.assertIn("/ 16", html)

    def test_report_page_shows_16_weeks(self):
        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(reverse("student-report")), "/ 16")

    def test_teacher_detail_modal_uses_16_weeks(self):
        self.client.force_login(make_teacher())
        r = self.client.get(reverse("get-student-detail-modal", args=[self.student.pk]))
        self.assertEqual(r.context["required_weeks"], 16)
        self.assertContains(r, "/ 16")


class ProxySettingsTests(SimpleTestCase):
    """Behind nginx (HTTPS) Django must know the request is secure and trust the site origins, even with DEBUG on
    (local docker setup); otherwise every POST fails with "Origin checking failed"."""

    def test_proxy_header_and_trusted_origins_always_set(self):
        from django.conf import settings
        self.assertEqual(settings.SECURE_PROXY_SSL_HEADER, ('HTTP_X_FORWARDED_PROTO', 'https'))
        self.assertIn('https://localhost', settings.CSRF_TRUSTED_ORIGINS)
        self.assertIn('https://coopdssi.ubu.ac.th', settings.CSRF_TRUSTED_ORIGINS)
