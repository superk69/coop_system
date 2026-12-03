"""Business rules for supervision scheduling (spec §5.1, §6, §6.1)."""
from django.core.exceptions import ValidationError
from django.utils import timezone

from coopstack.models import JobApplication

from .models import (AppointmentStatus, Mode, PreferredMode, SupervisionAppointment, SupervisionPreference,
                     SupervisionRound)


def _today(today):
    return today or timezone.localdate()


def current_internship(student, today=None):
    """Latest APPROVED application of the student, if its internship has not ended."""
    job = (JobApplication.objects.filter(student=student, status=JobApplication.Status.APPROVED)
           .order_by("-created_at").first())
    if job is None or job.end_date < _today(today):
        return None
    return job


def active_internships(today=None):
    return (JobApplication.objects.filter(status=JobApplication.Status.APPROVED, end_date__gte=_today(today))
            .select_related("student", "student__user", "company")
            .order_by("student__student_code"))


def open_round():
    return SupervisionRound.objects.filter(is_open=True).first()


def is_online_only(round, job_application):
    return round.online_only_companies.filter(pk=job_application.company_id).exists()


def effective_mode(preference):
    if is_online_only(preference.round, preference.job_application):
        return PreferredMode.ONLINE
    return preference.preferred_mode


def onsite_count(day, exclude_pk=None):
    qs = day.appointments.filter(mode=Mode.ONSITE).exclude(status=AppointmentStatus.CANCELLED)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs.count()


def active_appointment(job_application, round):
    if round is None:
        return None
    return (SupervisionAppointment.objects.filter(job_application=job_application, day__round=round)
            .exclude(status=AppointmentStatus.CANCELLED).first())


def validate_appointment(appt):
    if appt.status == AppointmentStatus.CANCELLED or not appt.day_id or not appt.job_application_id:
        return
    day = appt.day
    errors = []
    if appt.mode == Mode.ONSITE:
        if is_online_only(day.round, appt.job_application):
            errors.append("บริษัทนี้นิเทศได้เฉพาะออนไลน์ในรอบนี้")
        used = onsite_count(day, exclude_pk=appt.pk)
        if used >= day.onsite_capacity:
            errors.append(f"วันนี้นัดไปที่บริษัทครบโควตาแล้ว ({used}/{day.onsite_capacity})")
    other = (SupervisionAppointment.objects.filter(job_application=appt.job_application, day__round=day.round)
             .exclude(status=AppointmentStatus.CANCELLED).exclude(pk=appt.pk))
    if other.exists():
        errors.append("นักศึกษามีนัดในรอบนี้อยู่แล้ว")
    if errors:
        raise ValidationError(errors)


def save_preference(round, job_application, days, preferred_mode, note, today=None):
    today = _today(today)
    days = list(days)
    if not round.is_open:
        raise ValidationError("รอบนิเทศนี้ปิดรับคำตอบแล้ว")
    if current_internship(job_application.student, today) != job_application:
        raise ValidationError("ยังไม่อยู่ในช่วงฝึกงาน")
    if not days:
        raise ValidationError("กรุณาเลือกวันที่สะดวกอย่างน้อย 1 วัน")
    for d in days:
        if d.round_id != round.pk:
            raise ValidationError("วันที่เลือกไม่อยู่ในรอบนิเทศนี้")
        if d.date < today:
            raise ValidationError("ไม่สามารถเลือกวันที่ผ่านมาแล้วได้")
    if active_appointment(job_application, round):
        raise ValidationError("อาจารย์ยืนยันนัดแล้ว ไม่สามารถแก้ไขวันที่สะดวกได้")
    if is_online_only(round, job_application):
        preferred_mode = PreferredMode.ONLINE
    pref, _ = SupervisionPreference.objects.update_or_create(
        round=round, job_application=job_application,
        defaults={"preferred_mode": preferred_mode, "note": note},
    )
    pref.available_days.set(days)
    return pref


def record_result(appointment, comment):
    if appointment.status == AppointmentStatus.CANCELLED:
        raise ValidationError("นัดนี้ถูกยกเลิกแล้ว")
    appointment.status = AppointmentStatus.DONE
    appointment.result_comment = comment
    appointment.supervised_at = timezone.now()
    appointment.save(update_fields=["status", "result_comment", "supervised_at", "updated_at"])
    return appointment


def latest_appointment(job_application):
    """Appointment to show the student: the one in the open round, else the latest non-cancelled one."""
    if job_application is None:
        return None
    return (active_appointment(job_application, open_round())
            or SupervisionAppointment.objects.filter(job_application=job_application)
            .exclude(status=AppointmentStatus.CANCELLED).order_by("-day__date").first())
