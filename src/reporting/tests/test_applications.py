from datetime import date
from decimal import Decimal as D

from reporting import applications as ap
from .base import DatasetCase

OCT = (date(2026, 10, 1), date(2026, 10, 31))


class T73Applications(DatasetCase):
    """T7.3: the figures match the database."""

    def test_status_counts(self):
        c = ap.status_counts(*OCT)
        self.assertEqual(c["received"], 5)
        self.assertEqual((c["accepted"], c["rejected"], c["wait_listed"], c["incomplete"], c["withdrawn"], c["under_review"]),
                         (1, 1, 1, 1, 1, 0))
        self.assertEqual(sum(c[s] for s in ap.STATUS_ORDER), c["received"])

    def test_period_boundaries(self):
        self.assertEqual(ap.status_counts(date(2026, 10, 2), date(2026, 10, 2))["received"], 1)   # inclusive
        self.assertEqual(ap.status_counts(date(2026, 11, 1), date(2026, 11, 30))["received"], 1)
        self.assertEqual(ap.status_counts(date(2025, 1, 1), date(2025, 12, 31))["received"], 0)

    def test_conversion_rate(self):
        c = ap.conversion(*OCT)
        self.assertEqual((c["complete"], c["converted"], c["rate"]), (4, 1, D("25.0")))   # Amy converted; Dan incomplete excluded

    def test_conversion_with_nothing_complete(self):
        self.assertEqual(ap.conversion(date(2025, 1, 1), date(2025, 1, 2)), {"complete": 0, "converted": 0, "rate": D("0.0")})

    def test_cancelled_booking_does_not_convert(self):
        from stubs.models import Booking
        Booking.objects.update(status="cancelled")
        self.assertEqual(ap.conversion(*OCT)["converted"], 0)

    def test_distribution_primary_choice(self):
        self.assertEqual(ap.distribution("borough", *OCT), [("Greenwich", 2), ("Not specified", 2), ("Camden", 1)])
        self.assertEqual(ap.distribution("residence", *OCT), [("Not specified", 3), ("Camden Court", 1), ("Greenwich House", 1)])
        self.assertEqual(ap.distribution("type", *OCT), [("Not specified", 2), ("Single room", 2), ("Studio", 1)])

    def test_distribution_every_choice(self):
        self.assertEqual(ap.distribution("borough", *OCT, rank=None), [("Greenwich", 3), ("Not specified", 2), ("Camden", 1)])

    def test_distribution_totals_equal_received_for_primary_choice(self):
        for dim in ("borough", "residence", "type"):
            self.assertEqual(sum(n for _, n in ap.distribution(dim, *OCT)), 5, dim)

    def test_filters(self):
        g = ap.AppFilters(borough_id=self.d["greenwich"].pk)       # via choice borough OR the choice's residence
        self.assertEqual(ap.status_counts(*OCT, g)["received"], 3)
        self.assertEqual(ap.status_counts(*OCT, ap.AppFilters(unit_type_id=self.d["single"].pk))["received"], 2)
        self.assertEqual(ap.status_counts(*OCT, ap.AppFilters(residence_id=self.d["r1"].pk))["received"], 1)
        both = ap.AppFilters(borough_id=self.d["greenwich"].pk, unit_type_id=self.d["studio"].pk)
        self.assertEqual(ap.status_counts(*OCT, both)["received"], 1)

    def test_filter_does_not_double_count_multi_choice_applications(self):
        # Amy has two choices that both relate to some borough; she must still count once
        g = ap.AppFilters(borough_id=self.d["camden"].pk)
        self.assertEqual(ap.status_counts(*OCT, g)["received"], 1)

    def test_monthly(self):
        self.assertEqual(ap.monthly_received(date(2026, 10, 1), date(2026, 11, 30)), [("2026-10", 5, 1), ("2026-11", 1, 0)])
