from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from . import adapters as ad, applications as apps_, forms, occupancy as occ
from .charts import chartjs


def report_required(view):
    @wraps(view)
    def wrapper(request, *a, **kw):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not ad.can_view_reports(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapper


def _bound(form_cls, request, defaults):
    data = {**defaults, **{k: v for k, v in request.GET.items() if v != ""}}
    return form_cls(data)


@report_required
def occupancy_view(request):
    form = _bound(forms.OccupancyForm, request, forms.occupancy_defaults())
    ctx = {"form": form}
    if form.is_valid():
        cd = form.cleaned_data
        r, b, t = form.ids()
        f, allowed = occ.Filters(r, b, t), ad.scope_residences(request.user)
        series = occ.monthly_series(cd["from_date"], cd["to_date"], cd["group_by"], f, allowed)
        overall = occ.monthly_series(cd["from_date"], cd["to_date"], "all", f, allowed)
        high = occ.demand_periods(overall["labels"], overall["overall"])
        ctx.update(snap=occ.snapshot(cd["on_date"], f, allowed), rows=occ.snapshot_by(cd["on_date"], cd["group_by"], f, allowed),
                   series=series, chart=occ.occupancy_chart(series), overall_chart=chartjs(overall["labels"], **{"All selected rooms": overall["overall"]}),
                   demand=high, group_label=dict(form.fields["group_by"].choices)[cd["group_by"]])
    return render(request, "reporting/occupancy.html", ctx)


@report_required
def applications_view(request):
    form = _bound(forms.ApplicationsForm, request, forms.applications_defaults())
    ctx = {"form": form}
    if form.is_valid():
        cd = form.cleaned_data
        r, b, t = form.ids()
        f, s, e = apps_.AppFilters(r, b, t), cd["date_from"], cd["date_to"]
        rank = 1 if cd["rank"] == "1" else None
        counts = apps_.status_counts(s, e, f)
        dist = {dim: apps_.distribution(dim, s, e, f, rank) for dim in ("borough", "residence", "type")}
        monthly = apps_.monthly_received(s, e, f)
        ctx.update(counts=counts, conv=apps_.conversion(s, e, f), dist=dist,
                   status_chart=chartjs([k.replace("_", " ").title() for k in apps_.STATUS_ORDER], Applications=[counts[k] for k in apps_.STATUS_ORDER]),
                   dist_charts={k: chartjs([x[0] for x in v], Applications=[x[1] for x in v]) for k, v in dist.items()},
                   trend=chartjs([m[0] for m in monthly], Received=[m[1] for m in monthly], Accepted=[m[2] for m in monthly]),
                   status_rows=[(k.replace("_", " ").capitalize(), counts[k]) for k in apps_.STATUS_ORDER])
    return render(request, "reporting/applications.html", ctx)
