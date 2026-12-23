from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounting.models import CashSession
from accounting.services import open_cash_session
from accounts.models import UserRole
from billing.models import Invoice
from core.branches import allowed_branches, main_branch
from core.models import Branch, Hospital
from patients.models import Patient

User = get_user_model()


def make(username, role, **extra):
    user = User(username=username, role=role, is_active=True, **extra)
    user.set_unusable_password()
    user.save()
    return user


class BranchBase(TestCase):
    def setUp(self):
        cache.clear()
        self.main = main_branch()
        self.admin = make("br_admin", UserRole.ADMIN)
        self.acc = make("br_acc", UserRole.ACCOUNTANT)


class SingleBranchTests(BranchBase):
    def test_main_branch_exists_once(self):
        self.assertEqual(Branch.objects.filter(is_main=True).count(), 1)

    def test_no_switcher_with_single_branch(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(response, "data-autosubmit")

    def test_second_main_branch_rejected(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="آخر", is_main=True)


class MultiBranchTests(BranchBase):
    def setUp(self):
        super().setUp()
        self.second = Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="فرع حلب", name_en="Aleppo")
        self.patient = Patient.objects.create(full_name="مريض فروع", birth_date="1990-01-01", gender="MALE", phone="0999000111")

    def test_allowed_branches_rules(self):
        self.assertEqual(len(allowed_branches(self.admin)), 2)
        self.assertEqual(allowed_branches(self.acc), [])  # بلا تعيين صريح مع أكثر من فرع = لا شيء (Fail Closed)
        self.acc.branches.add(self.second)
        self.assertEqual(allowed_branches(self.acc), [self.second])

    def test_cash_session_per_branch(self):
        open_cash_session(user=self.admin, opening_balance=Decimal("10"), branch=self.main)
        open_cash_session(user=self.admin, opening_balance=Decimal("10"), branch=self.second)
        self.assertEqual(CashSession.objects.filter(status=CashSession.Status.OPEN).count(), 2)
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            open_cash_session(user=self.admin, opening_balance=Decimal("1"), branch=self.second)

    def test_switch_branch_only_allowed(self):
        self.acc.branches.add(self.second)
        self.client.force_login(self.acc)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": self.main.pk})
        self.assertNotEqual(self.client.session.get("mc_branch"), self.main.pk)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": self.second.pk})
        self.assertEqual(self.client.session.get("mc_branch"), self.second.pk)

    def test_all_option_admin_only(self):
        self.client.force_login(self.acc)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        self.assertNotEqual(self.client.session.get("mc_branch"), "all")
        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        self.assertEqual(self.client.session.get("mc_branch"), "all")

    def test_switch_rejects_external_redirect(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("dashboard:switch_branch"), {"branch": self.second.pk, "next": "https://evil.example/"})
        self.assertEqual(response["Location"], reverse("dashboard:home"))

    def test_switcher_visible_with_two_branches(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard:home")), "data-autosubmit")

    def test_invoice_scoped_to_active_branch(self):
        inv_main = Invoice.objects.create(patient=self.patient, created_by=self.admin, branch=self.main)
        inv_second = Invoice.objects.create(patient=self.patient, created_by=self.admin, branch=self.second)
        self.acc.branches.add(self.second)
        self.client.force_login(self.acc)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": self.second.pk})
        self.assertEqual(self.client.get(reverse("billing:invoice_detail", args=[inv_main.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("billing:invoice_detail", args=[inv_second.pk])).status_code, 200)

    def test_invoice_stamped_with_active_branch_default_main(self):
        invoice = Invoice.objects.create(patient=self.patient, created_by=self.admin)
        self.assertEqual(invoice.branch_id, self.main.pk)


class BranchPagesTests(BranchBase):
    def test_staff_form_has_branches_only_when_multiple(self):
        from accounts.forms import StaffCreationForm

        self.assertNotIn("branches", StaffCreationForm(actor=self.admin).fields)
        Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="فرع ثان")
        self.assertIn("branches", StaffCreationForm(actor=self.admin).fields)
