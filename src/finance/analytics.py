"""Finance indicators for dashboards (Section 0) and reports (Section 7).
Every function returns plain Python data; `chartjs()` shapes it for Chart.js."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .adapters import RESIDENCE_LOOKUP
from .models import Allocation, Invoice, Payment, ZERO


def chartjs(labels, **series):
    """chartjs(["Sep","Oct"], Expected=[..], Collected=[..]) -> {labels, datasets} (floats for JSON)."""
    return {"labels": list(labels),
            "datasets": [{"label": k, "data": [float(v) for v in vals]} for k, vals in series.items()]}


def _invoices(residence_id=None, student=None):
    qs = Invoice.objects.all()
    if residence_id:
        qs = qs.filter(**{RESIDENCE_LOOKUP: residence_id})
    if student:
        qs = qs.filter(student=student)
    return qs


def unpaid_invoices(residence_id=None, student=None):
    return _invoices(residence_id, student).with_balance().filter(balance__gt=0).order_by("due_date")


def overdue_invoices(today=None, **kw):
    return unpaid_invoices(**kw).filter(due_date__lt=today or timezone.localdate())


def upcoming_due_dates(days=30, today=None, **kw):
    today = today or timezone.localdate()
    return unpaid_invoices(**kw).filter(due_date__gte=today, due_date__lte=today + timedelta(days=days))


def payments_received(start, end, residence_id=None):
    """Sum of non-reversed payments dated in [start, end]."""
    qs = Payment.objects.filter(payment_date__range=(start, end), reversal__isnull=True)
    if residence_id:
        qs = qs.filter(allocations__invoice__in=_invoices(residence_id)).distinct()
    return qs.aggregate(s=Sum("amount"))["s"] or ZERO


def student_balances(residence_id=None):
    """[(student, balance)] for students who owe something."""
    out = {}
    for inv in unpaid_invoices(residence_id):
        out[inv.student] = out.get(inv.student, ZERO) + inv.balance
    return sorted(out.items(), key=lambda x: -x[1])


def revenue_summary(start, end, residence_id=None):
    """Expected (invoices due in range) vs collected (effective allocations to them)."""
    inv = _invoices(residence_id).filter(due_date__range=(start, end)).with_balance()
    expected = sum((i.total_amount for i in inv), ZERO)
    collected = sum((i.effective_paid for i in inv), ZERO)
    rate = (collected / expected * 100).quantize(Decimal("0.1")) if expected else Decimal("0.0")
    return {"expected": expected, "collected": collected, "outstanding": expected - collected, "collection_rate": rate}


def monthly_revenue(start, end, residence_id=None):
    """Per month: expected vs collected -> feed for a bar chart."""
    inv = _invoices(residence_id).filter(due_date__range=(start, end)).with_balance()
    rows = {}
    for i in inv:
        key = i.due_date.strftime("%Y-%m")
        e, c = rows.get(key, (ZERO, ZERO))
        rows[key] = (e + i.total_amount, c + i.effective_paid)
    labels = sorted(rows)
    return chartjs(labels, Expected=[rows[k][0] for k in labels], Collected=[rows[k][1] for k in labels])


AGEING_BUCKETS = [("1-30 days", 1, 30), ("31-60 days", 31, 60), ("61+ days", 61, 10**6)]


def arrears_ageing(today=None, residence_id=None):
    """Outstanding balance of overdue invoices grouped by days late."""
    today = today or timezone.localdate()
    totals = {name: ZERO for name, *_ in AGEING_BUCKETS}
    for inv in overdue_invoices(today, residence_id=residence_id):
        late = (today - inv.due_date).days
        for name, lo, hi in AGEING_BUCKETS:
            if lo <= late <= hi:
                totals[name] += inv.balance
    return totals


def finance_dashboard(today=None, residence_id=None):
    """Everything the finance officer's dashboard (Section 0) needs, in one call."""
    today = today or timezone.localdate()
    month_start = today.replace(day=1)
    return {
        "upcoming_due": list(upcoming_due_dates(30, today, residence_id=residence_id)),
        "unpaid_count": unpaid_invoices(residence_id).count(),
        "overdue_count": overdue_invoices(today, residence_id=residence_id).count(),
        "received_this_month": payments_received(month_start, today, residence_id),
        "top_balances": student_balances(residence_id)[:10],
        "ageing": arrears_ageing(today, residence_id),
    }
