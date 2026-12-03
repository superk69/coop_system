import datetime
from unittest import mock

from django.core import mail
from django.urls import reverse

from supervision.models import (AppointmentStatus, Mode, PreferredMode, SupervisionAppointment,
                                SupervisionPreference)
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import (make_day, make_job, make_round, make_student, make_teacher,
                                         today)

BOARD = reverse("supervision:board")
NEW = reverse("supervision:appointment-new")


def post_data(job, day, mode="ONSITE", time="09:00", **kw):
    d = {"job_application": job.pk, "day": day.pk, "time": time, "mode": mode, "location": "อาคาร A",
         "meeting_link": "", "online_staff_name": ""}
    d.update(kw)
    return d


class BoardTests(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())
        self.round = make_round()
        self.day = make_day(self.round, capacity=2)
        self.job = make_job(make_student("660001"))

    def test_student_redirected(self):
        self.client.force_login(self.job.student.user)
        self.assertRedirects(self.client.get(BOARD), reverse("home"), fetch_redirect_response=False)
        self.assertRedirects(self.client.post(NEW, post_data(self.job, self.day)), reverse("home"),
                             fetch_redirect_response=False)

    def test_board_groups_by_day_with_quota_counts(self):
        other = make_job(make_student("660002"))
        SupervisionAppointment.objects.create(job_application=other, day=self.day, time=datetime.time(9),
                                              mode=Mode.ONSITE)
        pref = SupervisionPreference.objects.create(round=self.round, job_application=self.job,
                                                    preferred_mode=PreferredMode.EITHER, note="บ่ายดีกว่า")
        pref.available_days.add(self.day)
        r = self.client.get(BOARD)
        entry = r.context["days"][0]
        self.assertEqual(entry["day"], self.day)
        self.assertEqual(entry["onsite_used"], 1)
        self.assertEqual([a.job_application for a in entry["appointments"]], [other])
        self.assertEqual([p.job_application for p in entry["waiting"]], [self.job])
        self.assertContains(r, "1/2")
        self.assertContains(r, "บ่ายดีกว่า")

    def test_board_lists_not_responded_excluding_expired(self):
        expired = make_job(make_student("660009"), end=today() - datetime.timedelta(days=1))
        r = self.client.get(BOARD)
        self.assertIn(self.job, r.context["not_responded"])
        self.assertNotIn(expired, r.context["not_responded"])

    def test_board_without_rounds(self):
        self.round.delete()
        r = self.client.get(BOARD)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "ยังไม่มีรอบนิเทศ")

    def test_modal_prefills_and_warns_when_not_preferred_day(self):
        r = self.client.get(NEW, {"job": self.job.pk, "day": self.day.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["form"].initial["mode"], Mode.ONSITE)
        self.assertIn(self.job.company.address, r.context["form"].initial["location"])
        self.assertContains(r, "ไม่ตรงกับวันที่นักศึกษาสะดวก")
        self.assertNotContains(r, "---------")

    def test_create_appointment_sends_email(self):
        r = self.client.post(NEW, post_data(self.job, self.day))
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r["HX-Redirect"], f"{BOARD}?round={self.round.pk}")
        a = SupervisionAppointment.objects.get()
        self.assertEqual(a.day, self.day)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("นัดหมายนิเทศ", mail.outbox[0].subject)

    def test_create_over_quota_shows_error(self):
        for i in range(2):
            SupervisionAppointment.objects.create(job_application=make_job(make_student(f"6611{i}")), day=self.day,
                                                  time=datetime.time(9 + i), mode=Mode.ONSITE)
        r = self.client.post(NEW, post_data(self.job, self.day))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "ครบโควตา")
        self.assertEqual(SupervisionAppointment.objects.filter(job_application=self.job).count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_onsite_for_online_only_shows_error(self):
        self.round.online_only_companies.add(self.job.company)
        r = self.client.post(NEW, post_data(self.job, self.day))
        self.assertContains(r, "เฉพาะออนไลน์")
        self.assertFalse(SupervisionAppointment.objects.exists())

    def test_day_outside_round_rejected(self):
        other_day = make_day(make_round(open=False, name="old"))
        r = self.client.post(NEW + f"?round={self.round.pk}", post_data(self.job, other_day))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SupervisionAppointment.objects.exists())

    def test_ineligible_job_rejected(self):
        expired = make_job(make_student("660009"), end=today() - datetime.timedelta(days=1))
        r = self.client.post(NEW, post_data(expired, self.day))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SupervisionAppointment.objects.exists())

    def _existing(self):
        a = SupervisionAppointment.objects.create(job_application=self.job, day=self.day, time=datetime.time(9),
                                                  mode=Mode.ONSITE, location="อาคาร A")
        return a, reverse("supervision:appointment-edit", args=[a.pk])

    def test_edit_time_sends_updated_email(self):
        a, url = self._existing()
        r = self.client.post(url, post_data(self.job, self.day, time="14:00"))
        self.assertEqual(r.status_code, 204)
        a.refresh_from_db()
        self.assertEqual(a.time, datetime.time(14))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("เปลี่ยนแปลง", mail.outbox[0].subject)

    def test_edit_without_change_sends_no_email(self):
        a, url = self._existing()
        self.client.post(url, post_data(self.job, self.day))
        self.assertEqual(len(mail.outbox), 0)

    def test_edit_cannot_change_student(self):
        a, url = self._existing()
        other = make_job(make_student("660002"))
        self.client.post(url, post_data(other, self.day, time="10:00"))
        a.refresh_from_db()
        self.assertEqual(a.job_application, self.job)

    def test_cancel_sends_cancel_email(self):
        a, _ = self._existing()
        r = self.client.post(reverse("supervision:appointment-cancel", args=[a.pk]))
        self.assertEqual(r.status_code, 204)
        a.refresh_from_db()
        self.assertEqual(a.status, AppointmentStatus.CANCELLED)
        self.assertIn("ยกเลิก", mail.outbox[0].subject)

    def test_email_failure_still_saves_and_warns(self):
        with mock.patch("supervision.views_teacher.notify_student", return_value=False):
            self.client.post(NEW, post_data(self.job, self.day))
        self.assertTrue(SupervisionAppointment.objects.exists())
        r = self.client.get(BOARD)
        self.assertContains(r, "บันทึกนัดแล้ว แต่ส่งอีเมลไม่สำเร็จ")

    def test_board_warns_onsite_now_online_only(self):
        self._existing()
        self.round.online_only_companies.add(self.job.company)
        r = self.client.get(BOARD)
        self.assertEqual(len(r.context["warnings"]), 1)
        self.assertContains(r, "บริษัทนี้ถูกกำหนดเป็นเฉพาะออนไลน์")


class ReviewFixTests(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())
        self.round = make_round()
        self.day = make_day(self.round)
        self.job = make_job(make_student("660001"))

    def test_editing_done_appointment_sends_no_email(self):
        a = SupervisionAppointment.objects.create(job_application=self.job, day=self.day, time=datetime.time(9),
                                                  mode=Mode.ONSITE, location="อาคาร A",
                                                  status=AppointmentStatus.DONE)
        self.client.post(reverse("supervision:appointment-edit", args=[a.pk]),
                         post_data(self.job, self.day, time="10:00"))
        a.refresh_from_db()
        self.assertEqual(a.time, datetime.time(10))
        self.assertEqual(len(mail.outbox), 0)

    def test_preference_left_without_days_counts_as_not_responded(self):
        pref = SupervisionPreference.objects.create(round=self.round, job_application=self.job,
                                                    preferred_mode=PreferredMode.EITHER)
        pref.available_days.add(self.day)
        self.client.post(reverse("supervision:day-delete", args=[self.day.pk]))
        r = self.client.get(BOARD)
        self.assertIn(self.job, r.context["not_responded"])
