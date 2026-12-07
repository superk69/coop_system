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
