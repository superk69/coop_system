"""Final internship report: eligibility, student page, teacher review, completion rule."""
import datetime

from django.urls import reverse
from django.utils import timezone

from coopstack.models import Evaluation, FinalReport, JobApplication, WeeklyReport
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_job, make_student, make_teacher

ANSWERS = {
    "has_welfare": "True", "welfare_detail": "ค่าอาหาร ค่าที่พัก",
    "how_applied": "สมัครผ่านเว็บไซต์บริษัท", "assigned_work": "พัฒนาเว็บ",
    "knowledge_gained": "Django, Docker", "work_detail": "ทำระบบรายงาน ใช้ HTMX",
    "mentor_opinion": "ใจดี ให้คำแนะนำดี", "company_opinion": "บรรยากาศดี",
}


def make_ready_job(student=None, acknowledged=16, extra=(), evaluation="SUBMITTED", status="APPROVED"):
    """A job with `acknowledged` approved weekly reports, extra (week, status) rows and an evaluation status."""
    student = student or make_student()
    job = make_job(student, start=timezone.localdate() - datetime.timedelta(days=150), status=status)
    week = 0
    for week in range(1, acknowledged + 1):
        WeeklyReport.objects.create(job_application=job, week_number=week, work_summary="งาน", status="ACKNOWLEDGED")
    for i, st in enumerate(extra, start=week + 1):
        WeeklyReport.objects.create(job_application=job, week_number=i, work_summary="งาน", status=st)
    if evaluation:
        Evaluation.objects.create(job_application=job, status=evaluation)
    return job


def make_final(job, status="PENDING", comment=""):
    data = {k: v for k, v in ANSWERS.items() if k != "has_welfare"}
    return FinalReport.objects.create(job_application=job, has_welfare=True, status=status, teacher_comment=comment,
                                      submitted_at=timezone.now(), **data)


class FinalReportRuleTests(SupervisionTestCase):
    def test_requirements_ok(self):
        from coopstack.final_report import can_submit, requirements
        job = make_ready_job()
        self.assertEqual(requirements(job), [("รายงานรายสัปดาห์รับรองแล้ว 16/16", True),
                                             ("สถานประกอบการส่งแบบประเมินแล้ว", True)])
        self.assertTrue(can_submit(job))
        self.assertTrue(can_submit(make_ready_job(make_student("660002", "b@ubu.ac.th"), evaluation="APPROVED")))

    def test_requirements_counts_only_acknowledged(self):
        from coopstack.final_report import can_submit, requirements
        job = make_ready_job(acknowledged=14, extra=("PENDING", "REJECTED"))
        self.assertEqual(requirements(job)[0], ("รายงานรายสัปดาห์รับรองแล้ว 14/16", False))
        self.assertFalse(can_submit(job))

    def test_requirements_evaluation_missing_or_draft(self):
        from coopstack.final_report import can_submit, requirements
        for i, ev in enumerate((None, "DRAFT")):
            job = make_ready_job(make_student(f"66001{i}", f"e{i}@ubu.ac.th"), evaluation=ev)
            self.assertEqual(requirements(job)[1], ("สถานประกอบการยังไม่ส่งแบบประเมิน", False))
            self.assertFalse(can_submit(job))

    def test_cannot_submit_twice(self):
        from coopstack.final_report import can_submit
        job = make_ready_job()
        make_final(job)
        self.assertFalse(can_submit(job))

    def test_cannot_submit_pending_job(self):
        from coopstack.final_report import can_submit
        self.assertFalse(can_submit(make_ready_job(status="PENDING")))


class FinalReportFormTests(SupervisionTestCase):
    def form(self, **changes):
        from coopstack.forms import FinalReportForm
        return FinalReportForm({**ANSWERS, **changes})

    def test_form_valid(self):
        self.assertTrue(self.form().is_valid())

    def test_form_welfare_detail_required_when_yes(self):
        f = self.form(welfare_detail="  ")
        self.assertFalse(f.is_valid())
        self.assertIn("welfare_detail", f.errors)

    def test_form_clears_detail_when_no(self):
        f = self.form(has_welfare="False")
        self.assertTrue(f.is_valid())
        self.assertEqual((f.cleaned_data["has_welfare"], f.cleaned_data["welfare_detail"]), (False, ""))

    def test_form_requires_all_six_texts(self):
        f = self.form(mentor_opinion="")
        self.assertFalse(f.is_valid())
        self.assertIn("mentor_opinion", f.errors)

    def test_form_requires_welfare_choice(self):
        f = self.form(has_welfare="")
        self.assertFalse(f.is_valid())
        self.assertIn("has_welfare", f.errors)


class StudentFinalReportPageTests(SupervisionTestCase):
    URL = "/student/final-report/"

    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)

    def page(self):
        return self.client.get(reverse("student-final-report")).content.decode()

    def test_page_shows_missing_items(self):
        make_ready_job(self.student, acknowledged=10, evaluation=None)
        html = self.page()
        self.assertIn('id="final-report-checklist"', html)
        self.assertIn("10/16", html)
        self.assertIn("ยังไม่ส่งแบบประเมิน", html)
        self.assertNotIn('id="final-report-form"', html)

    def test_eligible_shows_form(self):
        make_ready_job(self.student)
        html = self.page()
        self.assertIn('id="final-report-form"', html)
        for label in ("มีสวัสดิการหรือไม่", "สมัครงานที่บริษัทนี้ได้อย่างไร", "งานที่ได้รับมอบหมาย",
                      "เทคโนโลยี หรือความรู้ที่ได้จากที่ฝึกงาน", "รายละเอียดงานที่ทำ โดยสังเขป รวมเทคนิคที่ใช้",
                      "ความคิดเห็นต่อพี่เลี้ยง", "ความคิดเห็นต่อบริษัท", "รายละเอียดสวัสดิการ"):
            self.assertIn(label, html)

    def test_post_creates_pending(self):
        job = make_ready_job(self.student)
        r = self.client.post(reverse("student-final-report"), ANSWERS)
        self.assertEqual(r.status_code, 302)
        fr = FinalReport.objects.get(job_application=job)
        self.assertEqual(fr.status, "PENDING")
        self.assertIsNotNone(fr.submitted_at)

    def test_post_twice_one_row(self):
        make_ready_job(self.student)
        self.client.post(reverse("student-final-report"), ANSWERS)
        r = self.client.post(reverse("student-final-report"), ANSWERS)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(FinalReport.objects.count(), 1)

    def test_post_not_eligible_refused(self):
        make_ready_job(self.student, acknowledged=3)
        self.client.post(reverse("student-final-report"), ANSWERS)
        self.assertEqual(FinalReport.objects.count(), 0)

    def test_post_invalid_shows_errors(self):
        make_ready_job(self.student)
        r = self.client.post(reverse("student-final-report"), {**ANSWERS, "mentor_opinion": ""})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(FinalReport.objects.count(), 0)
        self.assertIn('id="final-report-form"', r.content.decode())

    def test_view_after_submit(self):
        make_final(make_ready_job(self.student))
        html = self.page()
        self.assertIn('id="final-report-view"', html)
        self.assertIn("รอตรวจ", html)
        self.assertIn("ใจดี ให้คำแนะนำดี", html)

    def test_rejected_shows_reason_and_resubmit(self):
        make_final(make_ready_job(self.student), "REJECTED", "เขียนรายละเอียดงานเพิ่ม")
        html = self.page()
        self.assertIn("เขียนรายละเอียดงานเพิ่ม", html)
        self.assertIn(reverse("student-final-report-resubmit"), html)

    def test_resubmit_updates_same_row(self):
        fr = make_final(make_ready_job(self.student), "REJECTED", "เพิ่มรายละเอียด")
        old = timezone.now() - datetime.timedelta(days=2)
        FinalReport.objects.filter(pk=fr.pk).update(submitted_at=old)
        get = self.client.get(reverse("student-final-report-resubmit"))
        self.assertIn("ทำระบบรายงาน ใช้ HTMX", get.content.decode())
        r = self.client.post(reverse("student-final-report-resubmit"), {**ANSWERS, "work_detail": "ละเอียดขึ้นมาก"})
        self.assertEqual(r.status_code, 302)
        fr.refresh_from_db()
        self.assertEqual((fr.work_detail, fr.status, fr.teacher_comment), ("ละเอียดขึ้นมาก", "PENDING", "เพิ่มรายละเอียด"))
        self.assertGreater(fr.submitted_at, old)
        self.assertEqual(FinalReport.objects.count(), 1)

    def test_resubmit_404_unless_rejected(self):
        url = reverse("student-final-report-resubmit")
        self.assertEqual(self.client.get(url).status_code, 404)  # no job at all
        job = make_ready_job(self.student)
        self.assertEqual(self.client.get(url).status_code, 404)  # no report
        for st in ("PENDING", "ACKNOWLEDGED"):
            FinalReport.objects.all().delete()
            make_final(job, st)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, ANSWERS).status_code, 404)

    def test_other_students_report_not_shown(self):
        other = make_student("660002", "b@ubu.ac.th")
        make_final(make_ready_job(other), "REJECTED", "ของคนอื่นเท่านั้น")
        make_ready_job(self.student, acknowledged=2)
        self.assertNotIn("ของคนอื่นเท่านั้น", self.page())

    def test_dashboard_card_and_status_text(self):
        make_final(make_ready_job(self.student))
        r = self.client.get(reverse("student-dashboard"))
        html = r.content.decode()
        self.assertIn(reverse("student-final-report"), html)
        self.assertIn('id="dashboard-final-report"', html)
        self.assertIn("ส่งแล้ว รออาจารย์ตรวจ", html)
