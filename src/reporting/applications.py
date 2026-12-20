"""Section 7.2 - application and booking analysis.

Definitions (state them in the report):
  received  = applications submitted in the period
  complete  = status is not 'incomplete'   (withdrawn-after-completion stays in the denominator)
  converted = complete application that ended in a confirmed booking (application -> offer -> booking)
  conversion rate = converted / complete x 100
Distribution counts each application once per group, using its primary (rank 1) choice by default,
or every ranked choice with rank=None. A borough is taken from the choice, or from the choice's residence."""
from collections import Counter
from dataclasses import dataclass
from datetime import date

from . import adapters as ad
from .occupancy import pct


@dataclass(frozen=True)
class AppFilters:
    residence_id: int | None = None
    borough_id: int | None = None
    unit_type_id: int | None = None


STATUS_ORDER = ["incomplete", "under_review", "accepted", "rejected", "wait_listed", "withdrawn"]


def _apps(start: date, end: date, f: AppFilters, allowed_residences=None):
    qs = ad.applications().filter(submitted_at__range=(start, end))
    qs = ad.application_matches(qs, f.residence_id, f.borough_id, f.unit_type_id)
    return list(qs)


def status_counts(start, end, f: AppFilters = AppFilters()):
    apps = _apps(start, end, f)
    c = Counter(a.status for a in apps)
    return {"received": len(apps), **{s: c.get(s, 0) for s in STATUS_ORDER}}


def conversion(start, end, f: AppFilters = AppFilters()):
    apps = _apps(start, end, f)
    complete = [a for a in apps if a.status not in ad.INCOMPLETE_CODES]
    converted = ad.converted_application_ids([a.pk for a in complete])
    n_conv = sum(1 for a in complete if a.pk in converted)
    return {"complete": len(complete), "converted": n_conv, "rate": pct(n_conv, len(complete))}


def _choice_key(choice, dim):
    if dim == "borough":
        b = choice.borough or (choice.residence.borough if choice.residence else None)
        return str(b) if b else None
    if dim == "residence":
        return str(choice.residence) if choice.residence else None
    if dim == "type":
        return str(choice.unit_type) if choice.unit_type else None
    raise ValueError(dim)


def distribution(dim, start, end, f: AppFilters = AppFilters(), rank=1):
    """[(label, applications)] sorted by count. dim: borough | residence | type."""
    apps = _apps(start, end, f)
    by_app = {a.pk: set() for a in apps}
    for ch in ad.application_choices(list(by_app)):
        if rank is None or ch.preference_rank == rank:
            by_app[ch.application_id].add(_choice_key(ch, dim) or ad.NOT_SPECIFIED)
    counter = Counter()
    for keys in by_app.values():
        for k in (keys or {ad.NOT_SPECIFIED}):
            counter[k] += 1
    return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))


def monthly_received(start, end, f: AppFilters = AppFilters()):
    """[(YYYY-MM, received, accepted)] for a trend chart."""
    rows = {}
    for a in _apps(start, end, f):
        k = a.submitted_at.strftime("%Y-%m")
        r, acc = rows.get(k, (0, 0))
        rows[k] = (r + 1, acc + (a.status == "accepted"))
    return [(k, *rows[k]) for k in sorted(rows)]
