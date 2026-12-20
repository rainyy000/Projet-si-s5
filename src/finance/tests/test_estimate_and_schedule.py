from datetime import date
from decimal import Decimal as D

from django.core.exceptions import ValidationError

from finance import services as svc
from finance.models import ScheduleLine
from .base import FinanceTestCase


class T03EstimateCost(FinanceTestCase):
    """T03 / R7: cost = rate x billable periods, unit explicit."""

    def test_weekly_full_periods(self):
        r = svc.estimate_cost(D("200"), "weekly", date(2026, 9, 1), date(2026, 9, 28))
        self.assertEqual((r["unit"], r["full_periods"], r["total"]), ("weekly", 4, D("800.00")))

    def test_weekly_with_partial_last_week(self):
        r = svc.estimate_cost(D("200"), "weekly", date(2026, 9, 1), date(2026, 9, 10))  # 7 + 3 days
        self.assertEqual(r["total"], D("285.71"))      # 200 + 200*3/7

    def test_monthly_full_periods(self):
        r = svc.estimate_cost(D("900"), "monthly", date(2026, 9, 1), date(2027, 6, 30))
        self.assertEqual((r["full_periods"], r["total"]), (10, D("9000.00")))

    def test_monthly_partial_month(self):
        r = svc.estimate_cost(D("900"), "monthly", date(2026, 9, 1), date(2026, 9, 15))
        self.assertEqual(r["total"], D("450.00"))      # 15/30

    def test_month_end_start_does_not_drift(self):
        periods = list(svc.split_periods(date(2026, 1, 31), date(2026, 4, 30), "monthly"))
        self.assertEqual([p[0] for p in periods[:3]], [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)])
        self.assertEqual(periods[-1][1], date(2026, 4, 30))   # known edge: 1-day stub on 30 Apr (see docs)

    def test_unknown_unit_and_bad_dates(self):
        with self.assertRaises(ValidationError):
            svc.estimate_cost(D("1"), "daily", date(2026, 1, 1), date(2026, 1, 2))
        with self.assertRaises(ValidationError):
            svc.estimate_cost(D("1"), "weekly", date(2026, 2, 1), date(2026, 1, 1))


class ScheduleAndInvoices(FinanceTestCase):
    def test_schedule_total_equals_estimate(self):
        ag = self.agreement(start=date(2026, 9, 1), end=date(2027, 1, 20), rent="900")
        lines = svc.generate_schedule(ag)
        est = svc.estimate_cost(D("900"), "monthly", ag.start_date, ag.end_date)
        self.assertEqual(sum(l.line_amount for l in lines), est["total"])
        self.assertEqual(lines[0].due_date, lines[0].period_start)

    def test_schedule_not_generated_twice(self):
        ag = self.agreement()
        svc.generate_schedule(ag)
        with self.assertRaises(ValidationError):
            svc.generate_schedule(ag)

    def test_invoice_total_is_sum_of_lines_and_separate_items_flagged(self):
        ag = self.agreement(start=date(2026, 9, 1), end=date(2026, 9, 30))
        inv = svc.generate_invoice(svc.generate_schedule(ag)[0],
                                   extra_items=[("Laundry card", D("5.50"), True)])
        self.assertEqual(inv.total_amount, D("905.50"))
        self.assertEqual(inv.lines.count(), 2)
        self.assertTrue(inv.lines.get(line_label="Laundry card").charged_separately)
        self.assertTrue(inv.invoice_number.startswith("INV-"))
        self.assertEqual(inv.student, self.student)

    def test_one_invoice_per_line(self):
        ag = self.agreement()
        line = svc.generate_schedule(ag)[0]
        svc.generate_invoice(line)
        with self.assertRaises(ValidationError):
            svc.generate_invoice(ScheduleLine.objects.get(pk=line.pk))

    def test_generate_all_invoices(self):
        ag = self.agreement()
        svc.generate_schedule(ag)
        self.assertEqual(len(svc.generate_all_invoices(ag)), 10)
        self.assertEqual(svc.generate_all_invoices(ag), [])
