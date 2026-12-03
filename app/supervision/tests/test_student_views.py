import datetime

from django.urls import reverse

from supervision.models import AppointmentStatus, Mode, PreferredMode, SupervisionAppointment, SupervisionPreference
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_day, make_job, make_round, make_student, make_teacher, today

URL = reverse("supervision:student")


class StudentPageTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)

    def test_teacher_redirected(self):
        self.client.force_login(make_teacher())
        self.assertRedirects(self.client.get(URL), reverse("home"), fetch_redirect_response=False)

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 302)

    def test_not_eligible_message(self):
        make_job(self.student, end=today() - datetime.timedelta(days=1))
        make_round()
        r = self.client.get(URL)
        self.assertContains(r, "ยังไม่อยู่ในช่วงฝึกงาน")
        self.assertNotContains(r, 'name="available_days"')

    def test_no_open_round_message(self):
        make_job(self.student)
        self.assertContains(self.client.get(URL), "ยังไม่มีประกาศรอบนิเทศ")

    def test_form_shows_round_and_days(self):
        make_job(self.student)
        rnd = make_round(announcement="ประกาศ ABC")
        make_day(rnd)
        make_day(rnd, date=today() - datetime.timedelta(days=2))  # past day must not be offered
        r = self.client.get(URL)
        self.assertContains(r, "ประกาศ ABC")
        self.assertContains(r, "อาจารย์จะยืนยันนัดอีกครั้ง")
        self.assertEqual(len(r.context["form"].fields["available_days"].queryset), 1)
        from supervision.thaidate import thai_date
        self.assertContains(r, thai_date(today() + datetime.timedelta(days=7)))

    def test_submit_preference_saves(self):
        job = make_job(self.student)
        rnd = make_round()
        d1, d2 = make_day(rnd), make_day(rnd, date=today() + datetime.timedelta(days=9))
        r = self.client.post(URL, {"available_days": [d1.pk, d2.pk], "preferred_mode": "EITHER", "note": "บ่าย"})
        self.assertRedirects(r, URL, fetch_redirect_response=False)
        p = SupervisionPreference.objects.get(round=rnd, job_application=job)
        self.assertEqual(set(p.available_days.all()), {d1, d2})
        self.assertEqual(p.preferred_mode, PreferredMode.EITHER)

    def test_online_only_shows_locked_and_saves_online(self):
        job = make_job(self.student)
        rnd = make_round()
        rnd.online_only_companies.add(job.company)
        d = make_day(rnd)
        self.assertContains(self.client.get(URL), "นิเทศได้เฉพาะออนไลน์")
        self.client.post(URL, {"available_days": [d.pk], "preferred_mode": "ONSITE"})
        self.assertEqual(SupervisionPreference.objects.get(job_application=job).preferred_mode, PreferredMode.ONLINE)

    def test_past_day_rejected(self):
        make_job(self.student)
        rnd = make_round()
        past = make_day(rnd, date=today() - datetime.timedelta(days=1))
        r = self.client.post(URL, {"available_days": [past.pk], "preferred_mode": "EITHER"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["form"].errors)
        self.assertFalse(SupervisionPreference.objects.exists())

    def test_other_round_day_rejected(self):
        make_job(self.student)
        make_round()
        other = make_day(make_round(open=False, name="old"))
        r = self.client.post(URL, {"available_days": [other.pk], "preferred_mode": "EITHER"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SupervisionPreference.objects.exists())

    def test_post_with_no_open_round_does_nothing(self):
        make_job(self.student)
        d = make_day(make_round(open=False))
        self.client.post(URL, {"available_days": [d.pk], "preferred_mode": "EITHER"})
        self.assertFalse(SupervisionPreference.objects.exists())

    def test_appointment_card_hides_result_comment(self):
        job = make_job(self.student)
        rnd = make_round()
        SupervisionAppointment.objects.create(job_application=job, day=make_day(rnd), time=datetime.time(10, 0),
                                              mode=Mode.ONSITE, status=AppointmentStatus.DONE,
                                              result_comment="SECRET-NOTE")
        r = self.client.get(URL)
        self.assertContains(r, "นิเทศแล้ว")
        self.assertNotContains(r, "SECRET-NOTE")
        self.assertNotContains(r, 'name="available_days"')

    def test_dashboard_shows_card(self):
        job = make_job(self.student)
        SupervisionAppointment.objects.create(job_application=job, day=make_day(make_round()),
                                              time=datetime.time(13, 15), mode=Mode.ONLINE,
                                              meeting_link="https://meet.example.com/x", result_comment="SECRET-NOTE")
        r = self.client.get(reverse("student-dashboard"))
        self.assertContains(r, "13:15")
        self.assertContains(r, "https://meet.example.com/x")
        self.assertNotContains(r, "SECRET-NOTE")
