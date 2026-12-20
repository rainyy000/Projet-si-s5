"""Demo/test data for finance. Safe to run on an empty DB: `python manage.py seed_finance`.
Scenario (matches demo steps 7 and 10): paid, partially paid, reversed and overdue invoices + a deposit."""
from datetime import date
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from stubs.models import Agreement, InspectionItem, Residence, Student, Unit
from . import services as svc


def seed_finance(today=date(2026, 12, 18)):
    user, _ = get_user_model().objects.get_or_create(username="finance_officer")
    user.set_password("finance123"); user.save()
    user.groups.add(Group.objects.get_or_create(name="finance officer")[0])
    stu = get_user_model().objects.get_or_create(username="amy", defaults=dict(email="amy@example.uk"))[0]
    stu.set_password("student123"); stu.save()   # student login: sees only her own invoices
    res, _ = Residence.objects.get_or_create(name="Camden Court")
    amy, _ = Student.objects.get_or_create(email="amy@example.uk", defaults=dict(first_name="Amy", last_name="Ng"))
    bob, _ = Student.objects.get_or_create(email="bob@example.uk", defaults=dict(first_name="Bob", last_name="Li"))
    u1, _ = Unit.objects.get_or_create(code="CC-101", defaults=dict(residence=res))
    u2, _ = Unit.objects.get_or_create(code="CC-102", defaults=dict(residence=res))

    # Amy: monthly 900, Sep 2026 -> Jun 2027, deposit 1200
    ag = Agreement.objects.create(student=amy, unit=u1, start_date=date(2026, 9, 1), end_date=date(2027, 6, 30),
                                  rent_amount=D("900"), billing_frequency="monthly", deposit_amount=D("1200"))
    svc.generate_schedule(ag, user)
    invs = svc.generate_all_invoices(ag, user, issued_at=date(2026, 8, 25))
    svc.record_payment(amy, D("900"), date(2026, 9, 1), "bank_transfer", "SEP", user, [(invs[0], D("900"))])      # paid
    svc.record_payment(amy, D("400"), date(2026, 10, 3), "card", "OCT-PART", user, [(invs[1], D("400"))])         # partial
    wrong = svc.record_payment(amy, D("900"), date(2026, 11, 2), "bank_transfer", "NOV-BOUNCED", user, [(invs[2], D("900"))])
    svc.reverse_payment(wrong, "Bank transfer bounced", user)                                                      # reversed -> Nov overdue
    dep = svc.open_deposit(ag, received_at=date(2026, 8, 20), user=user)
    item = InspectionItem.objects.create(agreement=ag, item_label="Desk chair", damage_cost=D("150"))
    svc.add_deduction(dep, D("150"), "Broken desk chair (check-out inspection)", item, user)                       # close at demo step 10

    # Bob: weekly 210, Oct 2026 -> Jan 2027, no payment yet, no deposit
    ag2 = Agreement.objects.create(student=bob, unit=u2, start_date=date(2026, 10, 5), end_date=date(2027, 1, 31),
                                   rent_amount=D("210"), billing_frequency="weekly", deposit_amount=D("0"))
    svc.generate_schedule(ag2, user)
    svc.generate_all_invoices(ag2, user, issued_at=date(2026, 9, 28))
    svc.refresh_all_statuses(today)
    return ag, ag2
