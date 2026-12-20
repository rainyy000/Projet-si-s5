"""THE ONLY FILE THAT KNOWS HOW TO READ TEAMMATES' MODELS.
When Member B's real Agreement is merged, edit `agreement_terms` and nothing else."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

# Lookup path from Invoice to the residence id, used for filters/analytics.
RESIDENCE_LOOKUP = "schedule_line__agreement__unit__residence_id"


@dataclass(frozen=True)
class AgreementTerms:
    rent_amount: Decimal        # amount per billing period
    billing_frequency: str      # "weekly" | "monthly"
    start_date: date
    end_date: date              # inclusive
    deposit_amount: Decimal
    student: object             # main tenant (invoice addressee)
    unit_label: str


def agreement_terms(agreement) -> AgreementTerms:
    # Real project example: start/end from agreement.booking.start_date / end_date
    return AgreementTerms(
        rent_amount=agreement.rent_amount,
        billing_frequency=agreement.billing_frequency,
        start_date=agreement.start_date,
        end_date=agreement.end_date,
        deposit_amount=agreement.deposit_amount,
        student=agreement.student,
        unit_label=str(agreement.unit),
    )


# ---------------------------------------------------------------- UI hooks (edit when merging)
from django.apps import apps
from django.db.models import Q

STUDENT_SEARCH_FIELDS = ("first_name", "last_name", "email")


def student_search_q(term, prefix=""):
    q = Q()
    for f in STUDENT_SEARCH_FIELDS:
        q |= Q(**{f"{prefix}{f}__icontains": term})
    return q


def student_for_user(user):
    """Student profile of a logged-in user (R20). Real project: user.student_profile."""
    return apps.get_model("stubs", "Student").objects.filter(email__iexact=user.email).first()


def residence_choices():
    return [(r.pk, str(r)) for r in apps.get_model("stubs", "Residence").objects.order_by("name")]


def deposit_candidates():
    """Agreements that require a deposit and have none recorded yet."""
    return apps.get_model("stubs", "Agreement").objects.filter(deposit_amount__gt=0, deposit__isnull=True)


def inspection_items_for(agreement):
    return apps.get_model("stubs", "InspectionItem").objects.filter(agreement=agreement)
