from datetime import date
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from finance import services as svc
from finance.models import Allocation, Invoice, Payment
from .base import FinanceTestCase


class T04Balance(FinanceTestCase):
    """T04 / R8: balance = amount due - allocated payments."""

    def test_no_payment(self):
        self.assertEqual(svc.invoice_balance(self.invoice("500")), D("500.00"))

    def test_partial_then_full(self):
        inv = self.invoice("500")
        self.pay("200", allocs=[(inv, D("200"))])
        self.assertEqual(svc.invoice_balance(inv), D("300.00"))
        self.assertEqual(Invoice.objects.get(pk=inv.pk).invoice_status, Invoice.PARTIAL)
        self.pay("300", allocs=[(inv, D("300"))])
        self.assertEqual(svc.invoice_balance(inv), D("0.00"))
        self.assertEqual(Invoice.objects.get(pk=inv.pk).invoice_status, Invoice.PAID)

    def test_one_payment_split_across_two_invoices(self):
        a, b = self.invoice("500", due=date(2026, 11, 1)), self.invoice("500", due=date(2026, 12, 1))
        self.pay("700", allocs=[(a, D("500")), (b, D("200"))])
        self.assertEqual((svc.invoice_balance(a), svc.invoice_balance(b)), (D("0.00"), D("300.00")))

    def test_reversed_payment_is_excluded(self):
        inv = self.invoice("500")
        p = self.pay("200", allocs=[(inv, D("200"))])
        svc.reverse_payment(p, "Bounced cheque", self.user)
        self.assertEqual(svc.invoice_balance(inv), D("500.00"))
        self.assertEqual(Allocation.objects.count(), 1)       # history kept (R10)
        self.assertEqual(Payment.objects.count(), 1)

    def test_annotated_balance_matches_service(self):
        inv = self.invoice("500")
        self.pay("120.50", allocs=[(inv, D("120.50"))])
        p2 = self.pay("100", allocs=[(inv, D("100"))])
        svc.reverse_payment(p2, "Error")
        annotated = Invoice.objects.with_balance().get(pk=inv.pk).balance
        self.assertEqual(annotated, svc.invoice_balance(inv))
        self.assertEqual(annotated, D("379.50"))

    def test_student_balance_sums_invoices(self):
        a, b = self.invoice("500", due=date(2026, 11, 1)), self.invoice("300", due=date(2026, 12, 1))
        self.pay("100", allocs=[(a, D("100"))])
        self.assertEqual(svc.student_balance(self.student), D("700.00"))

    def test_status_overdue_and_flag(self):
        inv = self.invoice("500", due=date(2026, 12, 1))
        today = date(2026, 12, 18)
        self.assertEqual(svc.refresh_invoice_status(inv, today), Invoice.OVERDUE)
        self.pay("100", allocs=[(inv, D("100"))])
        self.assertEqual(svc.refresh_invoice_status(inv, today), Invoice.PARTIAL)
        self.assertTrue(svc.invoice_is_overdue(inv, today))      # partially paid but late
        self.assertFalse(svc.invoice_is_overdue(inv, date(2026, 11, 30)))


class T05AllocationCaps(FinanceTestCase):
    """T05 / R9: allocations never exceed invoice or payment amounts."""

    def test_cannot_exceed_invoice(self):
        inv = self.invoice("500")
        p = self.pay("600")
        with self.assertRaises(ValidationError):
            svc.allocate(p.pk, inv.pk, D("501"))
        self.assertEqual(Allocation.objects.count(), 0)

    def test_cannot_exceed_payment(self):
        a, b = self.invoice("500", due=date(2026, 11, 1)), self.invoice("500", due=date(2026, 12, 1))
        p = self.pay("500")
        svc.allocate(p.pk, a.pk, D("300"))
        with self.assertRaises(ValidationError):
            svc.allocate(p.pk, b.pk, D("300"))
        svc.allocate(p.pk, b.pk, D("200"))                       # exactly the remainder is fine
        self.assertEqual(svc.payment_unallocated(p), D("0.00"))

    def test_zero_or_negative_rejected(self):
        inv, p = self.invoice("500"), self.pay("500")
        for bad in ("0", "-5"):
            with self.assertRaises(ValidationError):
                svc.allocate(p.pk, inv.pk, D(bad))

    def test_db_constraint_blocks_non_positive_even_bypassing_service(self):
        inv, p = self.invoice("500"), self.pay("500")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Allocation.objects.create(payment=p, invoice=inv, allocated_amount=D("0"))

    def test_reversed_payment_cannot_be_allocated(self):
        inv, p = self.invoice("500"), self.pay("500")
        svc.reverse_payment(p, "Duplicate")
        with self.assertRaises(ValidationError):
            svc.allocate(p.pk, inv.pk, D("100"))

    def test_reversal_frees_invoice_capacity(self):
        inv = self.invoice("500")
        p1 = self.pay("500", allocs=[(inv, D("500"))])
        svc.reverse_payment(p1, "Bounced")
        p2 = self.pay("500")
        svc.allocate(p2.pk, inv.pk, D("500"))                    # must not be blocked by the dead payment
        self.assertEqual(svc.invoice_balance(inv), D("0.00"))

    def test_payer_must_own_invoice(self):
        inv = self.invoice("500")
        p = self.pay("500", student=self.other)
        with self.assertRaises(ValidationError):
            svc.allocate(p.pk, inv.pk, D("100"))

    def test_atomic_failure_in_record_payment_rolls_back(self):
        inv = self.invoice("100")
        with self.assertRaises(ValidationError):
            self.pay("500", allocs=[(inv, D("100")), (inv, D("1"))])
        self.assertEqual(Payment.objects.count(), 0)


class R10PaymentsReceiptsReversals(FinanceTestCase):
    def test_every_payment_has_a_receipt(self):
        p = self.pay("50")
        self.assertTrue(p.receipt.receipt_number.startswith("RCT-"))

    def test_reversal_needs_reason_and_only_once(self):
        p = self.pay("50")
        with self.assertRaises(ValidationError):
            svc.reverse_payment(p, "  ")
        svc.reverse_payment(p, "Mistake")
        with self.assertRaises(ValidationError):
            svc.reverse_payment(Payment.objects.get(pk=p.pk), "Again")

    def test_payment_must_be_positive(self):
        with self.assertRaises(ValidationError):
            self.pay("0")
