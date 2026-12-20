from datetime import date
from decimal import Decimal as D

from finance import analytics as an, services as svc
from .base import FinanceTestCase


class Analytics(FinanceTestCase):
    def setUp(self):
        super().setUp()
        # invoices: paid 500 (Oct), partial 200/500 (Nov), unpaid 500 (Dec 1), unpaid 300 (Jan 10)
        self.i_oct = self.invoice("500", due=date(2026, 10, 1))
        self.i_nov = self.invoice("500", due=date(2026, 11, 1))
        self.i_dec = self.invoice("500", due=date(2026, 12, 1), student=self.other)
        self.i_jan = self.invoice("300", due=date(2027, 1, 10))
        self.pay("500", allocs=[(self.i_oct, D("500"))], when=date(2026, 10, 2))
        self.pay("200", allocs=[(self.i_nov, D("200"))], when=date(2026, 11, 3))
        self.today = date(2026, 12, 18)

    def test_unpaid_and_overdue(self):
        self.assertEqual(an.unpaid_invoices().count(), 3)
        self.assertEqual({i.pk for i in an.overdue_invoices(self.today)}, {self.i_nov.pk, self.i_dec.pk})

    def test_upcoming_due_dates(self):
        self.assertEqual([i.pk for i in an.upcoming_due_dates(30, self.today)], [self.i_jan.pk])

    def test_payments_received_ignores_reversed(self):
        self.assertEqual(an.payments_received(date(2026, 10, 1), date(2026, 12, 31)), D("700.00"))
        p = self.pay("50", when=date(2026, 12, 5))
        svc.reverse_payment(p, "Error")
        self.assertEqual(an.payments_received(date(2026, 10, 1), date(2026, 12, 31)), D("700.00"))

    def test_revenue_summary(self):
        r = an.revenue_summary(date(2026, 10, 1), date(2026, 12, 31))
        self.assertEqual((r["expected"], r["collected"], r["outstanding"]), (D("1500.00"), D("700.00"), D("800.00")))
        self.assertEqual(r["collection_rate"], D("46.7"))

    def test_arrears_ageing(self):
        ag = an.arrears_ageing(self.today)
        self.assertEqual(ag["1-30 days"], D("500.00"))     # Dec 1 invoice, 17 days late
        self.assertEqual(ag["31-60 days"], D("300.00"))    # Nov 1 invoice: 500-200, 47 days late
        self.assertEqual(ag["61+ days"], D("0.00"))

    def test_student_balances_sorted(self):
        bal = an.student_balances()
        self.assertEqual([(s.pk, b) for s, b in bal], [(self.other.pk, D("500.00")), (self.student.pk, D("600.00"))][::-1] if False else
                         sorted([(self.student.pk, D("600.00")), (self.other.pk, D("500.00"))], key=lambda x: -x[1]))

    def test_residence_filter(self):
        self.assertEqual(an.unpaid_invoices(residence_id=self.residence.pk).count(), 3)
        self.assertEqual(an.unpaid_invoices(residence_id=999).count(), 0)

    def test_chartjs_shape_and_dashboard(self):
        c = an.monthly_revenue(date(2026, 10, 1), date(2027, 1, 31))
        self.assertEqual(c["labels"], ["2026-10", "2026-11", "2026-12", "2027-01"])
        self.assertEqual(c["datasets"][1]["data"], [500.0, 200.0, 0.0, 0.0])
        d = an.finance_dashboard(self.today)
        self.assertEqual((d["unpaid_count"], d["overdue_count"]), (3, 2))


class SeedSmoke(FinanceTestCase):
    def test_seed_scenario_numbers(self):
        from finance.seed import seed_finance
        ag, _ = seed_finance(date(2026, 12, 18))
        from stubs.models import Student
        amy = Student.objects.get(email="amy@example.uk")
        # 10 x 900 = 9000 due; 900 + 400 effective paid (reversed 900 ignored)
        self.assertEqual(svc.student_balance(amy), D("7700.00"))
        self.assertEqual(svc.suggested_refund(ag.deposit), D("1050.00"))
        svc.close_deposit(ag.deposit, D("1050"), date(2027, 7, 5))
