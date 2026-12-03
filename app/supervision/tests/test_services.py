import datetime

from django.core.exceptions import ValidationError

from supervision import services
from supervision.models import (AppointmentStatus, Mode, PreferredMode, SupervisionAppointment,
                                SupervisionPreference)
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_company, make_day, make_job, make_round, make_student, today


def appt(job, day, mode=Mode.ONSITE, time=datetime.time(9, 0), status=AppointmentStatus.SCHEDULED):
    return SupervisionAppointment(job_application=job, day=day, time=time, mode=mode, status=status)


class EligibilityTests(SupervisionTestCase):
    def test_current_internship_approved_active(self):
        s = make_student()
        job = make_job(s)
        self.assertEqual(services.current_internship(s), job)
        self.assertIn(job, services.active_internships())

    def test_expired_internship_not_eligible(self):
        s = make_student()
        job = make_job(s, end=today() - datetime.timedelta(days=1))
        self.assertIsNone(services.current_internship(s))
        self.assertNotIn(job, services.active_internships())

    def test_pending_not_eligible(self):
        s = make_student()
        make_job(s, status="PENDING")
        self.assertIsNone(services.current_internship(s))


class QuotaTests(SupervisionTestCase):
    def setUp(self):
        self.round = make_round()
        self.day = make_day(self.round, capacity=4)
        self.jobs = [make_job(make_student(f"66{i:04d}")) for i in range(6)]
        for i in range(4):
            appt(self.jobs[i], self.day, time=datetime.time(8 + i, 0)).save()

    def test_quota_blocks_fifth_onsite(self):
        with self.assertRaises(ValidationError) as cm:
            appt(self.jobs[4], self.day).full_clean()
        self.assertIn("ครบโควตา", str(cm.exception))

    def test_online_not_counted(self):
        appt(self.jobs[4], self.day, mode=Mode.ONLINE).full_clean()
        self.assertEqual(services.onsite_count(self.day), 4)

    def test_cancelled_not_counted(self):
        a = SupervisionAppointment.objects.filter(day=self.day).first()
        a.status = AppointmentStatus.CANCELLED
        a.save()
        self.assertEqual(services.onsite_count(self.day), 3)
        appt(self.jobs[4], self.day).full_clean()

    def test_edit_same_day_excludes_self(self):
        a = SupervisionAppointment.objects.filter(day=self.day).last()
        a.time = datetime.time(15, 30)
        a.full_clean()

    def test_move_to_full_day_blocked(self):
        other = make_day(self.round, date=today() + datetime.timedelta(days=8), capacity=1)
        appt(self.jobs[5], other).save()
        a = SupervisionAppointment.objects.filter(day=self.day).first()
        a.day = other
        with self.assertRaises(ValidationError):
            a.full_clean()


class OnlineOnlyTests(SupervisionTestCase):
    def setUp(self):
        self.round = make_round()
        self.day = make_day(self.round)
        self.company = make_company("Far")
        self.round.online_only_companies.add(self.company)
        self.job = make_job(make_student(), company=self.company)

    def test_onsite_rejected_for_online_only_company(self):
        with self.assertRaises(ValidationError) as cm:
            appt(self.job, self.day).full_clean()
        self.assertIn("เฉพาะออนไลน์", str(cm.exception))
        appt(self.job, self.day, mode=Mode.ONLINE).full_clean()

    def test_effective_mode_online_only(self):
        pref = SupervisionPreference.objects.create(round=self.round, job_application=self.job,
                                                    preferred_mode=PreferredMode.EITHER)
        self.assertTrue(services.is_online_only(self.round, self.job))
        self.assertEqual(services.effective_mode(pref), PreferredMode.ONLINE)


class OnePerRoundTests(SupervisionTestCase):
    def test_one_active_appointment_per_round(self):
        r = make_round()
        d1, d2 = make_day(r), make_day(r, date=today() + datetime.timedelta(days=9))
        job = make_job(make_student())
        first = appt(job, d1)
        first.save()
        with self.assertRaises(ValidationError) as cm:
            appt(job, d2).full_clean()
        self.assertIn("มีนัดในรอบนี้อยู่แล้ว", str(cm.exception))
        self.assertEqual(services.active_appointment(job, r), first)
        first.status = AppointmentStatus.CANCELLED
        first.save()
        appt(job, d2).full_clean()
        self.assertIsNone(services.active_appointment(job, r))


class PreferenceTests(SupervisionTestCase):
    def setUp(self):
        self.round = make_round()
        self.d1 = make_day(self.round)
        self.d2 = make_day(self.round, date=today() + datetime.timedelta(days=10))
        self.job = make_job(make_student())

    def test_save_preference_basic(self):
        p = services.save_preference(self.round, self.job, [self.d1, self.d2], PreferredMode.EITHER, "บ่าย")
        self.assertEqual(set(p.available_days.all()), {self.d1, self.d2})
        self.assertEqual(p.preferred_mode, PreferredMode.EITHER)

    def test_save_preference_forces_online(self):
        self.round.online_only_companies.add(self.job.company)
        p = services.save_preference(self.round, self.job, [self.d1], PreferredMode.ONSITE, "")
        self.assertEqual(p.preferred_mode, PreferredMode.ONLINE)

    def test_save_preference_rejects_closed_round(self):
        self.round.is_open = False
        self.round.save()
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [self.d1], PreferredMode.EITHER, "")

    def test_save_preference_rejects_ineligible_job(self):
        self.job.end_date = today() - datetime.timedelta(days=1)
        self.job.save()
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [self.d1], PreferredMode.EITHER, "")

    def test_save_preference_rejects_past_day(self):
        past = make_day(self.round, date=today() - datetime.timedelta(days=1))
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [past], PreferredMode.EITHER, "")

    def test_save_preference_rejects_other_round_day(self):
        other_day = make_day(make_round(open=False, name="old"))
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [other_day], PreferredMode.EITHER, "")

    def test_save_preference_rejects_empty_days(self):
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [], PreferredMode.EITHER, "")

    def test_save_preference_rejects_when_appointment_exists(self):
        appt(self.job, self.d1).save()
        with self.assertRaises(ValidationError):
            services.save_preference(self.round, self.job, [self.d2], PreferredMode.EITHER, "")

    def test_save_preference_updates_existing(self):
        services.save_preference(self.round, self.job, [self.d1], PreferredMode.EITHER, "")
        services.save_preference(self.round, self.job, [self.d2], PreferredMode.ONLINE, "x")
        prefs = SupervisionPreference.objects.filter(round=self.round, job_application=self.job)
        self.assertEqual(prefs.count(), 1)
        self.assertEqual(list(prefs[0].available_days.all()), [self.d2])
        self.assertEqual(prefs[0].preferred_mode, PreferredMode.ONLINE)


class ResultTests(SupervisionTestCase):
    def test_record_result_sets_done(self):
        a = appt(make_job(make_student()), make_day(make_round()))
        a.save()
        services.record_result(a, "ดีมาก")
        a.refresh_from_db()
        self.assertEqual(a.status, AppointmentStatus.DONE)
        self.assertEqual(a.result_comment, "ดีมาก")
        self.assertIsNotNone(a.supervised_at)

    def test_record_result_rejects_cancelled(self):
        a = appt(make_job(make_student()), make_day(make_round()), status=AppointmentStatus.CANCELLED)
        a.save()
        with self.assertRaises(ValidationError):
            services.record_result(a, "x")
