import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from coopstack.models import JobApplication, TrainingRecord
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_student, make_teacher


def tab_counts(response):
    return {t["key"]: t["count"] for t in response.context["tabs"]}


class TeacherPageTestCase(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())

    def assert_constant_queries(self, url, seed, params=None):
        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(url, params or {})
            return len(ctx.captured_queries)
        seed(5)
        small = count()
        seed(25)
        self.assertEqual(small, count())


class TrainingPageTests(TeacherPageTestCase):
    URL = reverse("teacher-verify-train")

    def setUp(self):
        super().setUp()
        self.student = make_student("660001")
        self.n = 0

    def rec(self, status="PENDING", days_ago=0, student=None):
        self.n += 1
        return TrainingRecord.objects.create(student=student or self.student, topic=f"หัวข้อ {self.n}", hours=4,
                                             proof_file="x.pdf", status=status,
                                             date=timezone.localdate() - datetime.timedelta(days=days_ago))

    def test_training_default_tab_pending_with_counts(self):
        self.rec(), self.rec(), self.rec("APPROVED"), self.rec("REJECTED")
        r = self.client.get(self.URL)
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(tab_counts(r), {"pending": 2, "approved": 1, "rejected": 1, "all": 4})
        self.assertContains(r, 'id="list-state"')

    def test_search_matches_student_name(self):
        other = make_student("660002")
        other.firstname = "ณัฐวรรณ"
        other.save()
        other.user.first_name = other.user.last_name = ""
        other.user.save()
        self.rec(student=other), self.rec()
        r = self.client.get(self.URL, {"q": "ณัฐ"})
        self.assertEqual(len(r.context["rows"]), 1)
        self.assertContains(r, "ณัฐวรรณ")

    def test_approve_keeps_tab_and_updates_counts(self):
        a = self.rec()
        self.rec()
        r = self.client.post(reverse("approve-training", args=[a.pk]),
                             {"approved_hours": "3", "teacher_comment": "", "status": "pending", "per_page": "25", "page": "1"})
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(tab_counts(r)["pending"], 1)
        a.refresh_from_db()
        self.assertEqual((a.status, a.get_hours), ("APPROVED", 3))

    def test_approve_last_item_on_last_page_keeps_tab_and_falls_back_a_page(self):
        recs = [self.rec(days_ago=30 - i) for i in range(26)]  # pending = oldest first -> recs[25] is on page 2
        r = self.client.post(reverse("approve-training", args=[recs[25].pk]),
                             {"approved_hours": "4", "teacher_comment": "", "status": "pending", "per_page": "25", "page": "2"})
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(r.context["page_obj"].number, 1)

    def test_reject_keeps_tab(self):
        a = self.rec()
        r = self.client.post(reverse("reject-training", args=[a.pk]),
                             {"teacher_comment": "ไม่ชัด", "status": "all", "per_page": "50", "page": "1"})
        self.assertEqual((r.context["status"], r.context["per_page"]), ("all", 50))
        a.refresh_from_db()
        self.assertEqual(a.status, "REJECTED")

    def test_training_list_query_count_constant(self):
        def seed(n):
            for _ in range(n):
                self.rec(student=make_student(f"67{self.n:04d}"))
        self.assert_constant_queries(self.URL, seed, {"status": "all"})


class JobPageTests(TeacherPageTestCase):
    URL = reverse("teacher-verify-job")

    def job(self, status="PENDING", year=2569, code=None):
        from supervision.tests.factories import make_job
        j = make_job(make_student(code or f"66{JobApplication.objects.count() + 100:04d}"), status=status)
        JobApplication.objects.filter(pk=j.pk).update(academic_year=year)  # save() derives it from start_date
        j.refresh_from_db()
        return j

    def test_job_default_tab_and_tabs(self):
        self.job(), self.job(), self.job("APPROVED"), self.job("COMPLETED"), self.job("REJECTED"), self.job("CANCELLED")
        r = self.client.get(self.URL)
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(tab_counts(r), {"pending": 2, "approved": 2, "rejected": 2, "all": 6})

    def test_job_year_filter_with_tab(self):
        self.job(year=2569), self.job(year=2568), self.job("APPROVED", year=2569)
        r = self.client.get(self.URL, {"year": "2569"})
        self.assertEqual(tab_counts(r), {"pending": 1, "approved": 1, "rejected": 0, "all": 2})
        self.assertEqual(len(r.context["rows"]), 1)

    def test_approve_keeps_tab_and_updates_counts(self):
        a = self.job()
        self.job()
        r = self.client.post(reverse("approve-job", args=[a.pk]),
                             {"teacher_note": "ok", "status": "pending", "per_page": "25", "page": "1"})
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(tab_counts(r)["pending"], 1)
        a.refresh_from_db()
        self.assertEqual(a.status, "APPROVED")

    def test_job_list_query_count_constant(self):
        self.assert_constant_queries(self.URL, lambda n: [self.job("APPROVED") for _ in range(n)], {"status": "all"})
