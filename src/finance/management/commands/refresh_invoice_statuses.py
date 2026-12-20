from django.core.management.base import BaseCommand
from finance import services


class Command(BaseCommand):
    help = "Mark unpaid invoices past their due date as overdue (run daily)."

    def handle(self, *a, **o):
        self.stdout.write(f"{services.refresh_overdue()} invoice(s) set to overdue.")
