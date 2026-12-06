"""Weekly reports: send only finished weeks, teacher comments, reject + resubmit."""
import datetime

from django.urls import reverse
from django.utils import timezone

from coopstack.models import WeeklyReport
from coopstack.weekly import can_send, next_week, week_open_date
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_job, make_student, make_teacher


def add_report(job, week, status="PENDING", comment="", summary=None):
    return WeeklyReport.objects.create(job_application=job, week_number=week, status=status,
                                       teacher_comment=comment, work_summary=summary or f"งานสัปดาห์ {week}")


class WeekRuleTests(SupervisionTestCase):
    def setUp(self):
        self.job = make_job(make_student(), start=datetime.date(2026, 1, 5), end=datetime.date(2026, 5, 1))

    def test_open_date(self):
        self.assertEqual(week_open_date(self.job, 1), datetime.date(2026, 1, 12))
        self.assertEqual(week_open_date(self.job, 3), datetime.date(2026, 1, 26))

    def test_open_on_boundary_day(self):
        self.assertTrue(can_send(self.job, 1, datetime.date(2026, 1, 12)))
        self.assertFalse(can_send(self.job, 1, datetime.date(2026, 1, 11)))

    def test_next_week_counts_rejected(self):
        add_report(self.job, 1, "ACKNOWLEDGED")
        add_report(self.job, 2, "REJECTED")
        self.assertEqual(next_week(self.job), 3)

    def test_only_next_week(self):
        later = datetime.date(2026, 6, 1)
        self.assertFalse(can_send(self.job, 2, later))
        self.assertTrue(can_send(self.job, 1, later))

    def test_after_last_week_none(self):
        for w in range(1, 17):
            add_report(self.job, w)
        self.assertIsNone(next_week(self.job))
        self.assertFalse(can_send(self.job, 17, datetime.date(2027, 1, 1)))


class StudentReportPageTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)

    def job(self, days_ago):
        today = timezone.localdate()
        return make_job(self.student, start=today - datetime.timedelta(days=days_ago),
                        end=today + datetime.timedelta(days=120))

    def page(self):
        return self.client.get(reverse("student-report")).content.decode()

    def post_week(self, week, summary="ทำงาน"):
        return self.client.post(reverse("student-report"), {"week_number": week, "work_summary": summary},
                                HTTP_HX_REQUEST="true")

    def test_week_not_finished_shows_open_date(self):
        from supervision.thaidate import thai_date
        job = self.job(3)
        html = self.page()
        self.assertIn("สัปดาห์ที่ 1 ส่งได้ตั้งแต่", html)
        self.assertIn(thai_date(week_open_date(job, 1), weekday=False), html)
        self.assertNotIn('id="report-form"', html)

    def test_finished_week_shows_form(self):
        self.job(7)
        html = self.page()
        self.assertIn('id="report-form"', html)
        self.assertIn("สัปดาห์ที่ 1", html)

    def test_post_before_week_ends_refused(self):
        self.job(3)
        self.post_week(1)
        self.assertEqual(WeeklyReport.objects.count(), 0)

    def test_post_wrong_week_refused(self):
        job = self.job(30)
        add_report(job, 1)
        self.post_week(9)
        self.post_week(1)
        self.assertEqual(WeeklyReport.objects.count(), 1)

    def test_post_next_week_saved(self):
        self.job(30)
        self.post_week(1)
        self.assertEqual(list(WeeklyReport.objects.values_list("week_number", "status")), [(1, "PENDING")])

    def test_future_start_shows_open_date(self):
        self.job(-10)
        r = self.client.get(reverse("student-report"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("ส่งได้ตั้งแต่", r.content.decode())
        self.assertNotIn('id="report-form"', r.content.decode())

    def test_all_weeks_sent_hides_form(self):
        job = self.job(200)
        for w in range(1, 17):
            add_report(job, w)
        html = self.page()
        self.assertNotIn('id="report-form"', html)
        self.assertNotIn("ส่งได้ตั้งแต่", html)

    def test_teacher_comment_shown_in_list(self):
        add_report(self.job(30), 1, "ACKNOWLEDGED", "ดีมาก ทำต่อไป")
        self.assertIn("ดีมาก ทำต่อไป", self.page())

    def test_rejected_banner_with_reason(self):
        add_report(self.job(30), 1, "REJECTED", "เขียนรายละเอียดเพิ่ม")
        html = self.page()
        self.assertIn('id="rejected-reports"', html)
        self.assertIn("เขียนรายละเอียดเพิ่ม", html)

    def test_badge_three_states(self):
        job = self.job(30)
        add_report(job, 1, "ACKNOWLEDGED")
        add_report(job, 2, "REJECTED", "แก้")
        add_report(job, 3, "PENDING")
        html = self.page()
        for label in ("รับรองแล้ว", "ไม่รับรอง", "รอตรวจ"):
            self.assertIn(label, html)

    def test_detail_modal_shows_comment(self):
        r = add_report(self.job(30), 1, "REJECTED", "เหตุผลที่ตีกลับ")
        html = self.client.get(reverse("report-detail-modal", args=[r.pk]), HTTP_HX_REQUEST="true").content.decode()
        self.assertIn("เหตุผลที่ตีกลับ", html)

    def test_dashboard_count_excludes_rejected(self):
        job = self.job(30)
        add_report(job, 1)
        add_report(job, 2)
        add_report(job, 3, "REJECTED", "x")
        self.assertEqual(self.client.get(reverse("student-dashboard")).context["reports_count"], 2)


class ResubmitTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        today = timezone.localdate()
        self.job = make_job(self.student, start=today - datetime.timedelta(days=30))
        self.report = add_report(self.job, 1, "REJECTED", "ขอรายละเอียดเพิ่ม", summary="สรุปเดิม")
        self.client.force_login(self.student.user)

    def url(self, report=None):
        return reverse("student-report-resubmit", args=[(report or self.report).pk])

    def test_banner_links_resubmit(self):
        self.assertIn(self.url(), self.client.get(reverse("student-report")).content.decode())

    def test_resubmit_form_prefilled(self):
        r = self.client.get(self.url(), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("สรุปเดิม", html)
        self.assertIn("ขอรายละเอียดเพิ่ม", html)

    def test_resubmit_updates_same_row(self):
        old = timezone.now() - datetime.timedelta(days=2)
        WeeklyReport.objects.filter(pk=self.report.pk).update(submitted_at=old)
        r = self.client.post(self.url(), {"work_summary": "สรุปใหม่ละเอียดขึ้น"}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r["HX-Redirect"], reverse("student-report"))
        self.report.refresh_from_db()
        self.assertEqual((self.report.work_summary, self.report.status), ("สรุปใหม่ละเอียดขึ้น", "PENDING"))
        self.assertGreater(self.report.submitted_at, old)
        self.assertEqual(self.report.teacher_comment, "ขอรายละเอียดเพิ่ม")
        self.assertEqual(WeeklyReport.objects.count(), 1)

    def test_resubmit_only_own_rejected(self):
        other = make_student("660002", "o@ubu.ac.th")
        other_report = add_report(make_job(other), 1, "REJECTED", "x", summary="ของคนอื่น")
        pending = add_report(self.job, 2, "PENDING", summary="รอ")
        acked = add_report(self.job, 3, "ACKNOWLEDGED", summary="ผ่าน")
        for rep in (other_report, pending, acked):
            with self.subTest(status=rep.status, own=rep.job_application_id == self.job.pk):
                self.assertEqual(self.client.get(self.url(rep)).status_code, 404)
                self.assertEqual(self.client.post(self.url(rep), {"work_summary": "แก้"}).status_code, 404)
                before = rep.work_summary
                rep.refresh_from_db()
                self.assertEqual(rep.work_summary, before)

    def test_resubmit_blank_summary_rejected(self):
        self.client.post(self.url(), {"work_summary": ""}, HTTP_HX_REQUEST="true")
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "REJECTED")


class TeacherReviewTests(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())
        self.student = make_student()
        self.job = make_job(self.student, start=timezone.localdate() - datetime.timedelta(days=60))
        self.report = add_report(self.job, 1)

    def reject(self, report, reason):
        return self.client.post(reverse("reject-report", args=[report.pk]), {"teacher_comment": reason},
                                HTTP_HX_REQUEST="true")

    def test_reject_with_reason(self):
        r = self.reject(self.report, "ขอรายละเอียดงานเพิ่ม")
        self.assertEqual(r.status_code, 200)
        self.assertIn("teacher/partials/report_list.html", [t.name for t in r.templates])
        self.report.refresh_from_db()
        self.assertEqual((self.report.status, self.report.teacher_comment), ("REJECTED", "ขอรายละเอียดงานเพิ่ม"))

    def test_reject_requires_reason(self):
        self.reject(self.report, "   ")
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "PENDING")

    def test_cannot_review_non_pending(self):
        self.report.status, self.report.teacher_comment = "REJECTED", "เดิม"
        self.report.save()
        self.client.post(reverse("acknowledge-report", args=[self.report.pk]), {"teacher_comment": "ok"})
        self.reject(self.report, "ใหม่")
        self.report.refresh_from_db()
        self.assertEqual((self.report.status, self.report.teacher_comment), ("REJECTED", "เดิม"))

    def test_rejected_tab(self):
        from coopstack.test_teacher_pages import tab_counts
        add_report(self.job, 2, "ACKNOWLEDGED")
        add_report(self.job, 3, "REJECTED", "x")
        r = self.client.get(reverse("teacher-verify-report"))
        self.assertEqual(tab_counts(r), {"pending": 1, "acknowledged": 1, "rejected": 1, "all": 3})

    def test_resubmitted_back_in_pending(self):
        from coopstack.test_teacher_pages import tab_counts
        self.reject(self.report, "แก้")
        self.client.force_login(self.student.user)
        self.client.post(reverse("student-report-resubmit", args=[self.report.pk]), {"work_summary": "ใหม่"})
        self.client.force_login(make_teacher("t2"))
        r = self.client.get(reverse("teacher-verify-report"))
        self.assertEqual(tab_counts(r)["pending"], 1)
        self.assertEqual(tab_counts(r)["rejected"], 0)

    def test_modal_buttons(self):
        pending = self.client.get(reverse("get-report-detail-modal", args=[self.report.pk])).content.decode()
        self.assertIn(reverse("reject-report", args=[self.report.pk]), pending)
        self.assertIn(reverse("acknowledge-report", args=[self.report.pk]), pending)
        self.reject(self.report, "เหตุผลตีกลับ")
        rejected = self.client.get(reverse("get-report-detail-modal", args=[self.report.pk])).content.decode()
        self.assertIn("เหตุผลตีกลับ", rejected)
        self.assertNotIn(reverse("reject-report", args=[self.report.pk]), rejected)
        self.assertNotIn(reverse("acknowledge-report", args=[self.report.pk]), rejected)

    def test_overview_counts_exclude_rejected(self):
        from coopstack.overview import annotate_display_job, build_rows
        from coopstack.models import Student
        self.report.status = "ACKNOWLEDGED"
        self.report.save()
        add_report(self.job, 2, "ACKNOWLEDGED")
        add_report(self.job, 3, "REJECTED", "x")
        add_report(self.job, 4)
        row = build_rows(annotate_display_job(Student.objects.filter(pk=self.student.pk)))[0]
        self.assertEqual((row.reports_sent, row.reports_pending, row.reports_rejected), (3, 1, 1))


class ResubmitLabelTests(SupervisionTestCase):
    def test_resubmit_labels_match_main_form(self):
        student = make_student()
        job = make_job(student, start=timezone.localdate() - datetime.timedelta(days=30))
        report = add_report(job, 1, "REJECTED", "แก้")
        self.client.force_login(student.user)
        html = self.client.get(reverse("student-report-resubmit", args=[report.pk])).content.decode()
        for label in ("สรุปงานที่ปฏิบัติ", "ปัญหาที่พบ", "สิ่งที่ได้เรียนรู้", "ข้อเสนอแนะจากพี่เลี้ยง"):
            self.assertIn(label, html)
        self.assertNotIn("Supervisor Feedback", html)


class ReviewFixTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        self.job = make_job(self.student, start=timezone.localdate() - datetime.timedelta(days=60))
        self.client.force_login(self.student.user)

    def test_gap_in_weeks_offers_missing_week(self):
        add_report(self.job, 1)
        add_report(self.job, 3)
        self.assertEqual(next_week(self.job), 2)
        self.client.post(reverse("student-report"), {"week_number": 2, "work_summary": "งาน"})
        self.assertEqual(sorted(self.job.reports.values_list("week_number", flat=True)), [1, 2, 3])
        self.assertEqual(next_week(self.job), 4)

    def test_duplicate_week_no_500(self):
        from unittest import mock
        add_report(self.job, 1)
        with mock.patch("coopstack.weekly.can_send", return_value=True):
            r = self.client.post(reverse("student-report"), {"week_number": 1, "work_summary": "ซ้ำ"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.job.reports.count(), 1)

    def test_resubmitted_report_labels_old_reason(self):
        add_report(self.job, 1, "PENDING", "เหตุผลเดิม")
        html = self.client.get(reverse("student-report")).content.decode()
        self.assertIn("เหตุผลที่เคยไม่รับรอง: เหตุผลเดิม", html)
        self.assertNotIn("อาจารย์: เหตุผลเดิม", html)
