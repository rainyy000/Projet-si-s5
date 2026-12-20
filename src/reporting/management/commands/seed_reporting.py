from django.core.management.base import BaseCommand

from reporting.fixtures import build_dataset


class Command(BaseCommand):
    help = "Create a small demo portfolio/application dataset for the occupancy and application reports."

    def handle(self, *a, **o):
        build_dataset()
        self.stdout.write(self.style.SUCCESS("Reporting demo data created (6 rooms, 6 applications)."))
