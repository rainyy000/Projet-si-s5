"""THE ONLY FILE THAT KNOWS HOW TO READ TEAMMATES' MODELS (portfolio, applications, bookings).
Edit the functions below when the real models are merged; the analytics code does not change."""
from django.apps import apps
from django.utils import timezone

REPORT_GROUPS = ("general manager", "residence manager", "finance officer")
INCOMPLETE_CODES = {"incomplete"}      # application statuses that are NOT "complete"
NOT_SPECIFIED = "Not specified"


def _m(name):
    return apps.get_model("stubs", name)


# ---------------------------------------------------------------- access (R18, R19)
def can_view_reports(user) -> bool:
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name__in=REPORT_GROUPS).exists())


def scope_residences(user):
    """R19: None = all residences (general manager); else a collection of residence ids the user manages.
    TODO when merged: return the residences linked to a residence manager (WORKS_AT / MANAGES)."""
    return None


# ---------------------------------------------------------------- portfolio
UNIT_RESIDENCE, UNIT_BOROUGH, UNIT_TYPE = "residence_id", "residence__borough_id", "unit_type_id"


def units():
    return _m("Unit").objects.select_related("residence__borough", "unit_type")


def unit_dimension(unit, dim):
    """(key, label) of a unit for a grouping: residence | borough | type | all."""
    if dim == "residence":
        return unit.residence_id, str(unit.residence)
    if dim == "borough":
        b = unit.residence.borough
        return (b.pk, b.name) if b else (None, "No borough")
    if dim == "type":
        t = unit.unit_type
        return (t.pk, str(t)) if t else (None, "No type")
    return "all", "All rooms"


def unavailability_intervals(unit_ids, start, end):
    """[(unit_id, start, end)] of unavailability periods overlapping [start, end] (inclusive)."""
    return list(_m("Unavailability").objects.filter(unit_id__in=unit_ids, start_date__lte=end, end_date__gte=start)
                .values_list("unit_id", "start_date", "end_date"))


def booking_intervals(unit_ids, start, end):
    """Confirmed bookings (occupancy) overlapping [start, end]."""
    return list(_m("Booking").objects.filter(status="confirmed", unit_id__in=unit_ids, start_date__lte=end, end_date__gte=start)
                .values_list("unit_id", "start_date", "end_date"))


def reserved_intervals(unit_ids, start, end, today=None):
    """Pending, unexpired offers = temporarily reserved units."""
    today = today or timezone.localdate()
    qs = _m("Offer").objects.filter(status="pending", unit_id__in=unit_ids, offer_start__lte=end, offer_end__gte=start)
    qs = qs.filter(expires_at__isnull=True) | qs.filter(expires_at__gte=today)
    return list(qs.values_list("unit_id", "offer_start", "offer_end"))


# ---------------------------------------------------------------- choices for filters
def residence_choices():
    return [(r.pk, str(r)) for r in _m("Residence").objects.order_by("name")]


def borough_choices():
    return [(b.pk, b.name) for b in _m("Borough").objects.order_by("name")]


def unit_type_choices():
    return [(t.pk, str(t)) for t in _m("UnitType").objects.order_by("label")]


# ---------------------------------------------------------------- applications
def applications():
    return _m("Application").objects.all()


def application_choices(app_ids):
    """Prefetched ranked choices: [(application_id, rank, type_id/label, residence, borough)]."""
    return (_m("ApplicationChoice").objects.filter(application_id__in=app_ids)
            .select_related("unit_type", "residence__borough", "borough").order_by("application_id", "preference_rank"))


def converted_application_ids(app_ids):
    """Applications that ended in a confirmed booking (application -> offer -> booking)."""
    return set(_m("Booking").objects.filter(status="confirmed", offer__application_id__in=app_ids)
               .values_list("offer__application_id", flat=True))


def application_matches(qs, residence_id=None, borough_id=None, unit_type_id=None):
    """Keep applications having at least one ranked choice matching every given filter."""
    from django.db.models import Q
    if residence_id:
        qs = qs.filter(choices__residence_id=residence_id)
    if borough_id:
        qs = qs.filter(Q(choices__borough_id=borough_id) | Q(choices__residence__borough_id=borough_id))
    if unit_type_id:
        qs = qs.filter(choices__unit_type_id=unit_type_id)
    return qs.distinct()
