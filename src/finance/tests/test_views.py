from datetime import date, timedelta
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from stubs.models import InspectionItem
from finance import services as svc
from finance.models import Allocation, Deposit, Invoice, Payment
from .base import FinanceTestCase

U = get_user_model()


class ViewBase(FinanceTestCase):
    def setUp(self):
        super().setUp()
        g = Group.objects.create(name="finance officer")
        self.officer = U.objects.create_user("officer", "o@x.uk", "pw")
        self.officer.groups.add(g)
        self.maint = U.objects.create_user("maint", "m@x.uk", "pw")
        self.stu_user = U.objects.create_user("amy", "amy@x.uk", "pw")     # matches self.student.email
        self.bob_user = U.objects.create_user("bob", "bob@x.uk", "pw")
        self.c = self.client
        self.today = timezone.localdate()

    def login(self, user):
        self.c.force_login(user)

    def past_invoice(self, total="500", days_ago=20, student=None):
        return self.invoice(total, due=self.today - timedelta(days=days_ago), student=student)


class Permissions(ViewBase):
    URLS = ["finance:invoice_list", "finance:payment_list", "finance:payment_create",
            "finance:deposit_list", "finance:deposit_create"]

    def test_anonymous_redirected_to_login(self):
        for name in self.URLS:
            r = self.c.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/accounts/login/", r["Location"])

    def test_other_roles_get_403(self):
        for user in (self.maint, self.stu_user):
            self.login(user)
            for name in self.URLS:
                self.assertEqual(self.c.get(reverse(name)).status_code, 403, f"{user} {name}")

    def test_landing_page_depends_on_role(self):
        self.login(self.stu_user)
        self.assertRedirects(self.c.get(reverse("finance:dashboard")), reverse("finance:my_invoices"))
        self.assertRedirects(self.c.get("/finance/", follow=False), reverse("finance:my_invoices"))
        self.login(self.maint)                      # no student profile, no report role
        self.assertEqual(self.c.get(reverse("finance:dashboard")).status_code, 403)
        self.maint.groups.add(Group.objects.create(name="residence manager"))
        self.assertRedirects(self.c.get(reverse("finance:dashboard")), reverse("reporting:occupancy"))
        self.login(self.officer)
        self.assertEqual(self.c.get(reverse("finance:dashboard")).status_code, 200)

    def test_non_officer_cannot_post_finance_actions(self):
        p = self.pay("100")
        self.login(self.stu_user)
        self.assertEqual(self.c.post(reverse("finance:payment_reverse", args=[p.pk]), {"reason": "x"}).status_code, 403)
        self.assertFalse(Payment.objects.get(pk=p.pk).is_reversed)

    def test_student_sees_only_own_invoices(self):
        mine, theirs = self.past_invoice(), self.past_invoice(student=self.other)
        self.login(self.stu_user)
        self.assertEqual(self.c.get(reverse("finance:invoice_detail", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.c.get(reverse("finance:invoice_pdf", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.c.get(reverse("finance:invoice_detail", args=[theirs.pk])).status_code, 404)    # R20
        self.assertEqual(self.c.get(reverse("finance:invoice_pdf", args=[theirs.pk])).status_code, 404)
        page = self.c.get(reverse("finance:my_invoices"))
        self.assertContains(page, mine.invoice_number)
        self.assertNotContains(page, theirs.invoice_number)

    def test_student_receipt_scoped(self):
        mine, theirs = self.pay("10"), self.pay("10", student=self.other)
        self.login(self.stu_user)
        self.assertEqual(self.c.get(reverse("finance:receipt_pdf", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.c.get(reverse("finance:receipt_pdf", args=[theirs.pk])).status_code, 404)

    def test_student_detail_hides_officer_actions(self):
        inv = self.past_invoice()
        self.login(self.stu_user)
        self.assertNotContains(self.c.get(reverse("finance:invoice_detail", args=[inv.pk])), "Record a payment")


class InvoiceScreens(ViewBase):
    def setUp(self):
        super().setUp()
        self.login(self.officer)

    def test_list_filters_and_totals(self):
        late = self.past_invoice("500", 20)
        paid = self.past_invoice("300", 40, student=self.other)
        self.pay("300", student=self.other, allocs=[(paid, D("300"))])
        r = self.c.get(reverse("finance:invoice_list"))
        self.assertContains(r, late.invoice_number)
        self.assertEqual(r.context["totals"]["total"], D("800.00"))
        self.assertEqual(r.context["totals"]["balance"], D("500.00"))
        r = self.c.get(reverse("finance:invoice_list"), {"status": "late"})
        self.assertEqual([i.pk for i in r.context["page"]], [late.pk])
        r = self.c.get(reverse("finance:invoice_list"), {"status": "paid"})
        self.assertEqual([i.pk for i in r.context["page"]], [paid.pk])
        r = self.c.get(reverse("finance:invoice_list"), {"q": "Bob"})
        self.assertEqual([i.pk for i in r.context["page"]], [paid.pk])
        r = self.c.get(reverse("finance:invoice_list"), {"residence": self.residence.pk})
        self.assertEqual(len(r.context["page"]), 2)
        r = self.c.get(reverse("finance:invoice_list"), {"due_from": (self.today - timedelta(days=25)).isoformat()})
        self.assertEqual([i.pk for i in r.context["page"]], [late.pk])

    def test_list_marks_overdue(self):
        inv = self.past_invoice()
        self.c.get(reverse("finance:invoice_list"))
        self.assertEqual(Invoice.objects.get(pk=inv.pk).invoice_status, Invoice.OVERDUE)

    def test_list_pdf_export(self):
        self.past_invoice()
        r = self.c.get(reverse("finance:invoice_list"), {"export": "pdf", "status": "late"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_detail_and_pdf(self):
        inv = self.past_invoice()
        self.pay("100", allocs=[(inv, D("100"))])
        r = self.c.get(reverse("finance:invoice_detail", args=[inv.pk]))
        self.assertContains(r, "£400.00")
        self.assertContains(r, "Record a payment")
        pdf = self.c.get(reverse("finance:invoice_pdf", args=[inv.pk]))
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_dashboard_renders(self):
        self.past_invoice()
        r = self.c.get(reverse("finance:dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Finance dashboard")


class PaymentScreens(ViewBase):
    def setUp(self):
        super().setUp()
        self.login(self.officer)

    def post_payment(self, **over):
        data = {"student": self.student.pk, "payment_date": self.today.isoformat(), "amount": "600",
                "payment_method": "bank_transfer", "reference": "R1", "auto_allocate": "on"}
        data.update(over)
        return self.c.post(reverse("finance:payment_create"), data)

    def test_create_with_auto_allocation_oldest_first(self):
        old, new = self.past_invoice("500", 40), self.past_invoice("500", 10)
        r = self.post_payment()
        p = Payment.objects.get()
        self.assertRedirects(r, reverse("finance:payment_detail", args=[p.pk]))
        self.assertEqual(svc.invoice_balance(old), D("0.00"))
        self.assertEqual(svc.invoice_balance(new), D("400.00"))
        self.assertEqual(p.recorded_by, self.officer)
        self.assertTrue(p.receipt.receipt_number.startswith("RCT-"))

    def test_create_without_auto_allocation_keeps_credit(self):
        self.past_invoice()
        self.post_payment(auto_allocate="")
        p = Payment.objects.get()
        self.assertEqual(svc.payment_unallocated(p), D("600.00"))
        self.assertEqual(Allocation.objects.count(), 0)

    def test_overpayment_leaves_credit(self):
        inv = self.past_invoice("100")
        self.post_payment(amount="250")
        self.assertEqual(svc.invoice_balance(inv), D("0.00"))
        self.assertEqual(svc.payment_unallocated(Payment.objects.get()), D("150.00"))

    def test_future_date_and_bad_amount_rejected(self):
        r = self.post_payment(payment_date=(self.today + timedelta(days=2)).isoformat())
        self.assertContains(r, "future")
        self.assertEqual(self.post_payment(amount="0").status_code, 200)
        self.assertEqual(self.post_payment(amount="-5").status_code, 200)
        self.assertEqual(Payment.objects.count(), 0)

    def test_manual_allocation_screen(self):
        a, b = self.past_invoice("500", 40), self.past_invoice("500", 10)
        p = self.pay("400")
        page = self.c.get(reverse("finance:payment_detail", args=[p.pk]))
        self.assertContains(page, "Save allocation")
        self.c.post(reverse("finance:payment_allocate", args=[p.pk]), {f"inv_{a.pk}": "100", f"inv_{b.pk}": "300"})
        self.assertEqual((svc.invoice_balance(a), svc.invoice_balance(b)), (D("400.00"), D("200.00")))

    def test_over_allocation_rejected_and_nothing_saved(self):
        a, b = self.past_invoice("500", 40), self.past_invoice("500", 10)
        p = self.pay("400")
        r = self.c.post(reverse("finance:payment_allocate", args=[p.pk]), {f"inv_{a.pk}": "300", f"inv_{b.pk}": "300"}, follow=True)
        self.assertContains(r, "only 400.00 is left")
        self.assertEqual(Allocation.objects.count(), 0)
        r = self.c.post(reverse("finance:payment_allocate", args=[p.pk]), {f"inv_{a.pk}": "501"}, follow=True)
        self.assertContains(r, "More than the balance")
        self.assertEqual(Allocation.objects.count(), 0)
        self.c.post(reverse("finance:payment_allocate", args=[p.pk]), {}, follow=True)
        self.assertEqual(Allocation.objects.count(), 0)

    def test_reverse_flow(self):
        inv = self.past_invoice()
        p = self.pay("500", allocs=[(inv, D("500"))])
        r = self.c.post(reverse("finance:payment_reverse", args=[p.pk]), {"reason": ""}, follow=True)
        self.assertFalse(Payment.objects.get(pk=p.pk).is_reversed)
        self.c.post(reverse("finance:payment_reverse", args=[p.pk]), {"reason": "Bounced"})
        self.assertTrue(Payment.objects.get(pk=p.pk).is_reversed)
        self.assertEqual(svc.invoice_balance(inv), D("500.00"))
        page = self.c.get(reverse("finance:payment_detail", args=[p.pk]))
        self.assertContains(page, "Bounced")
        self.assertNotContains(page, "Save allocation")
        r = self.c.post(reverse("finance:payment_allocate", args=[p.pk]), {f"inv_{inv.pk}": "10"}, follow=True)
        self.assertEqual(Allocation.objects.count(), 1)

    def test_get_not_allowed_on_actions(self):
        p = self.pay("10")
        self.assertEqual(self.c.get(reverse("finance:payment_reverse", args=[p.pk])).status_code, 405)

    def test_payment_log_filters(self):
        inv = self.past_invoice()
        good = self.pay("100", allocs=[(inv, D("100"))])
        bad = self.pay("50", student=self.other)
        svc.reverse_payment(bad, "Error", self.officer)
        url = reverse("finance:payment_list")
        self.assertEqual({p.pk for p in self.c.get(url).context["page"]}, {good.pk, bad.pk})
        self.assertEqual([p.pk for p in self.c.get(url, {"state": "reversed"}).context["page"]], [bad.pk])
        self.assertEqual([p.pk for p in self.c.get(url, {"q": "Amy"}).context["page"]], [good.pk])
        self.assertEqual([p.pk for p in self.c.get(url, {"residence": self.residence.pk}).context["page"]], [good.pk])
        self.assertEqual(self.c.get(url).context["total"], D("100.00"))      # reversed one not counted

    def test_receipt_pdf(self):
        inv = self.past_invoice()
        p = self.pay("100", allocs=[(inv, D("100"))])
        svc.reverse_payment(p, "Dup")
        r = self.c.get(reverse("finance:receipt_pdf", args=[p.pk]))
        self.assertTrue(r.content.startswith(b"%PDF"))


class DepositScreens(ViewBase):
    def setUp(self):
        super().setUp()
        self.login(self.officer)
        self.ag = self.agreement(deposit="800")

    def test_full_flow_and_separation(self):
        r = self.c.post(reverse("finance:deposit_create"), {"agreement": self.ag.pk, "received_at": ""})
        d = Deposit.objects.get()
        self.assertRedirects(r, reverse("finance:deposit_detail", args=[d.pk]))
        self.assertEqual(d.deposit_status, Deposit.PENDING)
        self.c.post(reverse("finance:deposit_receive", args=[d.pk]), {"received_at": "2026-08-20"})
        item = InspectionItem.objects.create(agreement=self.ag, item_label="Chair", damage_cost=D("150"))
        self.c.post(reverse("finance:deposit_deduct", args=[d.pk]),
                    {"deduction_amount": "150", "deduction_reason": "Chair", "inspection_item": item.pk})
        self.c.post(reverse("finance:deposit_deduct", args=[d.pk]), {"deduction_amount": "50", "deduction_reason": "Cleaning"})
        page = self.c.get(reverse("finance:deposit_detail", args=[d.pk]))
        self.assertEqual(page.context["suggested"], D("600.00"))
        r = self.c.post(reverse("finance:deposit_close", args=[d.pk]), {"refund_amount": "650", "refund_date": "2027-07-05"}, follow=True)
        self.assertContains(r, "must equal")
        d.refresh_from_db(); self.assertEqual(d.deposit_status, Deposit.HELD)
        self.c.post(reverse("finance:deposit_close", args=[d.pk]), {"refund_amount": "600", "refund_date": "2027-07-05"})
        d.refresh_from_db(); self.assertEqual(d.deposit_status, Deposit.CLOSED)
        self.assertEqual(d.refund.decided_by, self.officer)
        self.assertEqual((Payment.objects.count(), Invoice.objects.count()), (0, 0))      # R11
        self.assertContains(self.c.get(reverse("finance:deposit_detail", args=[d.pk])), "No further changes")

    def test_closed_deposit_rejects_new_deduction(self):
        d = svc.open_deposit(self.ag, date(2026, 8, 20))
        svc.close_deposit(d, D("800"), date(2027, 7, 5))
        r = self.c.post(reverse("finance:deposit_deduct", args=[d.pk]), {"deduction_amount": "10", "deduction_reason": "x"}, follow=True)
        self.assertContains(r, "held deposit")
        self.assertEqual(d.deductions.count(), 0)

    def test_list_filter(self):
        d = svc.open_deposit(self.ag, date(2026, 8, 20))
        url = reverse("finance:deposit_list")
        self.assertEqual([x.pk for x in self.c.get(url, {"status": "held"}).context["page"]], [d.pk])
        self.assertEqual(len(self.c.get(url, {"status": "closed"}).context["page"]), 0)
        self.assertEqual([x.pk for x in self.c.get(url, {"q": "Amy"}).context["page"]], [d.pk])

    def test_candidates_exclude_agreements_with_deposit(self):
        svc.open_deposit(self.ag, date(2026, 8, 20))
        r = self.c.get(reverse("finance:deposit_create"))
        self.assertNotIn(self.ag, r.context["form"].fields["agreement"].queryset)


class ServiceHelpers(FinanceTestCase):
    def test_refresh_overdue_only_touches_unpaid_late(self):
        late = self.invoice("100", due=date(2026, 1, 1))
        part = self.invoice("100", due=date(2026, 1, 2))
        self.pay("10", allocs=[(part, D("10"))])
        future = self.invoice("100", due=date(2099, 1, 1))
        Invoice.objects.filter(pk=late.pk).update(invoice_status=Invoice.UPCOMING)   # simulate a stale status
        self.assertEqual(svc.refresh_overdue(date(2026, 6, 1)), 1)
        self.assertEqual(Invoice.objects.get(pk=late.pk).invoice_status, Invoice.OVERDUE)
        self.assertEqual(Invoice.objects.get(pk=part.pk).invoice_status, Invoice.PARTIAL)
        self.assertEqual(Invoice.objects.get(pk=future.pk).invoice_status, Invoice.UPCOMING)

    def test_auto_allocate_ignores_other_students_and_reversed(self):
        mine = self.invoice("100", due=date(2026, 1, 1))
        self.invoice("100", due=date(2026, 1, 1), student=self.other)
        p = self.pay("250")
        self.assertEqual(len(svc.auto_allocate(p)), 1)
        self.assertEqual(svc.payment_unallocated(p), D("150.00"))
        self.assertEqual(svc.invoice_balance(mine), D("0.00"))


class SeedScreensSmoke(ViewBase):
    def test_every_page_renders_on_seed_data(self):
        from finance.seed import seed_finance
        ag, _ = seed_finance(self.today)
        self.login(self.officer)
        inv, pay, dep = Invoice.objects.first(), Payment.objects.first(), Deposit.objects.first()
        for name, args in [("dashboard", []), ("invoice_list", []), ("invoice_detail", [inv.pk]), ("payment_list", []),
                           ("payment_create", []), ("payment_detail", [pay.pk]), ("deposit_list", []),
                           ("deposit_create", []), ("deposit_detail", [dep.pk])]:
            self.assertEqual(self.c.get(reverse(f"finance:{name}", args=args)).status_code, 200, name)
