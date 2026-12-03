import datetime

from django.urls import reverse

from supervision.models import Mode, SupervisionAppointment, SupervisionDay, SupervisionRound
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import (make_company, make_day, make_job, make_round, make_student, make_teacher,
                                         today)


class TeacherRoundTests(SupervisionTestCase):
    def setUp(self):
        self.client.force_login(make_teacher())

    def test_student_redirected_from_rounds(self):
        self.client.force_login(make_student().user)
        for url in [reverse("supervision:rounds"), reverse("supervision:round-edit", args=[make_round().pk])]:
            self.assertRedirects(self.client.get(url), reverse("home"), fetch_redirect_response=False)

    def test_rounds_page_lists_rounds(self):
        make_round(name="รอบทดสอบ")
        self.assertContains(self.client.get(reverse("supervision:rounds")), "รอบทดสอบ")

    def test_create_round_open_closes_previous(self):
        old = make_round(name="old")
        r = self.client.post(reverse("supervision:rounds"),
                             {"name": "ใหม่", "academic_year": 2569, "announcement": "", "is_open": "on"})
        new = SupervisionRound.objects.get(name="ใหม่")
        self.assertRedirects(r, reverse("supervision:round-edit", args=[new.pk]), fetch_redirect_response=False)
        old.refresh_from_db()
        self.assertFalse(old.is_open)
        self.assertTrue(new.is_open)

    def test_set_online_only_companies(self):
        rnd = make_round()
        c1 = make_job(make_student("660001"), company=make_company("A")).company
        make_job(make_student("660002"), company=make_company("B"))
        page = self.client.get(reverse("supervision:round-edit", args=[rnd.pk]))
        self.assertContains(page, "A")
        self.assertContains(page, "B")
        self.client.post(reverse("supervision:round-edit", args=[rnd.pk]),
                         {"name": rnd.name, "academic_year": rnd.academic_year, "is_open": "on",
                          "online_only_companies": [c1.pk]})
        self.assertEqual(list(rnd.online_only_companies.all()), [c1])

    def test_online_only_choices_exclude_companies_without_active_interns(self):
        rnd = make_round()
        make_company("NoInterns")
        page = self.client.get(reverse("supervision:round-edit", args=[rnd.pk]))
        self.assertNotContains(page, "NoInterns")

    def test_add_day(self):
        rnd = make_round()
        d = today() + datetime.timedelta(days=5)
        r = self.client.post(reverse("supervision:day-add", args=[rnd.pk]),
                             {"date": d.isoformat(), "onsite_capacity": 3, "note": "สายอีสาน"})
        self.assertEqual(r.status_code, 200)
        day = SupervisionDay.objects.get(round=rnd)
        self.assertEqual((day.date, day.onsite_capacity, day.note), (d, 3, "สายอีสาน"))
        self.assertContains(r, "สายอีสาน")

    def test_duplicate_day_shows_error(self):
        rnd = make_round()
        day = make_day(rnd)
        r = self.client.post(reverse("supervision:day-add", args=[rnd.pk]),
                             {"date": day.date.isoformat(), "onsite_capacity": 4})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "มีวันนี้ในรอบแล้ว")
        self.assertEqual(SupervisionDay.objects.count(), 1)

    def test_zero_capacity_rejected(self):
        rnd = make_round()
        self.client.post(reverse("supervision:day-add", args=[rnd.pk]),
                         {"date": (today() + datetime.timedelta(days=3)).isoformat(), "onsite_capacity": 0})
        self.assertFalse(SupervisionDay.objects.exists())

    def test_delete_day_with_appointment_refused(self):
        day = make_day(make_round())
        SupervisionAppointment.objects.create(job_application=make_job(make_student()), day=day,
                                              time=datetime.time(9, 0), mode=Mode.ONSITE)
        r = self.client.post(reverse("supervision:day-delete", args=[day.pk]))
        self.assertContains(r, "ลบไม่ได้: มีนัดในวันนี้")
        self.assertTrue(SupervisionDay.objects.filter(pk=day.pk).exists())

    def test_delete_empty_day(self):
        day = make_day(make_round())
        r = self.client.post(reverse("supervision:day-delete", args=[day.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SupervisionDay.objects.filter(pk=day.pk).exists())
