"""Data for the teacher overview table: one row of progress per student, built with a fixed number of queries.

Every column reads from the student's *display job*: the latest APPROVED/COMPLETED application if any,
otherwise the latest application of any status (same rule as the student detail modal).
"""
from dataclasses import dataclass
from typing import Optional, Sequence

from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce

from .models import Evaluation, JobApplication, Student, TrainingRecord, WeeklyReport

STATUS_FILTERS = [
    ("all", "ทั้งหมด"),
    ("none", "ยังไม่สมัคร"),
    ("pending", "รออนุมัติ"),
    ("rejected", "ไม่อนุมัติ/ยกเลิก"),
    ("active", "กำลังฝึก"),
    ("done", "เสร็จสิ้น"),
]
STATUS_LABELS = dict(STATUS_FILTERS)

# filter key -> JobApplication statuses of the display job
_STATUS_KEY_JOB_STATUSES = {
    "pending": ["PENDING"],
    "rejected": ["REJECTED", "CANCELLED"],
    "active": ["APPROVED"],
    "done": ["COMPLETED"],
}
_JOB_STATUS_TO_KEY = {st: key for key, sts in _STATUS_KEY_JOB_STATUSES.items() for st in sts}


def annotate_display_job(students_qs):
    """Add `display_job_id` and `display_status` (both NULL when the student has no application)."""
    jobs = JobApplication.objects.filter(student=OuterRef("pk")).order_by("-created_at", "-pk")
    approved = jobs.filter(status__in=["APPROVED", "COMPLETED"])
    qs = students_qs.annotate(
        display_job_id=Coalesce(Subquery(approved.values("pk")[:1]), Subquery(jobs.values("pk")[:1]),
                                output_field=IntegerField()),
    )
    return qs.annotate(
        display_status=Subquery(JobApplication.objects.filter(pk=OuterRef("display_job_id")).values("status")[:1]),
    )


def filter_by_status(qs, key):
    """Filter an annotate_display_job() queryset by a STATUS_FILTERS key. Unknown keys mean 'all'."""
    if key == "none":
        return qs.filter(display_job_id__isnull=True)
    if key in _STATUS_KEY_JOB_STATUSES:
        return qs.filter(display_status__in=_STATUS_KEY_JOB_STATUSES[key])
    return qs


@dataclass
class OverviewRow:
    student: Student
    job: Optional[JobApplication]
    status_key: str
    status_label: str
    company_name: str
    training_hours: int
    reports_sent: int
    reports_pending: int
    reports_rejected: int
    supervision_label: str
    supervision_online: bool
    evaluation_label: str
    evaluation_score: Optional[int]
    evaluation_approved: bool


def build_rows(students: Sequence[Student]) -> list:
    """Build OverviewRow objects for students coming from annotate_display_job(). Query count is constant."""
    from supervision.models import AppointmentStatus, Mode, SupervisionAppointment
    from supervision.thaidate import thai_date

    students = list(students)
    job_ids = [s.display_job_id for s in students if s.display_job_id]
    student_ids = [s.pk for s in students]

    jobs = JobApplication.objects.select_related("company").in_bulk(job_ids)
    reports = {
        r["job_application"]: r
        for r in WeeklyReport.objects.filter(job_application__in=job_ids).values("job_application").annotate(
            sent=Count("pk", filter=~Q(status="REJECTED")), pending=Count("pk", filter=Q(status="PENDING")),
            rejected=Count("pk", filter=Q(status="REJECTED")))
    }
    hours = {
        r["student"]: r["total"] or 0
        for r in TrainingRecord.objects.filter(student__in=student_ids, status="APPROVED").values("student").annotate(
            total=Sum("get_hours"))
    }
    appointments = {}
    for a in (SupervisionAppointment.objects.filter(job_application__in=job_ids)
              .exclude(status=AppointmentStatus.CANCELLED).select_related("day").order_by("day__date", "time")):
        appointments.setdefault(a.job_application_id, []).append(a)
    evaluations = {e.job_application_id: e for e in Evaluation.objects.filter(job_application__in=job_ids)}

    rows = []
    for s in students:
        job = jobs.get(s.display_job_id)
        status_key = _JOB_STATUS_TO_KEY.get(job.status, "none") if job else "none"
        in_progress = status_key in ("active", "done")

        appts = appointments.get(job.pk, []) if job else []
        done = [a for a in appts if a.status == AppointmentStatus.DONE]
        scheduled = [a for a in appts if a.status == AppointmentStatus.SCHEDULED]
        online = False
        if done:
            sup_label = "นิเทศแล้ว"
        elif scheduled:
            sup_label = thai_date(scheduled[0].day.date, weekday=False)
            online = scheduled[0].mode == Mode.ONLINE
        elif status_key == "active":
            sup_label = "ยังไม่นัด"
        else:
            sup_label = "—"

        ev = evaluations.get(job.pk) if job else None
        score, approved = None, False
        if ev and ev.status in ("SUBMITTED", "APPROVED"):
            score, approved = ev.total_score, ev.status == "APPROVED"
            ev_label = str(score)
        elif ev:
            ev_label = "กำลังประเมิน"
        elif in_progress:
            ev_label = "ยังไม่ประเมิน"
        else:
            ev_label = "—"

        rep = reports.get(job.pk, {}) if job else {}
        rows.append(OverviewRow(
            student=s, job=job, status_key=status_key, status_label=STATUS_LABELS[status_key],
            company_name=job.company.name if job else "",
            training_hours=hours.get(s.pk, 0),
            reports_sent=rep.get("sent", 0), reports_pending=rep.get("pending", 0),
            reports_rejected=rep.get("rejected", 0),
            supervision_label=sup_label, supervision_online=online,
            evaluation_label=ev_label, evaluation_score=score, evaluation_approved=approved,
        ))
    return rows
