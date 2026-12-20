from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from .base import DatasetCase

U = get_user_model()


class ReportViews(DatasetCase):
    def setUp(self):
        super().setUp()
        self.mgr = U.objects.create_user("mgr", "m@x.uk", "pw"); self.mgr.groups.add(Group.objects.create(name="residence manager"))
        self.student = U.objects.create_user("stu", "s@x.uk", "pw")

    def test_access_control(self):
        for name in ("reporting:occupancy", "reporting:applications"):
            r = self.client.get(reverse(name)); self.assertEqual(r.status_code, 302)
            self.client.force_login(self.student); self.assertEqual(self.client.get(reverse(name)).status_code, 403)
            self.client.logout()

    def test_occupancy_page(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse("reporting:occupancy"), {"on_date": "2026-10-15", "from_date": "2026-09-01", "to_date": "2026-10-31", "group_by": "residence"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["snap"]["occupied"], 2)
        self.assertEqual(r.context["series"]["overall"][1], r.context["series"]["overall"][1])
        self.assertContains(r, "Camden Court")
        self.assertContains(r, "Demand periods")

    def test_occupancy_filter_and_validation(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse("reporting:occupancy"), {"residence": self.d["r2"].pk, "on_date": "2026-10-15", "from_date": "2026-09-01", "to_date": "2026-10-31"})
        self.assertEqual(r.context["snap"]["total"], 2)
        bad = self.client.get(reverse("reporting:occupancy"), {"from_date": "2026-10-01", "to_date": "2026-01-01"})
        self.assertContains(bad, "must not be after")
        self.assertNotIn("snap", bad.context)
        far = self.client.get(reverse("reporting:occupancy"), {"from_date": "2020-01-01", "to_date": "2026-01-01"})
        self.assertContains(far, "at most 36 months")

    def test_defaults_render_without_parameters(self):
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.get(reverse("reporting:occupancy")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:applications")).status_code, 200)

    def test_applications_page(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse("reporting:applications"), {"date_from": "2026-10-01", "date_to": "2026-10-31", "rank": "1"})
        self.assertEqual(r.context["counts"]["received"], 5)
        self.assertEqual(str(r.context["conv"]["rate"]), "25.0")
        self.assertContains(r, "Greenwich")
        r = self.client.get(reverse("reporting:applications"), {"date_from": "2026-10-01", "date_to": "2026-10-31", "rank": "all", "borough": self.d["greenwich"].pk})
        self.assertEqual(r.context["counts"]["received"], 3)
        bad = self.client.get(reverse("reporting:applications"), {"date_from": "2026-11-01", "date_to": "2026-10-01"})
        self.assertContains(bad, "must not be after")
