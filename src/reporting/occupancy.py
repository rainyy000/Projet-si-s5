"""Section 7.1 - occupancy analysis.

Definitions (state them in the report):
  usable    = rooms with no unavailability period covering the date
  occupied  = usable rooms with a confirmed booking covering the date
  reserved  = usable, not occupied, with a pending unexpired offer covering the date
  available = usable - occupied - reserved
  occupancy rate = occupied / usable x 100
Monthly series use unit-days: occupied room-days / usable room-days of the month."""
import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from . import adapters as ad
from .charts import chartjs


@dataclass(frozen=True)
class Filters:
    residence_id: int | None = None
    borough_id: int | None = None
    unit_type_id: int | None = None


def pct(num, den) -> Decimal:
    return (Decimal(num) * 100 / Decimal(den)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if den else Decimal("0.0")


def filtered_units(f: Filters = Filters(), allowed_residences=None):
    qs = ad.units()
    if f.residence_id:
        qs = qs.filter(**{ad.UNIT_RESIDENCE: f.residence_id})
    if f.borough_id:
        qs = qs.filter(**{ad.UNIT_BOROUGH: f.borough_id})
    if f.unit_type_id:
        qs = qs.filter(**{ad.UNIT_TYPE: f.unit_type_id})
    if allowed_residences is not None:
        qs = qs.filter(**{ad.UNIT_RESIDENCE + "__in": list(allowed_residences)})
    return list(qs.order_by("id"))


# ------------------------------------------------------------------ snapshot on one date
def _row(key, label):
    return {"key": key, "label": label, "total": 0, "unavailable": 0, "usable": 0, "occupied": 0, "reserved": 0, "available": 0}


def _finish(r):
    r["rate"] = pct(r["occupied"], r["usable"])
    return r


def snapshot_by(on: date, group_by="all", f: Filters = Filters(), allowed_residences=None, today=None):
    """Counts and occupancy rate on `on`, one row per group (residence | borough | type | all)."""
    units = filtered_units(f, allowed_residences)
    ids = [u.pk for u in units]
    blocked = {i for i, *_ in ad.unavailability_intervals(ids, on, on)}
    occupied = {i for i, *_ in ad.booking_intervals(ids, on, on)}
    reserved = {i for i, *_ in ad.reserved_intervals(ids, on, on, today or timezone.localdate())}
    rows = {}
    if group_by == "all":
        rows["all"] = _row("all", "All rooms")
    for u in units:
        key, label = ad.unit_dimension(u, group_by)
        r = rows.setdefault(key, _row(key, label))
        r["total"] += 1
        if u.pk in blocked:
            r["unavailable"] += 1
            continue
        r["usable"] += 1
        if u.pk in occupied:
            r["occupied"] += 1
        elif u.pk in reserved:
            r["reserved"] += 1
        else:
            r["available"] += 1
    return sorted((_finish(r) for r in rows.values()), key=lambda r: str(r["label"]))


def snapshot(on, f: Filters = Filters(), allowed_residences=None, today=None):
    return snapshot_by(on, "all", f, allowed_residences, today)[0]


# ------------------------------------------------------------------ monthly evolution
def month_starts(start: date, end: date):
    cur = date(start.year, start.month, 1)
    while cur <= end:
        yield cur
        cur = date(cur.year + cur.month // 12, cur.month % 12 + 1, 1)


def _days(intervals, lo: date, hi: date) -> set:
    out = set()
    for s, e in intervals:
        d, stop = max(s, lo), min(e, hi)
        while d <= stop:
            out.add(d)
            d += timedelta(days=1)
    return out


def monthly_series(start: date, end: date, group_by="all", f: Filters = Filters(), allowed_residences=None):
    """Occupancy rate (room-days) per month and per group.
    Returns {"labels": ["2026-09", ...], "groups": {label: [Decimal rate, ...]}, "overall": [rates],
             "usable_days": [...], "occupied_days": [...]}."""
    months = list(month_starts(start, end))
    if not months:
        return {"labels": [], "groups": {}, "overall": [], "usable_days": [], "occupied_days": []}
    lo, hi = months[0], date(months[-1].year, months[-1].month, calendar.monthrange(months[-1].year, months[-1].month)[1])
    units = filtered_units(f, allowed_residences)
    ids = [u.pk for u in units]
    blocked, booked = defaultdict(list), defaultdict(list)
    for i, s, e in ad.unavailability_intervals(ids, lo, hi):
        blocked[i].append((s, e))
    for i, s, e in ad.booking_intervals(ids, lo, hi):
        booked[i].append((s, e))
    usable = defaultdict(lambda: [0] * len(months))
    occupied = defaultdict(lambda: [0] * len(months))
    labels_of = {}
    for u in units:
        key, label = ad.unit_dimension(u, group_by)
        labels_of[key] = label
        for n, m1 in enumerate(months):
            m2 = date(m1.year, m1.month, calendar.monthrange(m1.year, m1.month)[1])
            b = _days(blocked[u.pk], m1, m2)
            usable[key][n] += (m2 - m1).days + 1 - len(b)
            occupied[key][n] += len(_days(booked[u.pk], m1, m2) - b)
    tot_u = [sum(usable[k][n] for k in usable) for n in range(len(months))]
    tot_o = [sum(occupied[k][n] for k in occupied) for n in range(len(months))]
    return {"labels": [m.strftime("%Y-%m") for m in months],
            "groups": {str(labels_of[k]): [pct(occupied[k][n], usable[k][n]) for n in range(len(months))] for k in sorted(usable, key=lambda k: str(labels_of[k]))},
            "overall": [pct(o, u) for o, u in zip(tot_o, tot_u)], "usable_days": tot_u, "occupied_days": tot_o}


def demand_periods(labels, rates, high=Decimal("85"), low=Decimal("50")):
    """Months at or above `high` % are high demand; at or below `low` % are low demand."""
    return {"high": [l for l, r in zip(labels, rates) if r >= high], "low": [l for l, r in zip(labels, rates) if r <= low]}


def occupancy_chart(series):
    return chartjs(series["labels"], **(series["groups"] or {"All rooms": series["overall"]}))
