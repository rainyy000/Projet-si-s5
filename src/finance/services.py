"""Business logic of Role C. Views/forms must call these functions, never touch the
tables directly, so that rules R7-R12 are enforced server-side in ONE place."""
import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from . import audit
from .adapters import agreement_terms
from .models import (Allocation, Deposit, DepositDeduction, DepositRefund, Invoice, InvoiceLine,
                     Payment, PaymentReversal, Receipt, ScheduleLine, ZERO)

CENT = Decimal("0.01")
WEEKLY, MONTHLY = "weekly", "monthly"


def money(x) -> Decimal:
    """The single rounding rule of the module: 2 decimals, half-up."""
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


# =============================================================== R7 cost / periods
def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def split_periods(start: date, end: date, unit: str):
    """Yields (period_start, period_end, fraction) covering [start, end] inclusive.
    fraction = 1 for a full period, < 1 for a shorter last period (pro-rata by days)."""
    if end < start:
        raise ValidationError("End date is before start date.")
    if unit not in (WEEKLY, MONTHLY):
        raise ValidationError(f"Unknown billing unit: {unit!r}")
    k, cur = 0, start
    while cur <= end:
        nxt = cur + timedelta(days=7) if unit == WEEKLY else add_months(start, k + 1)
        full_end = nxt - timedelta(days=1)
        p_end = min(full_end, end)
        full_len = (nxt - cur).days
        frac = Decimal(1) if p_end == full_end else Decimal((p_end - cur).days + 1) / Decimal(full_len)
        yield cur, p_end, frac
        cur, k = nxt, k + 1


def estimate_cost(rate: Decimal, unit: str, start: date, end: date) -> dict:
    """R7: estimated cost = rate per period x number of billable periods, unit explicit."""
    periods = list(split_periods(start, end, unit))
    total = sum((money(Decimal(rate) * f) for _, _, f in periods), ZERO)
    billable = sum((f for _, _, f in periods), Decimal(0))
    return {"unit": unit, "rate": money(rate), "billable_periods": billable.quantize(Decimal("0.01")),
            "full_periods": sum(1 for *_, f in periods if f == 1), "total": money(total)}


# =============================================================== schedule + invoices
@transaction.atomic
def generate_schedule(agreement, user=None):
    t = agreement_terms(agreement)
    if ScheduleLine.objects.filter(agreement=agreement).exists():
        raise ValidationError("A schedule already exists for this agreement.")
    lines = [ScheduleLine(agreement=agreement, period_start=s, period_end=e, due_date=s,
                          line_amount=money(t.rent_amount * f))
             for s, e, f in split_periods(t.start_date, t.end_date, t.billing_frequency)]
    ScheduleLine.objects.bulk_create(lines)
    audit.log("schedule.generated", agreement, user, f"{len(lines)} lines")
    return list(ScheduleLine.objects.filter(agreement=agreement))


@transaction.atomic
def generate_invoice(line: ScheduleLine, extra_items=(), user=None, issued_at=None) -> Invoice:
    """One invoice per schedule line. extra_items: iterable of (label, amount, charged_separately)."""
    if hasattr(line, "invoice"):
        raise ValidationError("This schedule line is already invoiced.")
    t = agreement_terms(line.agreement)
    inv = Invoice.objects.create(
        invoice_number=f"TMP-{uuid4().hex[:20]}", schedule_line=line, student=t.student,
        issued_at=issued_at or timezone.localdate(), due_date=line.due_date, total_amount=ZERO)
    InvoiceLine.objects.create(invoice=inv, line_amount=line.line_amount, charged_separately=False,
                               line_label=f"Rent {t.unit_label} {line.period_start:%d %b %Y} – {line.period_end:%d %b %Y}")
    for label, amount, separate in extra_items:
        if money(amount) <= 0:
            raise ValidationError("Invoice item amounts must be positive.")
        InvoiceLine.objects.create(invoice=inv, line_label=label, line_amount=money(amount), charged_separately=separate)
    inv.total_amount = inv.lines.aggregate(s=Sum("line_amount"))["s"]   # total == sum(lines)
    inv.invoice_number = f"INV-{inv.pk:06d}"
    inv.save(update_fields=["total_amount", "invoice_number"])
    refresh_invoice_status(inv)
    audit.log("invoice.created", inv, user)
    return inv


def generate_all_invoices(agreement, user=None, issued_at=None):
    return [generate_invoice(l, user=user, issued_at=issued_at)
            for l in agreement.schedule_lines.filter(invoice__isnull=True)]


# =============================================================== R8 balances
def effective_allocated(invoice: Invoice) -> Decimal:
    return (invoice.allocations.filter(payment__reversal__isnull=True)
            .aggregate(s=Sum("allocated_amount"))["s"] or ZERO)


def invoice_balance(invoice: Invoice) -> Decimal:
    return invoice.total_amount - effective_allocated(invoice)


def student_balance(student) -> Decimal:
    """Total still owed by a student across all invoices (R8)."""
    return sum((i.balance for i in Invoice.objects.filter(student=student).with_balance()), ZERO)


def payment_allocated(payment: Payment) -> Decimal:
    return payment.allocations.aggregate(s=Sum("allocated_amount"))["s"] or ZERO


def payment_unallocated(payment: Payment) -> Decimal:
    """Credit left on a payment (0 if reversed)."""
    return ZERO if payment.is_reversed else payment.amount - payment_allocated(payment)


def invoice_is_overdue(invoice: Invoice, today=None) -> bool:
    return invoice_balance(invoice) > 0 and invoice.due_date < (today or timezone.localdate())


def refresh_invoice_status(invoice: Invoice, today=None) -> str:
    today = today or timezone.localdate()
    paid, total = effective_allocated(invoice), invoice.total_amount
    if paid >= total:
        status = Invoice.PAID
    elif paid > 0:
        status = Invoice.PARTIAL          # may also be late: see invoice_is_overdue()
    elif invoice.due_date < today:
        status = Invoice.OVERDUE
    else:
        status = Invoice.UPCOMING
    if invoice.invoice_status != status:
        invoice.invoice_status = status
        invoice.save(update_fields=["invoice_status"])
    return status


def refresh_all_statuses(today=None):
    for inv in Invoice.objects.exclude(invoice_status=Invoice.PAID):
        refresh_invoice_status(inv, today)


# =============================================================== R9 allocation
@transaction.atomic
def allocate(payment_id, invoice_id, amount, user=None) -> Allocation:
    amount = money(amount)
    p = Payment.objects.select_for_update().get(pk=payment_id)
    inv = Invoice.objects.select_for_update().get(pk=invoice_id)
    if p.is_reversed:
        raise ValidationError("This payment has been reversed.")
    if amount <= 0:
        raise ValidationError("Allocated amount must be positive.")
    if p.student_id != inv.student_id:
        raise ValidationError("A payment can only be allocated to its payer's own invoices.")
    if payment_allocated(p) + amount > p.amount:
        raise ValidationError("Allocations would exceed the payment amount.")
    if effective_allocated(inv) + amount > inv.total_amount:
        raise ValidationError("Allocations would exceed the invoice amount.")
    a = Allocation.objects.create(payment=p, invoice=inv, allocated_amount=amount)
    refresh_invoice_status(inv)
    audit.log("payment.allocated", p, user, f"{amount} -> {inv.invoice_number}")
    return a


# =============================================================== R10 payments
def _next_receipt_number(payment):
    return f"RCT-{payment.pk:06d}"


@transaction.atomic
def record_payment(student, amount, payment_date, method, reference="", recorded_by=None, allocations=()):
    """Creates payment + receipt (+ optional allocations [(invoice, amount), ...]) atomically."""
    amount = money(amount)
    if amount <= 0:
        raise ValidationError("Payment amount must be positive.")
    p = Payment.objects.create(student=student, payment_date=payment_date, amount=amount,
                               payment_method=method, reference=reference, recorded_by=recorded_by)
    Receipt.objects.create(payment=p, receipt_number=f"TMP-{uuid4().hex[:20]}")
    p.receipt.receipt_number = _next_receipt_number(p)
    p.receipt.save(update_fields=["receipt_number"])
    for invoice, amt in allocations:
        allocate(p.pk, invoice.pk, amt, recorded_by)
    audit.log("payment.recorded", p, recorded_by, f"{amount} {method} ref={reference}")
    return p


@transaction.atomic
def reverse_payment(payment: Payment, reason: str, user=None) -> PaymentReversal:
    """Cancels a payment WITHOUT deleting anything; balances are recomputed (R10)."""
    p = Payment.objects.select_for_update().get(pk=payment.pk)
    if not reason or not reason.strip():
        raise ValidationError("A reason is required to reverse a payment.")
    if p.is_reversed:
        raise ValidationError("This payment is already reversed.")
    rev = PaymentReversal.objects.create(payment=p, reversal_reason=reason.strip(), reversed_by=user)
    for inv in Invoice.objects.filter(allocations__payment=p).distinct():
        refresh_invoice_status(inv)
    audit.log("payment.reversed", p, user, reason)
    return rev


# =============================================================== R11/R12 deposit
@transaction.atomic
def open_deposit(agreement, received_at=None, user=None) -> Deposit:
    """Deposit ledger entry for an agreement. Never creates a Payment (R11)."""
    amount = agreement_terms(agreement).deposit_amount
    if not amount or amount <= 0:
        raise ValidationError("This agreement has no security deposit.")
    d = Deposit.objects.create(agreement=agreement, deposit_amount=money(amount),
                               received_at=received_at,
                               deposit_status=Deposit.HELD if received_at else Deposit.PENDING)
    audit.log("deposit.opened", d, user)
    return d


@transaction.atomic
def mark_deposit_received(deposit: Deposit, received_at: date, user=None):
    if deposit.deposit_status != Deposit.PENDING:
        raise ValidationError("Deposit is not awaiting receipt.")
    deposit.received_at, deposit.deposit_status = received_at, Deposit.HELD
    deposit.save(update_fields=["received_at", "deposit_status"])
    audit.log("deposit.received", deposit, user)


def deductions_total(deposit: Deposit) -> Decimal:
    return deposit.deductions.aggregate(s=Sum("deduction_amount"))["s"] or ZERO


@transaction.atomic
def add_deduction(deposit: Deposit, amount, reason, inspection_item=None, user=None) -> DepositDeduction:
    d = Deposit.objects.select_for_update().get(pk=deposit.pk)
    amount = money(amount)
    if d.deposit_status != Deposit.HELD:
        raise ValidationError("Deductions can only be added to a held deposit.")
    if amount <= 0 or not reason.strip():
        raise ValidationError("A positive amount and a reason are required.")
    if inspection_item is not None and amount > inspection_item.damage_cost:
        raise ValidationError("Deduction exceeds the recorded damage cost of the inspection item.")
    if deductions_total(d) + amount > d.deposit_amount:
        raise ValidationError("Total deductions would exceed the deposit.")
    ded = DepositDeduction.objects.create(deposit=d, deduction_amount=amount, deduction_reason=reason,
                                          inspection_item=inspection_item)
    audit.log("deposit.deduction", d, user, f"{amount}: {reason}")
    return ded


def suggested_refund(deposit: Deposit) -> Decimal:
    return deposit.deposit_amount - deductions_total(deposit)


def outstanding_for_agreement(agreement) -> Decimal:
    """Rent still owed on an agreement: a candidate 'outstanding amount' deduction (informational)."""
    return sum((i.balance for i in Invoice.objects.filter(schedule_line__agreement=agreement).with_balance()), ZERO)


@transaction.atomic
def close_deposit(deposit: Deposit, refund_amount, refund_date: date, user=None) -> DepositRefund:
    """R12: deposit == justified deductions + amount actually refunded."""
    d = Deposit.objects.select_for_update().get(pk=deposit.pk)
    refund_amount = money(refund_amount)
    if d.deposit_status != Deposit.HELD:
        raise ValidationError("Only a held deposit can be closed.")
    if refund_amount < 0:
        raise ValidationError("Refund cannot be negative.")
    if deductions_total(d) + refund_amount != d.deposit_amount:
        raise ValidationError(f"Refund + deductions must equal the deposit ({d.deposit_amount}).")
    r = DepositRefund.objects.create(deposit=d, refund_amount=refund_amount, refund_date=refund_date, decided_by=user)
    d.deposit_status = Deposit.CLOSED
    d.save(update_fields=["deposit_status"])
    audit.log("deposit.closed", d, user, f"refund={refund_amount}")
    return r


# =============================================================== helpers used by the screens
def refresh_overdue(today=None) -> int:
    """Single UPDATE: unpaid invoices past their due date become 'overdue'."""
    today = today or timezone.localdate()
    return Invoice.objects.filter(invoice_status=Invoice.UPCOMING, due_date__lt=today)\
        .update(invoice_status=Invoice.OVERDUE)


@transaction.atomic
def auto_allocate(payment: Payment, user=None):
    """Spend a payment's remaining credit on the payer's open invoices, oldest due date first."""
    remaining, done = payment_unallocated(payment), []
    for inv in Invoice.objects.filter(student=payment.student).with_balance().filter(balance__gt=0).order_by("due_date", "id"):
        if remaining <= 0:
            break
        amt = min(remaining, inv.balance)
        done.append(allocate(payment.pk, inv.pk, amt, user))
        remaining -= amt
    return done
