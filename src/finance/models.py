from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce

AGREEMENT_MODEL = getattr(settings, "FINANCE_AGREEMENT_MODEL", "stubs.Agreement")
STUDENT_MODEL = getattr(settings, "FINANCE_STUDENT_MODEL", "stubs.Student")
INSPECTION_ITEM_MODEL = getattr(settings, "FINANCE_INSPECTION_ITEM_MODEL", "stubs.InspectionItem")
USER_MODEL = settings.AUTH_USER_MODEL

MONEY = dict(max_digits=10, decimal_places=2)
ZERO = Decimal("0.00")


# ---------------------------------------------------------------- schedule
class ScheduleLine(models.Model):
    """One amount due for one billing period of an agreement (CDM: SCHEDULE_LINE)."""
    agreement = models.ForeignKey(AGREEMENT_MODEL, on_delete=models.PROTECT, related_name="schedule_lines")
    period_start = models.DateField()
    period_end = models.DateField()
    due_date = models.DateField()
    line_amount = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["agreement_id", "period_start"]
        constraints = [
            models.UniqueConstraint(fields=["agreement", "period_start"], name="uniq_schedule_period"),
            models.CheckConstraint(condition=Q(line_amount__gte=0), name="schedule_amount_gte0"),
            models.CheckConstraint(condition=Q(period_end__gte=F("period_start")), name="schedule_period_valid"),
        ]

    def __str__(self):
        return f"{self.period_start}→{self.period_end}: {self.line_amount}"


# ---------------------------------------------------------------- invoices
class InvoiceQuerySet(models.QuerySet):
    def with_balance(self):
        """Annotates `effective_paid` and `balance` (R8). Reversed payments never count."""
        paid = Coalesce(
            Sum("allocations__allocated_amount", filter=Q(allocations__payment__reversal__isnull=True)),
            Value(ZERO), output_field=DecimalField(**MONEY),
        )
        return self.annotate(effective_paid=paid).annotate(
            balance=ExpressionWrapper(F("total_amount") - F("effective_paid"), output_field=DecimalField(**MONEY))
        )


class Invoice(models.Model):
    UPCOMING, PARTIAL, PAID, OVERDUE = "upcoming", "partially_paid", "paid", "overdue"
    STATUS_CHOICES = [(UPCOMING, "Upcoming"), (PARTIAL, "Partially paid"), (PAID, "Paid"), (OVERDUE, "Overdue")]

    invoice_number = models.CharField(max_length=30, unique=True)
    schedule_line = models.OneToOneField(ScheduleLine, on_delete=models.PROTECT, related_name="invoice")
    student = models.ForeignKey(STUDENT_MODEL, on_delete=models.PROTECT, related_name="invoices")
    issued_at = models.DateField()
    due_date = models.DateField()
    total_amount = models.DecimalField(**MONEY)
    invoice_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UPCOMING)

    objects = InvoiceQuerySet.as_manager()

    class Meta:
        ordering = ["-due_date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(total_amount__gte=0), name="invoice_total_gte0")]

    def __str__(self):
        return self.invoice_number


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    line_label = models.CharField(max_length=120)
    line_amount = models.DecimalField(**MONEY)
    charged_separately = models.BooleanField(default=False)


# ---------------------------------------------------------------- payments
class Payment(models.Model):
    CASH, CARD, TRANSFER, OTHER = "cash", "card", "bank_transfer", "other"
    METHOD_CHOICES = [(CASH, "Cash"), (CARD, "Card"), (TRANSFER, "Bank transfer"), (OTHER, "Other")]

    student = models.ForeignKey(STUDENT_MODEL, on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField()
    amount = models.DecimalField(**MONEY)
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    reference = models.CharField(max_length=80, blank=True)
    recorded_by = models.ForeignKey(USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_gt0")]

    @property
    def is_reversed(self):
        return hasattr(self, "reversal")


class Allocation(models.Model):
    """N:N payment <-> invoice with amount (CDM: ALLOCATES). Never deleted (R10)."""
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="allocations")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="allocations")
    allocated_amount = models.DecimalField(**MONEY)
    allocated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(allocated_amount__gt=0), name="allocation_gt0")]


class Receipt(models.Model):
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="receipt")
    receipt_number = models.CharField(max_length=30, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)


class PaymentReversal(models.Model):
    """A correction/cancellation. The payment and its allocations stay in the database (R10)."""
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="reversal")
    reversed_at = models.DateTimeField(auto_now_add=True)
    reversal_reason = models.TextField()
    reversed_by = models.ForeignKey(USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True)


# ---------------------------------------------------------------- deposit (R11)
# NOTE: no ForeignKey to Payment/Invoice anywhere below, on purpose.
class Deposit(models.Model):
    PENDING, HELD, CLOSED = "pending", "held", "closed"
    STATUS_CHOICES = [(PENDING, "Awaiting receipt"), (HELD, "Held"), (CLOSED, "Closed")]

    agreement = models.OneToOneField(AGREEMENT_MODEL, on_delete=models.PROTECT, related_name="deposit")
    deposit_amount = models.DecimalField(**MONEY)
    received_at = models.DateField(null=True, blank=True)
    deposit_status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(deposit_amount__gt=0), name="deposit_gt0")]


class DepositDeduction(models.Model):
    deposit = models.ForeignKey(Deposit, on_delete=models.PROTECT, related_name="deductions")
    inspection_item = models.ForeignKey(INSPECTION_ITEM_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    deduction_reason = models.CharField(max_length=200)
    deduction_amount = models.DecimalField(**MONEY)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(deduction_amount__gt=0), name="deduction_gt0")]


class DepositRefund(models.Model):
    deposit = models.OneToOneField(Deposit, on_delete=models.PROTECT, related_name="refund")
    refund_amount = models.DecimalField(**MONEY)
    refund_date = models.DateField()
    decided_by = models.ForeignKey(USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(refund_amount__gte=0), name="refund_gte0")]
