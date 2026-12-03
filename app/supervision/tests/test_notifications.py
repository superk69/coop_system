import datetime
import smtplib
from unittest import mock

from django.core import mail

from supervision.models import Mode, SupervisionAppointment
from supervision.notifications import notify_student
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_day, make_job, make_round, make_student


class NotifyTests(SupervisionTestCase):
    def make(self, mode=Mode.ONSITE, email="s@ubu.ac.th", **kw):
        job = make_job(make_student(email=email))
        return SupervisionAppointment.objects.create(
            job_application=job, day=make_day(make_round()), time=datetime.time(9, 30), mode=mode,
            location="อาคาร A", **kw)

    def test_created_email_sent_and_marked(self):
        a = self.make()
        self.assertTrue(notify_student(a, "created"))
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["s@ubu.ac.th"])
        self.assertIn("นัดหมายนิเทศ", m.subject)
        self.assertIn("09:30", m.body)
        self.assertIn("อาคาร A", m.body)
        self.assertIn(str(a.day.date.year + 543), m.body)
        a.refresh_from_db()
        self.assertIsNotNone(a.notified_at)

    def test_subjects_per_event(self):
        a = self.make()
        notify_student(a, "updated")
        notify_student(a, "cancelled")
        self.assertIn("เปลี่ยนแปลง", mail.outbox[0].subject)
        self.assertIn("ยกเลิก", mail.outbox[1].subject)

    def test_online_email_has_link_and_staff(self):
        a = self.make(mode=Mode.ONLINE, meeting_link="https://meet.example.com/abc", online_staff_name="คุณสมศรี")
        notify_student(a, "created")
        body = mail.outbox[0].body
        self.assertIn("https://meet.example.com/abc", body)
        self.assertIn("คุณสมศรี", body)

    def test_email_never_contains_result_comment(self):
        a = self.make(result_comment="SECRET-NOTE")
        notify_student(a, "updated")
        m = mail.outbox[0]
        self.assertNotIn("SECRET-NOTE", m.body)
        self.assertNotIn("SECRET-NOTE", m.alternatives[0][0])

    def test_no_email_returns_false(self):
        a = self.make(email="")
        self.assertFalse(notify_student(a, "created"))
        self.assertEqual(len(mail.outbox), 0)

    def test_send_failure_returns_false(self):
        a = self.make()
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=smtplib.SMTPException("down")):
            self.assertFalse(notify_student(a, "created"))
        a.refresh_from_db()
        self.assertIsNone(a.notified_at)
