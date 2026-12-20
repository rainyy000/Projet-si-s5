from datetime import date
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.db import models

from stubs.models import InspectionItem
from finance import services as svc
from finance.models import Deposit, Invoice, Payment
from .base import FinanceTestCase


class T06Deposit(FinanceTestCase):
    """T06 / R11-R12."""

    def held(self, amount="800.00"):
        ag = self.agreement(deposit=amount)
        return svc.open_deposit(ag, received_at=date(2026, 8, 20)), ag

    def test_refund_plus_deductions_equals_deposit(self):
        d, ag = self.held()
        svc.add_deduction(d, D("150"), "Broken chair")
        svc.add_deduction(d, D("50"), "Cleaning")
        r = svc.close_deposit(d, D("600"), date(2027, 7, 5), self.user)
        self.assertEqual(r.refund_amount, D("600.00"))
        d.refresh_from_db()
        self.assertEqual(d.deposit_status, Deposit.CLOSED)

    def test_wrong_refund_rejected(self):
        d, _ = self.held()
        svc.add_deduction(d, D("150"), "Broken chair")
        svc.add_deduction(d, D("50"), "Cleaning")
        with self.assertRaises(ValidationError):
            svc.close_deposit(d, D("650"), date(2027, 7, 5))
        with self.assertRaises(ValidationError):
            svc.close_deposit(d, D("500"), date(2027, 7, 5))
        d.refresh_from_db()
        self.assertEqual(d.deposit_status, Deposit.HELD)

    def test_deductions_cannot_exceed_deposit(self):
        d, _ = self.held()
        svc.add_deduction(d, D("700"), "Major damage")
        with self.assertRaises(ValidationError):
            svc.add_deduction(d, D("101"), "More")

    def test_full_refund_and_full_deduction(self):
        d, _ = self.held()
        svc.close_deposit(d, D("800"), date(2027, 7, 5))
        d2, _ = self.held()   # new agreement
        svc.add_deduction(d2, D("800"), "Arrears")
        self.assertEqual(svc.close_deposit(d2, D("0"), date(2027, 7, 5)).refund_amount, D("0.00"))

    def test_deduction_capped_by_inspection_damage_cost(self):
        d, ag = self.held()
        item = InspectionItem.objects.create(agreement=ag, item_label="Desk", damage_cost=D("80"))
        with self.assertRaises(ValidationError):
            svc.add_deduction(d, D("90"), "Desk", inspection_item=item)
        ded = svc.add_deduction(d, D("80"), "Desk", inspection_item=item)
        self.assertEqual(ded.inspection_item, item)

    def test_closed_or_pending_deposit_is_frozen(self):
        ag = self.agreement()
        pending = svc.open_deposit(ag)
        with self.assertRaises(ValidationError):
            svc.add_deduction(pending, D("10"), "x")
        svc.mark_deposit_received(pending, date(2026, 8, 20))
        svc.close_deposit(pending, D("1200"), date(2027, 7, 5))
        with self.assertRaises(ValidationError):
            svc.add_deduction(pending, D("10"), "x")
        with self.assertRaises(ValidationError):
            svc.close_deposit(pending, D("1200"), date(2027, 7, 5))

    def test_no_deposit_agreement(self):
        with self.assertRaises(ValidationError):
            svc.open_deposit(self.agreement(deposit="0"))


class R11Separation(FinanceTestCase):
    def test_deposit_flow_never_creates_payments_or_invoices(self):
        ag = self.agreement()
        d = svc.open_deposit(ag, received_at=date(2026, 8, 20))
        svc.add_deduction(d, D("100"), "Damage")
        svc.close_deposit(d, D("1100"), date(2027, 7, 5))
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_deposit_tables_have_no_link_to_payment_or_invoice(self):
        from finance import models as m
        for model in (m.Deposit, m.DepositDeduction, m.DepositRefund):
            for f in model._meta.get_fields():
                if f.is_relation and f.concrete:
                    self.assertNotIn(f.related_model, (m.Payment, m.Invoice, m.Allocation), f"{model.__name__}.{f.name}")

    def test_deposit_not_counted_in_student_balance(self):
        ag = self.agreement()
        svc.open_deposit(ag, received_at=date(2026, 8, 20))
        self.assertEqual(svc.student_balance(self.student), D("0.00"))
