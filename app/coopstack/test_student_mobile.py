import re

from django.urls import reverse

from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_job, make_student

NAV = ["student-dashboard", "student-training", "student-job", "student-report", "supervision:student"]


def nav_html(response):
    html = response.content.decode()
    m = re.search(r'<nav id="student-bottom-nav".*?</nav>', html, re.S)
    assert m, "bottom nav missing"
    return m.group(0)


class StudentMobileTestCase(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        self.job = make_job(self.student)
        self.client.force_login(self.student.user)


class BottomNavTests(StudentMobileTestCase):
    def test_bottom_nav_has_five_links_in_order(self):
        nav = nav_html(self.client.get(reverse("student-dashboard")))
        self.assertEqual(re.findall(r'href="([^"]+)"', nav), [reverse(n) for n in NAV])

    def test_bottom_nav_marks_current_page(self):
        nav = nav_html(self.client.get(reverse("student-training")))
        self.assertEqual(nav.count('aria-current="page"'), 1)
        self.assertRegex(nav, r'href="%s"[^>]*aria-current="page"' % re.escape(reverse("student-training")))

    def test_bottom_nav_marks_supervision(self):
        nav = nav_html(self.client.get(reverse("supervision:student")))
        self.assertRegex(nav, r'href="%s"[^>]*aria-current="page"' % re.escape(reverse("supervision:student")))


class BottomNavOnlyForStudentsTests(SupervisionTestCase):
    def _render_base(self, user):
        from django.contrib.auth.models import AnonymousUser
        from django.template.loader import render_to_string
        from django.test import RequestFactory
        request = RequestFactory().get("/")
        request.user = user or AnonymousUser()
        request.resolver_match = None
        return render_to_string("base.html", request=request)

    def test_no_bottom_nav_for_anonymous_or_teacher(self):
        from supervision.tests.factories import make_teacher
        self.assertNotIn('id="student-bottom-nav"', self._render_base(None))
        self.assertNotIn('id="student-bottom-nav"', self._render_base(make_teacher()))


class TrainingPageTests(StudentMobileTestCase):
    URL = "/student/training/"

    def _record(self, topic, status, hours=10, get_hours=0):
        from django.utils import timezone

        from coopstack.models import TrainingRecord
        return TrainingRecord.objects.create(student=self.student, topic=topic, date=timezone.localdate(),
                                             hours=hours, get_hours=get_hours, proof_file="x.pdf", status=status)

    def _cards(self, response):
        html = response.content.decode()
        m = re.search(r'<ul id="training-cards".*?</ul>', html, re.S)
        self.assertIsNotNone(m, "training cards missing")
        return m.group(0)

    def test_training_cards_show_full_topic_and_status(self):
        long_topic = "การอบรมเตรียมความพร้อมก่อนออกปฏิบัติงานสหกิจศึกษา " * 3
        a = self._record(long_topic.strip(), "APPROVED", get_hours=10)
        r = self._record("หัวข้อสอง", "REJECTED")
        cards = self._cards(self.client.get(reverse("student-training")))
        self.assertIn(long_topic.strip(), cards)
        self.assertIn(a.get_status_display(), cards)
        self.assertIn(r.get_status_display(), cards)

    def test_training_form_collapsed_by_default(self):
        html = self.client.get(reverse("student-training")).content.decode()
        tag = re.search(r'<details id="training-form"[^>]*>', html)
        self.assertIsNotNone(tag)
        self.assertNotIn(" open", tag.group(0))

    def test_form_errors_render_form_open(self):
        html = self.client.post(reverse("student-training"), {"topic": ""}).content.decode()
        tag = re.search(r'<details id="training-form"[^>]*>', html)
        self.assertIsNotNone(tag)
        self.assertIn(" open", tag.group(0))

    def test_training_error_path_total_uses_granted_hours(self):
        self._record("ได้ 6 จาก 10", "APPROVED", hours=10, get_hours=6)
        r = self.client.post(reverse("student-training"), {"topic": ""})
        self.assertEqual(r.context["total_hours"], 6)


class ReportPageTests(StudentMobileTestCase):
    def _add(self, n):
        from coopstack.models import WeeklyReport
        for w in range(1, n + 1):
            WeeklyReport.objects.create(job_application=self.job, week_number=w, work_summary=f"งานสัปดาห์ {w}")

    def test_report_cards_show_week_number_and_detail_button(self):
        self._add(3)
        html = self.client.get(reverse("student-report")).content.decode()
        m = re.search(r'<ul id="report-cards".*?</ul>', html, re.S)
        self.assertIsNotNone(m, "report cards missing")
        cards = m.group(0)
        self.assertIn("สัปดาห์ที่ 1", cards)
        self.assertIn("สัปดาห์ที่ 3", cards)
        self.assertEqual(cards.count("ดูรายละเอียด"), 3)

    def test_report_labels_thai_only(self):
        self._add(1)
        html = self.client.get(reverse("student-report")).content.decode()
        for english in ["Work Summary", "Problems Found", "Knowledge Gained", "Supervisor Feedback", ">View<", ">Week<"]:
            self.assertNotIn(english, html)

    def test_report_page_without_job_redirects_with_message(self):
        self.job.status = "PENDING"
        self.job.save()
        r = self.client.get(reverse("student-report"), follow=True)
        self.assertRedirects(r, reverse("student-dashboard"))
        self.assertIn("ต้องได้รับการอนุมัติ", " ".join(str(m) for m in r.context["messages"]))

    def test_report_form_summary_shows_next_week(self):
        self._add(3)
        html = self.client.get(reverse("student-report")).content.decode()
        self.assertRegex(html, r'<details id="report-form"[^>]*>')
        self.assertIn("ส่งรายงานสัปดาห์ที่ 4", html)


class DashboardTests(StudentMobileTestCase):
    def test_dashboard_heading_thai(self):
        r = self.client.get(reverse("student-dashboard"))
        self.assertContains(r, "ภาพรวมของฉัน")
        self.assertNotContains(r, "Dashboard Student")
        self.assertNotContains(r, '<span class="text-primary">Student</span>')

    def test_dashboard_stepper_vertical_on_mobile(self):
        self.assertContains(self.client.get(reverse("student-dashboard")), "steps-vertical")


class ReviewFixTests(StudentMobileTestCase):
    def test_training_errors_scroll_form_into_view(self):
        html = self.client.post(reverse("student-training"), {"topic": ""}).content.decode()
        self.assertIn("form.scrollIntoView", html)
        self.assertNotIn("form.scrollIntoView", self.client.get(reverse("student-training")).content.decode())

    def test_collapsed_form_summary_reachable_on_desktop(self):
        for url in ["student-training", "student-report"]:
            html = self.client.get(reverse(url)).content.decode()
            summary = re.search(r'<summary class="([^"]*)"', html).group(1).split()
            self.assertNotIn("lg:hidden", summary, url)
            self.assertIn("lg:group-open:hidden", summary, url)
