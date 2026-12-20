from django.core.management.base import BaseCommand
from finance.seed import seed_finance


class Command(BaseCommand):
    help = "Create demo finance data (login: finance_officer / finance123)."

    def handle(self, *a, **o):
        seed_finance()
        self.stdout.write(self.style.SUCCESS("Finance seed created."))
