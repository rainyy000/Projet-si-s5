from datetime import date
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.test import TestCase

from stubs.models import Agreement, InspectionItem, Residence, Student, Unit
from finance import services as svc
from finance.models import ScheduleLine


class FinanceTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("fin", password="x")
        self.residence = Residence.objects.create(name="Camden Court")
        self.unit = Unit.objects.create(code="CC-101", residence=self.residence)
        self.student = Student.objects.create(first_name="Amy", last_name="Ng", email="amy@x.uk")
        self.other = Student.objects.create(first_name="Bob", last_name="Li", email="bob@x.uk")

    def agreement(self, start=date(2026, 9, 1), end=date(2027, 6, 30), rent="900.00",
                  freq="monthly", deposit="1200.00", student=None, unit=None):
        return Agreement.objects.create(student=student or self.student, unit=unit or self.unit,
                                        start_date=start, end_date=end, rent_amount=D(rent),
                                        billing_frequency=freq, deposit_amount=D(deposit))

    def invoice(self, total="500.00", due=date(2026, 12, 1), student=None):
        """A standalone invoice of exactly `total`, due on `due` (own agreement + schedule line)."""
        ag = self.agreement(start=due, end=due, rent=total, freq="weekly", student=student)
        line = ScheduleLine.objects.create(agreement=ag, period_start=due, period_end=due,
                                           due_date=due, line_amount=D(total))
        return svc.generate_invoice(line, issued_at=due)

    def pay(self, amount, student=None, allocs=(), when=date(2026, 12, 2)):
        return svc.record_payment(student or self.student, D(amount), when, "bank_transfer",
                                  "REF", self.user, allocs)
