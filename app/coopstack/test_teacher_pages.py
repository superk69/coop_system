import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from coopstack.models import CompanyMaster, JobApplication, TrainingRecord, WeeklyReport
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


class ReportPageTests(TeacherPageTestCase):
    URL = reverse("teacher-verify-report")

    def report(self, week=1, status="PENDING", hours_ago=0, job=None, summary="พัฒนาระบบหน้าบ้านด้วย React"):
        from supervision.tests.factories import make_job
        job = job or make_job(make_student(f"66{WeeklyReport.objects.count() + 300:04d}"))
        r = WeeklyReport.objects.create(job_application=job, week_number=week, work_summary=summary, status=status)
        WeeklyReport.objects.filter(pk=r.pk).update(submitted_at=timezone.now() - datetime.timedelta(hours=hours_ago))
        r.refresh_from_db()
        return r

    def test_report_default_tab_pending_oldest_first(self):
        new, old = self.report(hours_ago=1), self.report(hours_ago=50)
        self.report(status="ACKNOWLEDGED")
        r = self.client.get(self.URL)
        self.assertEqual(r.context["status"], "pending")
        self.assertEqual(list(r.context["rows"]), [old, new])
        self.assertEqual(tab_counts(r), {"pending": 2, "acknowledged": 1, "rejected": 0, "all": 3})

    def test_report_summary_shows_text(self):
        self.report(summary="พัฒนาระบบหน้าบ้านด้วย React และเชื่อมต่อ API")
        r = self.client.get(self.URL)
        self.assertContains(r, "พัฒนาระบบหน้าบ้านด้วย React")
        self.assertNotContains(r, ">~<")

    def test_acknowledge_keeps_tab_week_and_year(self):
        a = self.report(week=3)
        self.report(week=3), self.report(week=4)
        year = str(a.job_application.academic_year)
        r = self.client.post(reverse("acknowledge-report", args=[a.pk]),
                             {"teacher_comment": "ดี", "status": "pending", "week": "3", "year": year,
                              "per_page": "25", "page": "1"})
        self.assertEqual((r.context["status"], r.context["state"]["week"], r.context["state"]["year"]),
                         ("pending", "3", year))
        self.assertEqual(tab_counts(r), {"pending": 1, "acknowledged": 1, "rejected": 0, "all": 2})

    def test_acknowledge_keeps_submitted_time(self):
        a = self.report(hours_ago=72)
        before = a.submitted_at
        self.client.post(reverse("acknowledge-report", args=[a.pk]), {"teacher_comment": ""})
        a.refresh_from_db()
        self.assertEqual((a.status, a.submitted_at), ("ACKNOWLEDGED", before))

    def test_report_list_query_count_constant(self):
        self.assert_constant_queries(self.URL, lambda n: [self.report() for _ in range(n)])


class EvaluationPageTests(TeacherPageTestCase):
    URL = reverse("teacher-verify-evaluation")

    def job_with_eval(self, eval_status=None, per_q=4, job_status="APPROVED"):
        from coopstack.models import Evaluation
        from supervision.tests.factories import make_job
        job = make_job(make_student(f"66{JobApplication.objects.count() + 500:04d}"), status=job_status)
        if eval_status:
            Evaluation.objects.create(job_application=job, status=eval_status,
                                      **{f"q{a}_{b}": per_q for a in range(1, 6) for b in range(1, 4)})
        return job

    def test_eval_lists_not_started_in_incomplete_tab(self):
        none_job = self.job_with_eval(None)
        self.job_with_eval("DRAFT"), self.job_with_eval("SUBMITTED"), self.job_with_eval("APPROVED")
        self.job_with_eval(None, job_status="PENDING")  # not interning -> not listed
        r = self.client.get(self.URL)
        self.assertEqual(r.context["status"], "submitted")
        self.assertEqual(tab_counts(r), {"submitted": 1, "approved": 1, "incomplete": 2, "all": 4})
        r = self.client.get(self.URL, {"status": "incomplete"})
        self.assertIn(none_job, list(r.context["rows"]))
        self.assertContains(r, "ยังไม่เริ่มประเมิน")

    def test_eval_score_out_of_75(self):
        self.job_with_eval("SUBMITTED", per_q=4)
        self.assertContains(self.client.get(self.URL), "60/75")

    def test_not_started_row_opens_modal(self):
        job = self.job_with_eval(None)
        self.assertEqual(self.client.get(reverse("get-eval-detail-modal", args=[job.pk])).status_code, 200)

    def test_acknowledge_eval_keeps_tab(self):
        job = self.job_with_eval("SUBMITTED")
        self.job_with_eval("SUBMITTED")
        r = self.client.post(reverse("acknowledge-evaluation", args=[job.evaluation.pk]),
                             {"status": "submitted", "per_page": "25", "page": "1"})
        job.refresh_from_db()
        # the internship completes when the final report is approved, not here
        self.assertEqual((job.status, job.evaluation.status), ("APPROVED", "APPROVED"))
        self.assertEqual(r.context["status"], "submitted")
        self.assertEqual(tab_counts(r)["submitted"], 1)

    def test_eval_list_query_count_constant(self):
        self.assert_constant_queries(self.URL, lambda n: [self.job_with_eval("SUBMITTED") for _ in range(n)])


class CompanyPageTests(TeacherPageTestCase):
    URL = reverse("teacher-company-summary")

    def company_with_jobs(self, name, n=1, status="APPROVED"):
        from supervision.tests.factories import make_company, make_job
        c = make_company(name)
        for _ in range(n):
            make_job(make_student(f"66{JobApplication.objects.count() + 700:04d}"), company=c, status=status)
        return c

    def row_for(self, response, company):
        return next(r for r in response.context["rows"] if r.pk == company.pk)

    def test_company_counts_use_fk_not_name_match(self):
        abc = self.company_with_jobs("ABC")
        abc_th = self.company_with_jobs("ABC Thailand")
        r = self.client.get(self.URL)
        self.assertEqual((self.row_for(r, abc).student_count, self.row_for(r, abc_th).student_count), (1, 1))

    def test_company_without_students_listed(self):
        from supervision.tests.factories import make_company
        empty = make_company("ไม่มีนักศึกษา")
        self.company_with_jobs("มีนักศึกษา")
        r = self.client.get(self.URL)
        self.assertEqual(self.row_for(r, empty).student_count, 0)
        self.assertContains(r, "ไม่มีนักศึกษา")

    def test_save_comment_keeps_search_and_page(self):
        from supervision.tests.factories import make_company
        for i in range(30):
            make_company(f"บริษัทค้นหา {i:02d}")
        target = make_company("บริษัทค้นหา 99")
        r = self.client.post(reverse("save-company-comment", args=[target.pk]),
                             {"teacher_notes": "ดีมาก", "q": "ค้นหา", "per_page": "25", "page": "2"})
        self.assertEqual((r.context["state"]["q"], r.context["page_obj"].number), ("ค้นหา", 2))
        target.refresh_from_db()
        self.assertEqual(target.teacher_notes, "ดีมาก")

    def test_company_list_query_count_constant(self):
        self.assert_constant_queries(
            self.URL, lambda n: [self.company_with_jobs(f"C{CompanyMaster.objects.count():03d}", 2) for _ in range(n)])


class AccountAndNewsPageTests(TeacherPageTestCase):
    def accounts(self, n, prefix="บริษัทบัญชี"):
        from coopstack.models import CompanyProfile, User
        from coopstack.views import get_current_year
        from supervision.tests.factories import make_company
        out = []
        for i in range(n):
            u = User.objects.create_user(f"acc{CompanyProfile.objects.count():03d}", None, "x", role=User.Role.COMPANY)
            out.append(CompanyProfile.objects.create(user=u, company=make_company(f"{prefix} {i:02d}"),
                                                     academic_year=get_current_year()))
        return out

    def news(self, n, title="ประกาศ"):
        from coopstack.models import Announcement
        return [Announcement.objects.create(title=f"{title} {i:02d}", content="เนื้อหา") for i in range(n)]

    def test_account_search_renders_partial(self):
        self.accounts(2)
        r = self.client.get(reverse("teacher-company-account"), {"q": "บัญชี"}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.templates[0].name, "teacher/partials/company_account_list.html")
        self.assertEqual(len(r.context["rows"]), 2)

    def test_delete_keeps_search_and_page(self):
        accs = self.accounts(30)
        r = self.client.delete(reverse("delete-account", args=[accs[0].pk]) + "?q=บัญชี&per_page=25&page=2")
        self.assertEqual((r.context["state"]["q"], r.context["page_obj"].number), ("บัญชี", 2))
        items = self.news(30)
        r = self.client.delete(reverse("delete-announcement", args=[items[0].pk]) + "?q=ประกาศ&per_page=25&page=2")
        self.assertEqual((r.context["state"]["q"], r.context["page_obj"].number), ("ประกาศ", 2))

    def test_news_table_paginates_25(self):
        self.news(30)
        r = self.client.get(reverse("teacher-news"))
        self.assertEqual(len(r.context["rows"]), 25)
        self.assertContains(r, 'id="list-state"')

    def test_student_news_page_unchanged(self):
        from supervision.tests.factories import make_job
        s = make_student("669999")
        make_job(s)
        self.news(2)
        self.client.force_login(s.user)
        r = self.client.get(reverse("student-news"))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("teacher/partials/news_table.html", [t.name for t in r.templates])

    def test_delete_with_state_in_body_like_htmx(self):
        """htmx 1.9 sends hx-include values of a DELETE request in the form-encoded body, not the query string."""
        items = self.news(30)
        r = self.client.delete(reverse("delete-announcement", args=[items[0].pk]),
                               "q=%E0%B8%9B%E0%B8%A3%E0%B8%B0%E0%B8%81%E0%B8%B2%E0%B8%A8&per_page=25&page=2",
                               content_type="application/x-www-form-urlencoded")
        self.assertEqual((r.context["state"]["q"], r.context["page_obj"].number), ("ประกาศ", 2))
