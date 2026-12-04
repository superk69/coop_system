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
