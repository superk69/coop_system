import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from coopstack import overview
from coopstack.models import Evaluation, Student, TrainingRecord, WeeklyReport
from supervision.models import AppointmentStatus, Mode, SupervisionAppointment
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_company, make_day, make_job, make_round, make_student


def rows_for(*students):
    qs = overview.annotate_display_job(Student.objects.filter(pk__in=[s.pk for s in students]).order_by("student_code"))
    return {r.student.student_code: r for r in overview.build_rows(list(qs))}


def make_eval(job, status, per_q=4):
    fields = {f"q{a}_{b}": per_q for a in range(1, 6) for b in range(1, 4)}
    return Evaluation.objects.create(job_application=job, status=status, **fields)  # total = 15 * per_q


class DisplayJobAndStatusTests(SupervisionTestCase):
    def test_display_job_prefers_approved_or_completed(self):
        s = make_student("660001")
        old = make_job(s, company=make_company("Old"), status="COMPLETED")
        new = make_job(s, company=make_company("New"), status="REJECTED")
        old.created_at = timezone.now() - datetime.timedelta(days=200)
        old.save(update_fields=["created_at"])
        row = rows_for(s)["660001"]
        self.assertEqual(row.job, old)
        self.assertEqual(row.status_key, "done")
        self.assertEqual(row.company_name, "Old")
        self.assertNotEqual(row.job, new)

    def test_status_buckets_and_filter(self):
        codes = {"none": "660100", "pending": "660101", "rejected": "660102", "cancelled": "660103",
                 "active": "660104", "done": "660105"}
        make_student(codes["none"])
        for key, status in [("pending", "PENDING"), ("rejected", "REJECTED"), ("cancelled", "CANCELLED"),
                            ("active", "APPROVED"), ("done", "COMPLETED")]:
            make_job(make_student(codes[key]), status=status)
        base = overview.annotate_display_job(Student.objects.all())

        def codes_for(key):
            return sorted(overview.filter_by_status(base, key).values_list("student_code", flat=True))

        self.assertEqual(codes_for("none"), [codes["none"]])
        self.assertEqual(codes_for("pending"), [codes["pending"]])
        self.assertEqual(codes_for("rejected"), sorted([codes["rejected"], codes["cancelled"]]))
        self.assertEqual(codes_for("active"), [codes["active"]])
        self.assertEqual(codes_for("done"), [codes["done"]])
        self.assertEqual(len(codes_for("all")), 6)
        self.assertEqual(len(codes_for("bogus")), 6)
        self.assertEqual([k for k, _ in overview.STATUS_FILTERS], ["all", "none", "pending", "rejected", "active", "done"])


class CellTests(SupervisionTestCase):
    def setUp(self):
        self.s = make_student("660001")
        self.job = make_job(self.s)

    def test_reports_sent_and_pending(self):
        for w in range(1, 6):
            WeeklyReport.objects.create(job_application=self.job, week_number=w, work_summary="x",
                                        status="PENDING" if w <= 2 else "ACKNOWLEDGED")
        row = rows_for(self.s)["660001"]
        self.assertEqual((row.reports_sent, row.reports_pending), (5, 2))

    def test_training_hours_sum_granted_only(self):
        for status, granted in [("APPROVED", 10), ("APPROVED", 6), ("PENDING", 8)]:
            TrainingRecord.objects.create(student=self.s, topic="t", date=timezone.localdate(), hours=10,
                                          get_hours=granted, proof_file="x.pdf", status=status)
        self.assertEqual(rows_for(self.s)["660001"].training_hours, 16)

    def _appt(self, status, mode=Mode.ONSITE, days=7):
        day = make_day(make_round(name=f"r{days}{status}"), date=timezone.localdate() + datetime.timedelta(days=days))
        return SupervisionAppointment.objects.create(job_application=self.job, day=day, time=datetime.time(9),
                                                     mode=mode, status=status)

    def test_supervision_cell_states(self):
        from supervision.thaidate import thai_date
        self.assertEqual(rows_for(self.s)["660001"].supervision_label, "ยังไม่นัด")
        self._appt(AppointmentStatus.CANCELLED, days=3)
        self.assertEqual(rows_for(self.s)["660001"].supervision_label, "ยังไม่นัด")
        a = self._appt(AppointmentStatus.SCHEDULED, mode=Mode.ONLINE, days=9)
        row = rows_for(self.s)["660001"]
        self.assertEqual(row.supervision_label, thai_date(a.day.date, weekday=False))
        self.assertTrue(row.supervision_online)
        self._appt(AppointmentStatus.DONE, days=1)
        self.assertEqual(rows_for(self.s)["660001"].supervision_label, "นิเทศแล้ว")
        nojob = make_student("660002")
        self.assertEqual(rows_for(nojob)["660002"].supervision_label, "—")

    def test_evaluation_cell_states(self):
        self.assertEqual(rows_for(self.s)["660001"].evaluation_label, "ยังไม่ประเมิน")
        ev = make_eval(self.job, "DRAFT")
        self.assertEqual(rows_for(self.s)["660001"].evaluation_label, "กำลังประเมิน")
        ev.status = "SUBMITTED"
        ev.save()
        row = rows_for(self.s)["660001"]
        self.assertEqual((row.evaluation_label, row.evaluation_score, row.evaluation_approved), ("60", 60, False))
        ev.status = "APPROVED"
        ev.save()
        self.assertTrue(rows_for(self.s)["660001"].evaluation_approved)
        pending = make_student("660003")
        make_job(pending, status="PENDING")
        self.assertEqual(rows_for(pending)["660003"].evaluation_label, "—")


class QueryCountTests(SupervisionTestCase):
    def _seed(self, n, start):
        rnd = make_round(name=f"r{start}")
        day = make_day(rnd, capacity=100)
        out = []
        for i in range(n):
            s = make_student(f"67{start + i:04d}")
            job = make_job(s)
            WeeklyReport.objects.create(job_application=job, week_number=1, work_summary="x")
            TrainingRecord.objects.create(student=s, topic="t", date=timezone.localdate(), hours=5, get_hours=5,
                                          proof_file="x.pdf", status="APPROVED")
            SupervisionAppointment.objects.create(job_application=job, day=day, time=datetime.time(9), mode=Mode.ONLINE)
            make_eval(job, "SUBMITTED")
            out.append(s)
        return out

    def test_build_rows_query_count_constant(self):
        small, large = self._seed(5, 0), self._seed(30, 100)

        def count(students):
            qs = overview.annotate_display_job(Student.objects.filter(pk__in=[s.pk for s in students]))
            with CaptureQueriesContext(connection) as ctx:
                rows = overview.build_rows(list(qs))
            self.assertEqual(len(rows), len(students))
            return len(ctx.captured_queries)

        self.assertEqual(count(small), count(large))


class TeacherDashboardViewTests(SupervisionTestCase):
    URL = "/teacher/dashboard/"

    def setUp(self):
        from supervision.tests.factories import make_teacher
        self.client.force_login(make_teacher())

    def _students(self, n, status="APPROVED", start=0):
        out = []
        for i in range(n):
            s = make_student(f"66{start + i:04d}")
            make_job(s, status=status)
            out.append(s)
        return out

    def test_default_25_per_page(self):
        self._students(30)
        self.assertEqual(len(self.client.get(self.URL).context["rows"]), 25)

    def test_per_page_100(self):
        self._students(30)
        self.assertEqual(len(self.client.get(self.URL, {"per_page": 100}).context["rows"]), 30)

    def test_invalid_per_page_and_status_fall_back(self):
        self._students(30)
        r = self.client.get(self.URL, {"per_page": "abc", "status": "bogus"})
        self.assertEqual(len(r.context["rows"]), 25)
        self.assertEqual(r.context["status"], "all")
        self.assertEqual(r.context["per_page"], 25)
        self.assertEqual(len(self.client.get(self.URL, {"per_page": 1000}).context["rows"]), 25)

    def test_status_filter_active(self):
        self._students(2, "APPROVED")
        self._students(3, "PENDING", start=50)
        rows = self.client.get(self.URL, {"status": "active"}).context["rows"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r.status_key == "active" for r in rows))

    def test_pagination_links_keep_filters(self):
        self._students(30)
        html = self.client.get(self.URL, {"status": "active", "per_page": 25, "q": "66"}).content.decode()
        import re
        links = re.findall(r'\?page=2&amp;([^"\']+)', html) + re.findall(r'\?page=2&([^"\']+)', html)
        self.assertTrue(links, "no page-2 link")
        self.assertTrue(all("status=active" in q and "per_page=25" in q and "q=66" in q for q in links), links)

    def test_table_shows_columns(self):
        s = make_student("660001")
        job = make_job(s, company=make_company("บริษัททดสอบ"))
        for w in range(1, 4):
            WeeklyReport.objects.create(job_application=job, week_number=w, work_summary="x",
                                        status="PENDING" if w == 3 else "ACKNOWLEDGED")
        r = self.client.get(self.URL)
        self.assertContains(r, "ส่ง 3/16")
        self.assertContains(r, "รอตรวจ 1")
        self.assertContains(r, "บริษัททดสอบ")
        for header in ["บริษัท", "อบรม", "รายงาน", "นิเทศ", "ประเมิน"]:
            self.assertContains(r, f">{header}</th>")

    def test_htmx_request_returns_partial(self):
        self._students(1)
        r = self.client.get(self.URL, HTTP_HX_REQUEST="true")
        self.assertEqual([t.name for t in r.templates][0], "teacher/partials/student_results.html")

    def test_query_count_independent_of_page_size(self):
        self._students(30)

        def count(per_page):
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(self.URL, {"per_page": per_page})
            return len(ctx.captured_queries)

        self.assertEqual(count(25), count(100))


class DashboardListingTests(SupervisionTestCase):
    URL = "/teacher/dashboard/"

    def setUp(self):
        from supervision.tests.factories import make_teacher
        self.client.force_login(make_teacher())

    def test_dashboard_renders_tabs_with_counts(self):
        for i in range(2):
            make_job(make_student(f"6601{i:02d}"), status="APPROVED")
        for i in range(3):
            make_job(make_student(f"6602{i:02d}"), status="PENDING")
        r = self.client.get(self.URL)
        counts = {t["key"]: t["count"] for t in r.context["tabs"]}
        self.assertEqual((counts["all"], counts["active"], counts["pending"]), (5, 2, 3))
        self.assertEqual(r.context["status"], "all")
        self.assertContains(r, 'role="tablist"')

    def test_search_matches_student_name(self):
        s = make_student("660777")
        s.firstname = "ณัฐวรรณ"
        s.save()
        s.user.first_name = s.user.last_name = ""
        s.user.save()
        self.assertEqual(len(self.client.get(self.URL, {"q": "ณัฐ"}).context["rows"]), 1)
