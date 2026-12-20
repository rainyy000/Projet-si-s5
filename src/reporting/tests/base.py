from django.test import TestCase

from reporting.fixtures import build_dataset


class DatasetCase(TestCase):
    def setUp(self):
        self.d = build_dataset()
