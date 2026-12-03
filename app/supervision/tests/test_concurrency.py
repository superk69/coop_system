import threading
import time
from unittest import mock

from django.db import connection
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from supervision import services
from supervision.models import Mode, SupervisionAppointment
from supervision.tests.factories import make_day, make_job, make_round, make_student, make_teacher


@override_settings(SECURE_SSL_REDIRECT=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ConcurrentBookingTests(TransactionTestCase):
    """Two simultaneous saves (e.g. a double-click) must not exceed the quota or double-book a student."""

    def _race(self, posts):
        real = services.onsite_count

        def slow_count(*a, **kw):  # widen the check-then-insert window
            n = real(*a, **kw)
            time.sleep(0.3)
            return n

        results = []

        def worker(data):
            c = Client()
            c.force_login(self.teacher)
            try:
                results.append(c.post(reverse("supervision:appointment-new"), data).status_code)
            finally:
                connection.close()

        with mock.patch("supervision.services.onsite_count", side_effect=slow_count):
            threads = [threading.Thread(target=worker, args=(d,)) for d in posts]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        return results

    def setUp(self):
        self.teacher = make_teacher()
        self.day = make_day(make_round(), capacity=1)

    def _data(self, job, t):
        return {"job_application": job.pk, "day": self.day.pk, "time": t, "mode": Mode.ONSITE, "location": "x"}

    def test_simultaneous_onsite_bookings_respect_quota(self):
        j1, j2 = make_job(make_student("660001")), make_job(make_student("660002"))
        self._race([self._data(j1, "09:00"), self._data(j2, "10:00")])
        self.assertEqual(SupervisionAppointment.objects.filter(day=self.day, mode=Mode.ONSITE).count(), 1)

    def test_double_submit_does_not_double_book_student(self):
        self.day.onsite_capacity = 4
        self.day.save()
        job = make_job(make_student("660001"))
        self._race([self._data(job, "09:00"), self._data(job, "09:00")])
        self.assertEqual(SupervisionAppointment.objects.filter(job_application=job).count(), 1)
