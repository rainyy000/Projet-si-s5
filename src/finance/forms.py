from decimal import Decimal

from django import forms
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone

from . import adapters, services as svc
from .models import Deposit, Invoice, Payment, STUDENT_MODEL


class BootstrapMixin:
    def _style(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, forms.Select):
                w.attrs["class"] = "form-select"
            else:
                w.attrs["class"] = "form-control"


class Plain(BootstrapMixin, forms.Form):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._style()


DATE = lambda: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
MONEY_FIELD = lambda **k: forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), **k)


# ------------------------------------------------------------ filters (GET)
class InvoiceFilterForm(Plain):
    q = forms.CharField(required=False, label="Student or invoice no.")
    residence = forms.ChoiceField(required=False)
    status = forms.ChoiceField(required=False, choices=[
        ("", "Any status"), ("upcoming", "Upcoming"), ("partially_paid", "Partially paid"),
        ("paid", "Paid"), ("overdue", "Overdue (nothing paid)"), ("late", "Late (any balance past due)")])
    due_from = forms.DateField(required=False, widget=DATE())
    due_to = forms.DateField(required=False, widget=DATE())

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["residence"].choices = [("", "Any residence")] + [(str(i), n) for i, n in adapters.residence_choices()]
        self._style()


class PaymentFilterForm(Plain):
    q = forms.CharField(required=False, label="Student, reference or receipt")
    residence = forms.ChoiceField(required=False)
    date_from = forms.DateField(required=False, widget=DATE())
    date_to = forms.DateField(required=False, widget=DATE())
    recorded_by = forms.ModelChoiceField(required=False, queryset=None, empty_label="Anyone")
    state = forms.ChoiceField(required=False, choices=[("", "All"), ("effective", "Effective"), ("reversed", "Reversed")])

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["residence"].choices = [("", "Any residence")] + [(str(i), n) for i, n in adapters.residence_choices()]
        U = get_user_model()
        self.fields["recorded_by"].queryset = U.objects.filter(pk__in=Payment.objects.exclude(recorded_by=None).values("recorded_by"))
        self._style()


class DepositFilterForm(Plain):
    q = forms.CharField(required=False, label="Student")
    status = forms.ChoiceField(required=False, choices=[("", "Any status")] + Deposit.STATUS_CHOICES)


# ------------------------------------------------------------ payments
class PaymentForm(Plain):
    student = forms.ModelChoiceField(queryset=None)
    payment_date = forms.DateField(widget=DATE())
    amount = MONEY_FIELD()
    payment_method = forms.ChoiceField(choices=Payment.METHOD_CHOICES)
    reference = forms.CharField(required=False, max_length=80)
    auto_allocate = forms.BooleanField(required=False, initial=True,
                                       label="Allocate automatically to this student's oldest unpaid invoices")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["student"].queryset = apps.get_model(STUDENT_MODEL).objects.all()
        self.fields["payment_date"].initial = timezone.localdate()
        self._style()

    def clean_payment_date(self):
        d = self.cleaned_data["payment_date"]
        if d > timezone.localdate():
            raise forms.ValidationError("A payment cannot be dated in the future.")
        return d


class AllocationForm(Plain):
    """One optional amount field per open invoice of the payer."""

    def __init__(self, payment, *a, **k):
        super().__init__(*a, **k)
        self.payment = payment
        self.invoices = list(Invoice.objects.filter(student=payment.student).with_balance()
                             .filter(balance__gt=0).order_by("due_date", "id"))
        for inv in self.invoices:
            self.fields[f"inv_{inv.pk}"] = MONEY_FIELD(required=False, label=inv.invoice_number)
        self._style()

    def rows(self):
        return [(inv, self[f"inv_{inv.pk}"]) for inv in self.invoices]

    def clean(self):
        cd = super().clean()
        total = Decimal("0")
        for inv in self.invoices:
            amt = cd.get(f"inv_{inv.pk}")
            if amt:
                if amt > inv.balance:
                    self.add_error(f"inv_{inv.pk}", f"More than the balance ({inv.balance}).")
                total += amt
        if total == 0 and not self.errors:
            raise forms.ValidationError("Enter at least one amount to allocate.")
        if total > svc.payment_unallocated(self.payment):
            raise forms.ValidationError(f"You are allocating {total}, but only {svc.payment_unallocated(self.payment)} is left on this payment.")
        return cd

    def amounts(self):
        return [(inv, self.cleaned_data[f"inv_{inv.pk}"]) for inv in self.invoices if self.cleaned_data.get(f"inv_{inv.pk}")]


class ReversalForm(Plain):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), label="Reason for reversal")


# ------------------------------------------------------------ deposits
class DepositCreateForm(Plain):
    agreement = forms.ModelChoiceField(queryset=None, label="Agreement (with a deposit and none recorded yet)")
    received_at = forms.DateField(required=False, widget=DATE(), label="Date received (leave empty if not received yet)")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["agreement"].queryset = adapters.deposit_candidates()
        self._style()


class ReceiveForm(Plain):
    received_at = forms.DateField(widget=DATE(), initial=timezone.localdate)


class DeductionForm(Plain):
    deduction_amount = MONEY_FIELD(label="Amount")
    deduction_reason = forms.CharField(max_length=200, label="Reason")
    inspection_item = forms.ModelChoiceField(queryset=None, required=False, label="Linked inspection item (damage)")

    def __init__(self, deposit, *a, **k):
        super().__init__(*a, **k)
        self.fields["inspection_item"].queryset = adapters.inspection_items_for(deposit.agreement)
        self._style()


class CloseDepositForm(Plain):
    refund_amount = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), label="Amount refunded")
    refund_date = forms.DateField(widget=DATE(), initial=timezone.localdate)
