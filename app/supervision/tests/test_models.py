import datetime

from django.conf import settings
from django.db import IntegrityError, transaction

from supervision.models import Mode, PreferredMode, SupervisionAppointment, SupervisionPreference
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_day, make_job, make_round, make_student


class ModelTests(SupervisionTestCase):
    def test_opening_round_closes_others(self):
        r1 = make_round(open=True)
        r2 = make_round(open=True, name="r2")
        r1.refresh_from_db()
        self.assertFalse(r1.is_open)
        self.assertTrue(r2.is_open)

    def test_day_unique_per_round(self):
        r = make_round()
        d = make_day(r)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_day(r, date=d.date)

    def test_preference_unique_per_round_and_job(self):
        r = make_round()
        job = make_job(make_student())
        SupervisionPreference.objects.create(round=r, job_application=job, preferred_mode=PreferredMode.EITHER)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupervisionPreference.objects.create(round=r, job_application=job, preferred_mode=PreferredMode.ONLINE)

    def test_appointment_round_property(self):
        r = make_round()
        day = make_day(r)
        appt = SupervisionAppointment.objects.create(
            job_application=make_job(make_student()), day=day, time=datetime.time(9, 0), mode=Mode.ONSITE
        )
        self.assertEqual(appt.round, day.round)

    def test_time_zone_bangkok(self):
        self.assertEqual(settings.TIME_ZONE, "Asia/Bangkok")
