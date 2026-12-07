"""When a student may send the final internship report.

Required: an APPROVED (or legacy COMPLETED) internship, every weekly report approved (REQUIRED_WEEKS),
and the company's evaluation submitted. Only one final report per internship.
"""
from .constants import REQUIRED_WEEKS
from .models import Evaluation, FinalReport


def _evaluation_submitted(job):
    return Evaluation.objects.filter(job_application=job, status__in=["SUBMITTED", "APPROVED"]).exists()


def requirements(job):
    """[(label, done), ...] in display order."""
    approved = job.reports.filter(status="ACKNOWLEDGED").count()
    submitted = _evaluation_submitted(job)
    return [
        (f"รายงานรายสัปดาห์รับรองแล้ว {approved}/{REQUIRED_WEEKS}", approved >= REQUIRED_WEEKS),
        ("สถานประกอบการส่งแบบประเมินแล้ว" if submitted else "สถานประกอบการยังไม่ส่งแบบประเมิน", submitted),
    ]


def can_submit(job):
    return (job.status in ("APPROVED", "COMPLETED")
            and not FinalReport.objects.filter(job_application=job).exists()
            and all(done for _, done in requirements(job)))
