import datetime

from django.db.models import Q
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import timezone

from coopstack import listing
from coopstack.models import TrainingRecord
from supervision.tests.base import SupervisionTestCase
from supervision.tests.factories import make_student

TABS = [
    listing.Tab("pending", "รอตรวจ", lambda qs: qs.filter(status="PENDING"), ("date", "pk")),
    listing.Tab("approved", "ผ่าน", lambda qs: qs.filter(status="APPROVED"), ("-date", "-pk")),
    listing.Tab("all", "ทั้งหมด", lambda qs: qs, ("-date", "-pk")),
]


def build(params="", qs=None, tabs=TABS):
    return listing.build_list(QueryDict(params), qs if qs is not None else TrainingRecord.objects.all(), tabs,
                              "/teacher/verify-training/", "#training-list")


class ListingTests(SupervisionTestCase):
    def setUp(self):
        self.student = make_student()

    def rec(self, status="PENDING", days_ago=0, topic="t"):
        return TrainingRecord.objects.create(student=self.student, topic=topic, hours=3, proof_file="x.pdf",
                                             status=status, date=timezone.localdate() - datetime.timedelta(days=days_ago))

    def test_default_tab_and_per_page(self):
        for i in range(30):
            self.rec(days_ago=i)
        ctx = build()
        self.assertEqual((ctx["status"], ctx["per_page"], len(ctx["rows"])), ("pending", 25, 25))

    def test_invalid_values_fall_back(self):
        self.rec()
        ctx = build("status=bogus&per_page=7&page=abc")
        self.assertEqual((ctx["status"], ctx["per_page"], ctx["page_obj"].number), ("pending", 25, 1))

    def test_tab_counts_ignore_own_filter_but_respect_search(self):
        self.rec(topic="match"), self.rec(topic="match"), self.rec(topic="no")
        self.rec("APPROVED", topic="match"), self.rec("APPROVED", topic="no")
        qs = TrainingRecord.objects.filter(topic="match")
        counts = {t["key"]: t["count"] for t in build(qs=qs)["tabs"]}
        self.assertEqual(counts, {"pending": 2, "approved": 1, "all": 3})

    def test_order_per_tab(self):
        old, new = self.rec(days_ago=10), self.rec(days_ago=1)
        self.assertEqual(list(build()["rows"]), [old, new])
        self.assertEqual(list(build("status=all")["rows"]), [new, old])

    def test_page_out_of_range_clamps_to_last(self):
        for i in range(30):
            self.rec(days_ago=i)
        self.assertEqual(build("page=99")["page_obj"].number, 2)

    def test_querystrings(self):
        ctx = build("q=abc&status=approved&per_page=50&page=2")
        qs = QueryDict(ctx["querystring"])
        self.assertEqual((qs["q"], qs["status"], qs["per_page"]), ("abc", "approved", "50"))
        self.assertNotIn("page", qs)
        tq = QueryDict(ctx["tab_querystring"])
        self.assertNotIn("status", tq)
        self.assertNotIn("page", tq)
        self.assertEqual(tq["q"], "abc")

    def test_no_tabs(self):
        self.rec(), self.rec("APPROVED")
        ctx = build(tabs=None)
        self.assertEqual((ctx["tabs"], ctx["status"], len(ctx["rows"])), ([], "", 2))

    def test_list_params_post_overrides_get(self):
        req = RequestFactory().post("/x/", {"status": "approved", "page": "2", "get_hours": "3"})
        params = listing.list_params(req)
        self.assertEqual((params.get("status"), params.get("page")), ("approved", "2"))
        self.assertNotIn("get_hours", params)

    def test_partials_render(self):
        self.rec()
        ctx = build("q=x")
        state = render_to_string("partials/list/state.html", ctx)
        self.assertIn('id="list-state"', state)
        self.assertIn('name="status" value="pending"', state)
        tabs = render_to_string("partials/list/tabs.html", ctx)
        self.assertEqual(tabs.count('aria-selected="true"'), 1)
        self.assertIn("/teacher/verify-training/?status=approved", tabs)
        self.assertIn('name="per_page"', render_to_string("partials/list/per_page.html", ctx))
        render_to_string("partials/list/pagination.html", ctx)
