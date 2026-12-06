"""Weekly reports: send only finished weeks, teacher comments, reject + resubmit."""
import datetime

from django.urls import reverse
from django.utils import timezone

from coopstack.models import WeeklyReport
from coopstack.weekly import can_send, next_week, week_open_date
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_job, make_student, make_teacher


def add_report(job, week, status="PENDING", comment="", summary=None):
    return WeeklyReport.objects.create(job_application=job, week_number=week, status=status,
                                       teacher_comment=comment, work_summary=summary or f"งานสัปดาห์ {week}")


class WeekRuleTests(SupervisionTestCase):
    def setUp(self):
        self.job = make_job(make_student(), start=datetime.date(2026, 1, 5), end=datetime.date(2026, 5, 1))

    def test_open_date(self):
        self.assertEqual(week_open_date(self.job, 1), datetime.date(2026, 1, 12))
        self.assertEqual(week_open_date(self.job, 3), datetime.date(2026, 1, 26))

    def test_open_on_boundary_day(self):
        self.assertTrue(can_send(self.job, 1, datetime.date(2026, 1, 12)))
        self.assertFalse(can_send(self.job, 1, datetime.date(2026, 1, 11)))

    def test_next_week_counts_rejected(self):
        add_report(self.job, 1, "ACKNOWLEDGED")
        add_report(self.job, 2, "REJECTED")
        self.assertEqual(next_week(self.job), 3)

    def test_only_next_week(self):
        later = datetime.date(2026, 6, 1)
        self.assertFalse(can_send(self.job, 2, later))
        self.assertTrue(can_send(self.job, 1, later))

    def test_after_last_week_none(self):
        for w in range(1, 17):
            add_report(self.job, w)
        self.assertIsNone(next_week(self.job))
        self.assertFalse(can_send(self.job, 17, datetime.date(2027, 1, 1)))
