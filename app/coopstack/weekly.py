"""Which weekly report a student may send, and from when.

Week N of a job runs start_date + 7(N-1) .. start_date + 7N - 1 and can be sent from start_date + 7N.
Weeks are sent in order (the first week without a report); a rejected report keeps its week (it is fixed in place, not sent again).
"""
import datetime

from django.utils import timezone

from .constants import REQUIRED_WEEKS


def week_open_date(job, week):
    return job.start_date + datetime.timedelta(days=7 * week)


def next_week(job):
    """First week (1..REQUIRED_WEEKS) with no report yet, or None. Fills gaps left by old data or deletions."""
    sent = set(job.reports.values_list('week_number', flat=True))
    return next((w for w in range(1, REQUIRED_WEEKS + 1) if w not in sent), None)


def can_send(job, week, today=None):
    today = today or timezone.localdate()
    return week is not None and week == next_week(job) and today >= week_open_date(job, week)
