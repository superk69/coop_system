"""Emails to students about their supervision appointment (spec §5.4). Never includes result_comment."""
import logging

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from .thaidate import thai_date

logger = logging.getLogger(__name__)

SUBJECTS = {
    "created": "[ระบบสหกิจศึกษา] นัดหมายนิเทศ",
    "updated": "[ระบบสหกิจศึกษา] เปลี่ยนแปลงนัดหมายนิเทศ",
    "cancelled": "[ระบบสหกิจศึกษา] ยกเลิกนัดหมายนิเทศ",
}


def notify_student(appointment, event):
    student = appointment.job_application.student
    to = (student.user.email or "").strip()
    if not to:
        return False
    context = {
        "event": event,
        "student": student,
        "company": appointment.job_application.company,
        "date_text": thai_date(appointment.day.date),
        "time_text": appointment.time.strftime("%H:%M"),
        "mode": appointment.get_mode_display(),
        "is_online": appointment.mode == "ONLINE",
        "location": appointment.location,
        "meeting_link": appointment.meeting_link,
        "online_staff_name": appointment.online_staff_name,
    }
    body = render_to_string("supervision/email/appointment_body.txt", context)
    html = render_to_string("supervision/email/appointment_body.html", context)
    msg = EmailMultiAlternatives(SUBJECTS[event], body, to=[to])
    msg.attach_alternative(html, "text/html")
    try:
        msg.send()
    except Exception:  # SMTP down, bad credentials, timeout...
        logger.exception("Failed to send supervision email to %s", to)
        return False
    appointment.notified_at = timezone.now()
    appointment.save(update_fields=["notified_at"])
    return True
