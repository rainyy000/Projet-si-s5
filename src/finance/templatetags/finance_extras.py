from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def gbp(value):
    try:
        v = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return "–"
    return f"-£{abs(v):,.2f}" if v < 0 else f"£{v:,.2f}"


@register.filter
def status_class(status):
    return {"paid": "ok", "partially_paid": "warn", "overdue": "bad", "upcoming": "plain",
            "held": "ok", "pending": "warn", "closed": "plain"}.get(status, "plain")


@register.simple_tag(takes_context=True)
def page_url(context, page):
    """Keeps the current filters when changing page."""
    q = context["request"].GET.copy()
    q["page"] = page
    return "?" + q.urlencode()


@register.simple_tag(takes_context=True)
def export_url(context, fmt):
    q = context["request"].GET.copy()
    q.pop("page", None)
    q["export"] = fmt
    return "?" + q.urlencode()


@register.simple_tag(takes_context=True)
def is_officer(context):
    from finance.permissions import is_finance_officer
    return is_finance_officer(context["request"].user)


@register.simple_tag(takes_context=True)
def can_report(context):
    try:
        from reporting.adapters import can_view_reports
    except ImportError:
        return False
    return can_view_reports(context["request"].user)
