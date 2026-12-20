from datetime import date
from decimal import Decimal as D

from reporting import occupancy as occ
from stubs.models import Booking, Unavailability
from .base import DatasetCase

ON = date(2026, 10, 15)
TODAY = date(2026, 10, 15)


class T72Snapshot(DatasetCase):
    """T7.2: rate = occupied / usable, verified against hand-computed seed figures."""

    def test_overall_counts(self):
        s = occ.snapshot(ON, today=TODAY)
        self.assertEqual((s["total"], s["unavailable"], s["usable"]), (6, 1, 5))
        self.assertEqual((s["occupied"], s["reserved"], s["available"]), (2, 1, 2))
        self.assertEqual(s["rate"], D("40.0"))                       # 2 / 5
        self.assertEqual(s["occupied"] + s["reserved"] + s["available"], s["usable"])

    def test_by_residence(self):
        rows = {r["label"]: r for r in occ.snapshot_by(ON, "residence", today=TODAY)}
        self.assertEqual((rows["Camden Court"]["usable"], rows["Camden Court"]["occupied"], rows["Camden Court"]["rate"]), (3, 1, D("33.3")))
        self.assertEqual((rows["Greenwich House"]["usable"], rows["Greenwich House"]["rate"]), (2, D("50.0")))

    def test_by_type_and_borough(self):
        t = {r["label"]: r for r in occ.snapshot_by(ON, "type", today=TODAY)}
        self.assertEqual((t["Single room"]["rate"], t["Studio"]["rate"], t["Studio"]["usable"]), (D("66.7"), D("0.0"), 2))
        b = {r["label"]: r["rate"] for r in occ.snapshot_by(ON, "borough", today=TODAY)}
        self.assertEqual(b, {"Camden": D("33.3"), "Greenwich": D("50.0")})

    def test_filters(self):
        f = occ.Filters(residence_id=self.d["r1"].pk)
        self.assertEqual(occ.snapshot(ON, f, today=TODAY)["total"], 4)
        f = occ.Filters(borough_id=self.d["greenwich"].pk, unit_type_id=self.d["single"].pk)
        s = occ.snapshot(ON, f, today=TODAY)
        self.assertEqual((s["total"], s["occupied"], s["rate"]), (1, 1, D("100.0")))
        self.assertEqual(occ.snapshot(ON, occ.Filters(residence_id=999), today=TODAY)["rate"], D("0.0"))   # no division by zero

    def test_scope_to_allowed_residences(self):
        s = occ.snapshot(ON, allowed_residences=[self.d["r2"].pk], today=TODAY)
        self.assertEqual(s["total"], 2)

    def test_blocked_unit_is_not_usable_even_if_booked(self):
        Booking.objects.create(unit=self.d["u"][3], student=self.d["s"]["Eve"], start_date=date(2026, 10, 1), end_date=date(2026, 12, 1))
        s = occ.snapshot(ON, today=TODAY)
        self.assertEqual((s["usable"], s["occupied"]), (5, 2))       # unavailability wins (R2/R3)

    def test_unavailability_boundaries_inclusive(self):
        for day, usable in [(date(2026, 10, 9), 6), (date(2026, 10, 10), 5), (date(2026, 10, 20), 5), (date(2026, 10, 21), 6)]:
            self.assertEqual(occ.snapshot(day, today=TODAY)["usable"], usable, day)

    def test_cancelled_booking_and_expired_offer_ignored(self):
        from stubs.models import Offer
        Offer.objects.update(expires_at=date(2026, 1, 1))              # offer lapsed
        s = occ.snapshot(ON, today=TODAY)
        self.assertEqual((s["reserved"], s["available"]), (0, 3))      # U2 is available again; cancelled U6 stays available

    def test_empty_portfolio(self):
        from stubs.models import Application, ApplicationChoice, Offer
        Booking.objects.all().delete(); Unavailability.objects.all().delete(); Offer.objects.all().delete()
        s = occ.snapshot(ON, today=TODAY)
        self.assertEqual((s["occupied"], s["rate"], s["available"]), (0, D("0.0"), 6))


class MonthlySeries(DatasetCase):
    def test_room_day_rates(self):
        s = occ.monthly_series(date(2026, 9, 10), date(2026, 10, 3))   # any day inside the first/last month
        self.assertEqual(s["labels"], ["2026-09", "2026-10"])
        self.assertEqual(s["usable_days"], [180, 175])                  # 6x30 ; 6x31 - 11 blocked days
        self.assertEqual(s["occupied_days"], [45, 62])                  # 30+15 ; 31+31
        self.assertEqual(s["overall"], [D("25.0"), D("35.4")])

    def test_grouped_series(self):
        s = occ.monthly_series(date(2026, 9, 1), date(2026, 10, 1), "residence")
        self.assertEqual(s["groups"]["Camden Court"], [D("25.0"), D("27.4")])      # 30/120 ; 31/(4x31-11)=31/113
        self.assertEqual(s["groups"]["Greenwich House"], [D("25.0"), D("50.0")])   # 15/60 ; 31/62

    def test_demand_periods(self):
        s = occ.monthly_series(date(2026, 9, 1), date(2026, 10, 1))
        p = occ.demand_periods(s["labels"], s["overall"], high=D("35"), low=D("30"))
        self.assertEqual(p, {"high": ["2026-10"], "low": ["2026-09"]})

    def test_months_without_bookings_are_zero_not_errors(self):
        s = occ.monthly_series(date(2025, 1, 1), date(2025, 2, 1))
        self.assertEqual(s["overall"], [D("0.0"), D("0.0")])

    def test_reversed_range_is_empty(self):
        self.assertEqual(occ.monthly_series(date(2026, 10, 1), date(2026, 9, 1))["labels"], [])

    def test_chart_shape(self):
        s = occ.monthly_series(date(2026, 9, 1), date(2026, 10, 1), "type")
        c = occ.occupancy_chart(s)
        self.assertEqual(c["labels"], ["2026-09", "2026-10"])
        self.assertEqual({d["label"] for d in c["datasets"]}, {"Single room", "Studio"})
