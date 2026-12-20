from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import adapters, analytics, forms, pdf, services as svc
from .models import Deposit, Invoice, Payment
from .permissions import finance_required, is_finance_officer

PAGE_SIZE = 25


def _pdf(data, name):
    r = HttpResponse(data, content_type="application/pdf")
    r["Content-Disposition"] = f'inline; filename="{name}"'
    return r


def _page(request, qs):
    return Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))


def _form_errors(request, form):
    for errs in form.errors.values():
        for e in errs:
            messages.error(request, e)


# ================================================================= dashboard
def dashboard(request):
    """Finance officers see the dashboard; other roles are sent to their own landing page."""
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    if not is_finance_officer(request.user):
        if adapters.student_for_user(request.user):
            return redirect("finance:my_invoices")
        try:
            from reporting.adapters import can_view_reports
        except ImportError:
            can_view_reports = lambda u: False
        if can_view_reports(request.user):
            return redirect("reporting:occupancy")
        raise PermissionDenied
    today = timezone.localdate()
    svc.refresh_overdue(today)
    data = analytics.finance_dashboard(today)
    ageing = analytics.arrears_ageing(today)
    ctx = {
        "d": data, "today": today,
        "revenue_chart": analytics.monthly_revenue(today - timedelta(days=180), today + timedelta(days=90)),
        "ageing_chart": analytics.chartjs(list(ageing), Outstanding=list(ageing.values())),
        "summary": analytics.revenue_summary(today.replace(day=1) - timedelta(days=150), today),
    }
    return render(request, "finance/dashboard.html", ctx)


# ================================================================= invoices
def _filtered_invoices(request, base=None):
    today = timezone.localdate()
    form = forms.InvoiceFilterForm(request.GET or None)
    qs = (base if base is not None else Invoice.objects.all()).select_related("student", "schedule_line__agreement").with_balance()
    if form.is_valid():
        cd = form.cleaned_data
        if cd["q"]:
            qs = qs.filter(Q(invoice_number__icontains=cd["q"]) | adapters.student_search_q(cd["q"], "student__"))
        if cd["residence"]:
            qs = qs.filter(**{adapters.RESIDENCE_LOOKUP: cd["residence"]})
        if cd["status"] == "late":
            qs = qs.filter(balance__gt=0, due_date__lt=today)
        elif cd["status"]:
            qs = qs.filter(invoice_status=cd["status"])
        if cd["due_from"]:
            qs = qs.filter(due_date__gte=cd["due_from"])
        if cd["due_to"]:
            qs = qs.filter(due_date__lte=cd["due_to"])
    return form, qs.order_by("-due_date", "-id")


@finance_required
def invoice_list(request):
    svc.refresh_overdue()
    form, qs = _filtered_invoices(request)
    if request.GET.get("export") == "pdf":
        return _pdf(pdf.invoice_list_pdf(qs, "Invoice log",
                    "; ".join(f"{k}: {v}" for k, v in request.GET.items() if v and k not in ("export", "page")) or "All invoices"),
                    "invoice-log.pdf")
    rows = list(qs)
    page = _page(request, rows)
    totals = {"total": sum(i.total_amount for i in rows), "paid": sum(i.effective_paid for i in rows),
              "balance": sum(i.balance for i in rows)}
    return render(request, "finance/invoice_list.html", {"form": form, "page": page, "totals": totals,
                                                          "count": len(rows), "today": timezone.localdate()})


def _can_see_invoice(request, invoice):
    if is_finance_officer(request.user):
        return True
    s = adapters.student_for_user(request.user)
    return s is not None and invoice.student_id == s.pk          # R20


def _invoice_or_404(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    inv = get_object_or_404(Invoice.objects.select_related("student", "schedule_line__agreement").with_balance(), pk=pk)
    if not _can_see_invoice(request, inv):
        raise Http404
    return inv


def invoice_detail(request, pk):
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    inv = _invoice_or_404(request, pk)
    officer = is_finance_officer(request.user)
    svc.refresh_invoice_status(inv)
    paid = svc.effective_allocated(inv)
    return render(request, "finance/invoice_detail.html", {
        "inv": inv, "paid": paid, "balance": inv.total_amount - paid, "today": timezone.localdate(), "officer": officer,
        "lines": inv.lines.all(), "allocations": inv.allocations.select_related("payment", "payment__reversal", "payment__receipt")})


def invoice_pdf(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    inv = _invoice_or_404(request, pk)
    return _pdf(pdf.invoice_pdf(inv), f"{inv.invoice_number}.pdf")


def my_invoices(request):
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    s = adapters.student_for_user(request.user)
    if s is None:
        raise Http404
    qs = Invoice.objects.filter(student=s).with_balance().order_by("due_date")
    return render(request, "finance/my_invoices.html", {"invoices": qs, "student": s, "today": timezone.localdate(),
                                                        "balance": svc.student_balance(s)})


# ================================================================= payments
@finance_required
def payment_list(request):
    form = forms.PaymentFilterForm(request.GET or None)
    qs = Payment.objects.select_related("student", "recorded_by", "receipt", "reversal")
    if form.is_valid():
        cd = form.cleaned_data
        if cd["q"]:
            qs = qs.filter(adapters.student_search_q(cd["q"], "student__") | Q(reference__icontains=cd["q"])
                           | Q(receipt__receipt_number__icontains=cd["q"]))
        if cd["residence"]:
            qs = qs.filter(**{f"allocations__invoice__{adapters.RESIDENCE_LOOKUP}": cd["residence"]}).distinct()
        if cd["date_from"]:
            qs = qs.filter(payment_date__gte=cd["date_from"])
        if cd["date_to"]:
            qs = qs.filter(payment_date__lte=cd["date_to"])
        if cd["recorded_by"]:
            qs = qs.filter(recorded_by=cd["recorded_by"])
        if cd["state"] == "reversed":
            qs = qs.filter(reversal__isnull=False)
        elif cd["state"] == "effective":
            qs = qs.filter(reversal__isnull=True)
    rows = list(qs)
    total = sum((p.amount for p in rows if not p.is_reversed), svc.ZERO)
    page = _page(request, rows)
    for p in page:
        p.unallocated = svc.payment_unallocated(p)
    return render(request, "finance/payment_list.html", {"form": form, "page": page, "total": total, "count": len(rows)})


@finance_required
def payment_create(request):
    initial = {}
    if request.GET.get("student"):
        initial["student"] = request.GET["student"]
    if request.GET.get("amount"):
        initial["amount"] = request.GET["amount"]
    form = forms.PaymentForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            with transaction.atomic():
                p = svc.record_payment(cd["student"], cd["amount"], cd["payment_date"], cd["payment_method"],
                                       cd["reference"], request.user)
                done = svc.auto_allocate(p, request.user) if cd["auto_allocate"] else []
        except ValidationError as e:
            form.add_error(None, e)
        else:
            credit = svc.payment_unallocated(p)
            messages.success(request, f"Payment recorded. Receipt {p.receipt.receipt_number}."
                             + (f" {len(done)} invoice(s) paid down." if done else "")
                             + (f" {credit} left unallocated." if credit > 0 else ""))
            return redirect("finance:payment_detail", pk=p.pk)
    return render(request, "finance/payment_form.html", {"form": form})


@finance_required
def payment_detail(request, pk):
    p = get_object_or_404(Payment.objects.select_related("student", "receipt", "recorded_by"), pk=pk)
    alloc_form = None if p.is_reversed else forms.AllocationForm(p)
    return render(request, "finance/payment_detail.html", {
        "p": p, "allocations": p.allocations.select_related("invoice"), "unallocated": svc.payment_unallocated(p),
        "alloc_form": alloc_form, "reverse_form": forms.ReversalForm()})


@finance_required
@require_POST
def payment_allocate(request, pk):
    p = get_object_or_404(Payment, pk=pk)
    if p.is_reversed:
        messages.error(request, "This payment has been reversed.")
        return redirect("finance:payment_detail", pk=pk)
    form = forms.AllocationForm(p, request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():                     # all-or-nothing
                for inv, amt in form.amounts():
                    svc.allocate(p.pk, inv.pk, amt, request.user)
        except ValidationError as e:
            messages.error(request, "; ".join(e.messages))
        else:
            messages.success(request, "Allocation saved.")
    else:
        _form_errors(request, form)
    return redirect("finance:payment_detail", pk=pk)


@finance_required
@require_POST
def payment_reverse(request, pk):
    p = get_object_or_404(Payment, pk=pk)
    form = forms.ReversalForm(request.POST)
    if form.is_valid():
        try:
            svc.reverse_payment(p, form.cleaned_data["reason"], request.user)
            messages.success(request, "Payment reversed. History is kept and balances are recalculated.")
        except ValidationError as e:
            messages.error(request, "; ".join(e.messages))
    else:
        messages.error(request, "A reason is required to reverse a payment.")
    return redirect("finance:payment_detail", pk=pk)


def receipt_pdf(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    p = get_object_or_404(Payment.objects.select_related("student", "receipt"), pk=pk)
    if not is_finance_officer(request.user):
        s = adapters.student_for_user(request.user)
        if s is None or p.student_id != s.pk:
            raise Http404
    return _pdf(pdf.receipt_pdf(p), f"{p.receipt.receipt_number}.pdf")


# ================================================================= deposits
@finance_required
def deposit_list(request):
    form = forms.DepositFilterForm(request.GET or None)
    qs = Deposit.objects.select_related("agreement__student", "agreement__unit").order_by("-id")
    if form.is_valid():
        if form.cleaned_data["q"]:
            qs = qs.filter(adapters.student_search_q(form.cleaned_data["q"], "agreement__student__"))
        if form.cleaned_data["status"]:
            qs = qs.filter(deposit_status=form.cleaned_data["status"])
    page = _page(request, list(qs))
    for d in page:
        d.deducted = svc.deductions_total(d)
    return render(request, "finance/deposit_list.html", {"form": form, "page": page})


@finance_required
def deposit_create(request):
    form = forms.DepositCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            d = svc.open_deposit(form.cleaned_data["agreement"], form.cleaned_data["received_at"], request.user)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, "Deposit recorded in the deposit ledger (not a rent payment).")
            return redirect("finance:deposit_detail", pk=d.pk)
    return render(request, "finance/deposit_form.html", {"form": form})


@finance_required
def deposit_detail(request, pk):
    d = get_object_or_404(Deposit.objects.select_related("agreement"), pk=pk)
    ded = svc.deductions_total(d)
    suggested = svc.suggested_refund(d)
    return render(request, "finance/deposit_detail.html", {
        "d": d, "deductions": d.deductions.select_related("inspection_item"), "deducted": ded, "suggested": suggested,
        "owed": svc.outstanding_for_agreement(d.agreement), "refund": getattr(d, "refund", None),
        "deduction_form": forms.DeductionForm(d),
        "close_form": forms.CloseDepositForm(initial={"refund_amount": suggested, "refund_date": timezone.localdate()}),
        "receive_form": forms.ReceiveForm()})


@finance_required
@require_POST
def deposit_receive(request, pk):
    d = get_object_or_404(Deposit, pk=pk)
    form = forms.ReceiveForm(request.POST)
    if form.is_valid():
        try:
            svc.mark_deposit_received(d, form.cleaned_data["received_at"], request.user)
            messages.success(request, "Deposit marked as received.")
        except ValidationError as e:
            messages.error(request, "; ".join(e.messages))
    else:
        _form_errors(request, form)
    return redirect("finance:deposit_detail", pk=pk)


@finance_required
@require_POST
def deposit_deduct(request, pk):
    d = get_object_or_404(Deposit, pk=pk)
    form = forms.DeductionForm(d, request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        try:
            svc.add_deduction(d, cd["deduction_amount"], cd["deduction_reason"], cd["inspection_item"], request.user)
            messages.success(request, "Deduction recorded.")
        except ValidationError as e:
            messages.error(request, "; ".join(e.messages))
    else:
        _form_errors(request, form)
    return redirect("finance:deposit_detail", pk=pk)


@finance_required
@require_POST
def deposit_close(request, pk):
    d = get_object_or_404(Deposit, pk=pk)
    form = forms.CloseDepositForm(request.POST)
    if form.is_valid():
        try:
            svc.close_deposit(d, form.cleaned_data["refund_amount"], form.cleaned_data["refund_date"], request.user)
            messages.success(request, "Deposit closed: refund + deductions equal the deposit.")
        except ValidationError as e:
            messages.error(request, "; ".join(e.messages))
    else:
        _form_errors(request, form)
    return redirect("finance:deposit_detail", pk=pk)
