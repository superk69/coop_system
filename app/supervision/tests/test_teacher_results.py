import datetime

from django.core import mail
from django.urls import reverse

from supervision.models import AppointmentStatus, Mode, SupervisionAppointment
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_day, make_job, make_round, make_student, make_teacher

LIST = reverse("supervision:appointments")
EXPORT = reverse("supervision:export")


class ResultTests(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())
        self.round = make_round()
        self.day = make_day(self.round)
        self.onsite = SupervisionAppointment.objects.create(
            job_application=make_job(make_student("660001")), day=self.day, time=datetime.time(9),
            mode=Mode.ONSITE, location="อาคาร A", result_comment="SECRET-NOTE")
        self.online = SupervisionAppointment.objects.create(
            job_application=make_job(make_student("660002")), day=self.day, time=datetime.time(10),
            mode=Mode.ONLINE, meeting_link="https://meet.example.com/x", online_staff_name="คุณสมศรี")

    def test_record_result_marks_done_no_email(self):
        url = reverse("supervision:result", args=[self.online.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"result_comment": "นักศึกษาทำงานดี"})
        self.assertEqual(r.status_code, 204)
        self.assertTrue(r["HX-Redirect"].startswith(LIST))
        self.online.refresh_from_db()
        self.assertEqual(self.online.status, AppointmentStatus.DONE)
        self.assertEqual(self.online.result_comment, "นักศึกษาทำงานดี")
        self.assertEqual(len(mail.outbox), 0)

    def test_result_requires_comment(self):
        r = self.client.post(reverse("supervision:result", args=[self.online.pk]), {"result_comment": ""})
        self.assertEqual(r.status_code, 200)
        self.online.refresh_from_db()
        self.assertEqual(self.online.status, AppointmentStatus.SCHEDULED)

    def test_result_on_cancelled_rejected(self):
        self.online.status = AppointmentStatus.CANCELLED
        self.online.save()
        r = self.client.post(reverse("supervision:result", args=[self.online.pk]), {"result_comment": "x"})
        self.assertEqual(r.status_code, 200)
        self.online.refresh_from_db()
        self.assertEqual(self.online.status, AppointmentStatus.CANCELLED)

    def test_list_shows_comment_to_teacher(self):
        self.assertContains(self.client.get(LIST), "SECRET-NOTE")

    def test_list_filters_by_mode(self):
        r = self.client.get(LIST, {"mode": "ONLINE"})
        self.assertEqual(list(r.context["appointments"]), [self.online])

    def test_list_filters_by_status(self):
        self.onsite.status = AppointmentStatus.DONE
        self.onsite.save()
        r = self.client.get(LIST, {"status": "DONE"})
        self.assertEqual(list(r.context["appointments"]), [self.onsite])

    def test_list_filters_by_round(self):
        other = SupervisionAppointment.objects.create(
            job_application=make_job(make_student("660003")), day=make_day(make_round(open=False, name="old")),
            time=datetime.time(9), mode=Mode.ONSITE)
        r = self.client.get(LIST, {"round": self.round.pk})
        self.assertNotIn(other, list(r.context["appointments"]))

    def test_export_online_only_csv(self):
        r = self.client.get(EXPORT, {"mode": "ONLINE"})
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment", r["Content-Disposition"])
        text = r.content.decode("utf-8")
        self.assertTrue(text.startswith("﻿"))
        lines = text.lstrip("﻿").splitlines()
        self.assertEqual(lines[0], "วันที่,เวลา,รหัสนักศึกษา,ชื่อ-สกุล,บริษัท,รูปแบบ,สถานที่/ลิงก์,เจ้าหน้าที่,สถานะ")
        self.assertEqual(len(lines), 2)
        self.assertIn("660002", lines[1])
        self.assertIn("https://meet.example.com/x", lines[1])
        self.assertIn("คุณสมศรี", lines[1])
        self.assertNotIn("SECRET-NOTE", text)

    def test_export_all_excludes_result_comment(self):
        text = self.client.get(EXPORT).content.decode("utf-8")
        self.assertEqual(len(text.splitlines()), 3)
        self.assertNotIn("SECRET-NOTE", text)

    def test_student_cannot_export_or_list(self):
        self.client.force_login(self.onsite.job_application.student.user)
        for url in [EXPORT, LIST, reverse("supervision:result", args=[self.onsite.pk])]:
            self.assertRedirects(self.client.get(url), reverse("home"), fetch_redirect_response=False)
