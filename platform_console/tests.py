from core.test_utils import make_hospital
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from tenancy.models import HospitalMembership, MembershipRole
from django.utils import timezone
from django.urls import reverse

from accounts.models import UserRole
from django.test import override_settings, tag

from core.models import Branch, Hospital
from subscriptions.models import Plan, PlanPrice, Subscription, SubscriptionEvent, SubscriptionPayment
from tenancy.models import MembershipRole

User = get_user_model()
PW = "Str0ng-Pass-9x!"


def user(username, role=UserRole.ADMIN, **extra):
    u = User(username=username, role=role, is_active=True, **extra)
    u.set_password(PW)
    u.save()
    return u


class ConsoleAccessTests(TestCase):
    def setUp(self):
        self.owner = user("pc_owner", is_superuser=True)
        self.hospital = Hospital.objects.get(name="مركز طبي")
        self.manager = user("pc_mgr", is_branch_manager=True)
        self.manager.branches.set(Branch.objects.filter(hospital=self.hospital))
        self.rec = user("pc_rec", UserRole.RECEPTIONIST)

    def test_owner_sees_console(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("platform_console:overview")).status_code, 200)

    def test_manager_and_staff_are_refused(self):
        for u in (self.manager, self.rec):
            self.client.force_login(u)
            for name in ("overview", "plan_list", "plan_add"):
                self.assertEqual(self.client.get(reverse(f"platform_console:{name}")).status_code, 403)
            self.assertEqual(self.client.get(reverse("platform_console:wizard", args=[1])).status_code, 403)

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("platform_console:overview")).status_code, 302)


class WizardTests(TestCase):
    def setUp(self):
        self.owner = user("pw_owner", is_superuser=True)
        self.client.force_login(self.owner)

    def run_wizard(self, name="مستشفى الوزّان", username="wiz_mgr"):
        step = lambda n, data: self.client.post(reverse("platform_console:wizard", args=[n]), data)
        step(1, {"name": name, "governorate": "IDLIB", "address": "", "phone": "", "name_en": ""})
        step(2, {"username": username, "first_name": "أ", "last_name": "ب", "phone_number": "0999111222", "password1": PW, "password2": PW})
        step(3, {"branch_name": f"{name} - الرئيسي"})
        step(4, {"plan": ""})
        return step(5, {})

    def test_wizard_creates_everything_in_one_go(self):
        response = self.run_wizard()
        self.assertEqual(response.status_code, 302)
        hospital = Hospital.objects.get(name="مستشفى الوزّان")
        self.assertTrue(hospital.branches.filter(is_main=True).exists())
        manager = User.objects.get(username="wiz_mgr")
        self.assertTrue(manager.is_branch_manager)
        self.assertTrue(manager.must_change_password)
        self.assertEqual(manager.hospital_membership.role, MembershipRole.PRIMARY)
        self.assertEqual(manager.hospital_membership.hospital, hospital)
        self.assertEqual(list(manager.branches.all()), list(hospital.branches.all()))
        sub = Subscription.objects.get(hospital=hospital)
        self.assertEqual(sub.state(), "TRIAL")
        self.assertTrue(SubscriptionEvent.objects.filter(hospital=hospital, event="HOSPITAL_CREATED").exists())

    def _assert_nothing_persisted(self, name="مستشفى الوزّان", username="wiz_mgr"):
        self.assertFalse(Hospital.objects.filter(name=name).exists())
        self.assertFalse(Branch.objects.filter(name__startswith=name).exists())
        self.assertFalse(User.objects.filter(username=username).exists())

    def test_failure_at_each_creation_step_leaves_no_partial_data(self):
        from unittest import mock

        targets = {
            "branch": "platform_console.views.Branch.objects.create",
            "manager": "platform_console.views.User.save",
            "membership": "platform_console.views.HospitalMembership.objects.update_or_create",
            "event": "platform_console.views.SubscriptionEvent.record",
        }
        for label, target in targets.items():
            with self.subTest(step=label), mock.patch(target, side_effect=RuntimeError("boom")):
                response = self.run_wizard()
                self.assertEqual(response.status_code, 302)
                self._assert_nothing_persisted()

    def test_legacy_dashboard_path_cannot_create_hospital(self):
        before = Hospital.objects.count()
        response = self.client.post(reverse("dashboard:hospital_add"), {"name": "عبر القديم", "governorate": "IDLIB", "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Hospital.objects.count(), before)

    def test_nothing_created_before_confirmation(self):
        self.client.post(reverse("platform_console:wizard", args=[1]), {"name": "لن يُنشأ", "governorate": "IDLIB"})
        self.assertFalse(Hospital.objects.filter(name="لن يُنشأ").exists())

    def test_step_five_without_data_goes_back(self):
        response = self.client.get(reverse("platform_console:wizard", args=[5]))
        self.assertEqual(response.status_code, 302)

    def test_password_not_stored_raw_in_session(self):
        self.client.post(reverse("platform_console:wizard", args=[1]), {"name": "س", "governorate": "IDLIB"})
        self.client.post(reverse("platform_console:wizard", args=[2]), {
            "username": "wiz2", "first_name": "أ", "last_name": "ب", "phone_number": "0999333444", "password1": PW, "password2": PW})
        self.assertNotIn(PW, str(dict(self.client.session)))


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False, MCMS_PLAN_DAYS_MONTHLY=None, MCMS_PLAN_DAYS_YEARLY=None)
class PaymentFlowTests(TestCase):
    """دورة الدفع بلا أي مدة معتمدة في الإعدادات: المدة تُدخَل صراحةً أو تُرفض."""

    def setUp(self):
        self.owner = user("pf_owner", is_superuser=True)
        self.hospital = make_hospital()[0]
        self.branches = Branch.objects.filter(hospital=self.hospital)
        self.mgr = user("pf_mgr", is_branch_manager=True)
        HospitalMembership.objects.create(user=self.mgr, hospital=self.hospital, role=MembershipRole.PRIMARY)
        self.mgr.branches.set(self.branches)
        self.plan = Plan.objects.create(name="شهري", period="MONTHLY")
        PlanPrice.objects.create(plan=self.plan, currency="USD", amount=Decimal("40"))

    def _request_payment(self, **extra):
        self.client.force_login(self.mgr)
        data = {"plan": self.plan.pk, "currency": "USD", "reference": "HAWALA-1", "note": ""}
        data.update(extra)
        response = self.client.post(reverse("subscriptions:my_subscription"), data)
        self.assertEqual(response.status_code, 302)
        return SubscriptionPayment.objects.latest("pk")

    def _decide(self, payment, **data):
        self.client.force_login(self.owner)
        return self.client.post(reverse("platform_console:payment_decision", args=[payment.pk, "confirm"]), data, follow=True)

    def test_confirm_without_days_is_refused_when_no_policy(self):
        payment = self._request_payment()
        self.assertEqual(payment.status, "PENDING")
        self.assertEqual(payment.amount, Decimal("40"))
        # المدير لا يؤكد
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.post(reverse("platform_console:payment_decision", args=[payment.pk, "confirm"])).status_code, 403)
        before = Subscription.objects.get(hospital=self.hospital).paid_until
        response = self._decide(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "PENDING")
        self.assertEqual(Subscription.objects.get(hospital=self.hospital).paid_until, before)
        self.assertContains(response, "مدة الاشتراك غير معتمدة")

    def test_confirm_with_explicit_days_extends_once_and_logs_source(self):
        payment = self._request_payment()
        self._decide(payment, days="45")
        payment.refresh_from_db()
        self.assertEqual(payment.status, "CONFIRMED")
        sub = Subscription.objects.get(hospital=self.hospital)
        self.assertAlmostEqual((sub.paid_until - timezone.now()).days, 45, delta=1)
        self.assertTrue(SubscriptionEvent.objects.filter(hospital=self.hospital, event="PAYMENT_CONFIRMED", details__contains="مدخلة من المالك").exists())
        end = sub.paid_until
        self._decide(payment, days="45")  # تكرار الطلب
        self.assertEqual(Subscription.objects.get(hospital=self.hospital).paid_until, end)

    def test_invalid_days_values_refused(self):
        payment = self._request_payment()
        for bad in ("0", "-5", "abc", "99999"):
            self._decide(payment, days=bad)
            payment.refresh_from_db()
            self.assertEqual(payment.status, "PENDING", bad)

    def test_manager_cannot_force_price_or_currency(self):
        payment = self._request_payment(amount="1", price="1", currency="USD")
        self.assertEqual((payment.amount, payment.currency), (Decimal("40"), "USD"))
        self.plan_price_before = PlanPrice.objects.get(plan=self.plan, currency="USD").amount
        self._request_payment(plan_price="1", amount="0.01")
        self.assertEqual(PlanPrice.objects.get(plan=self.plan, currency="USD").amount, Decimal("40"))
        # لا تحويل تلقائي: عملة بلا سعر معتمد تُرفض
        count = SubscriptionPayment.objects.count()
        self.client.force_login(self.mgr)
        self.client.post(reverse("subscriptions:my_subscription"), {"plan": self.plan.pk, "currency": "SYP", "reference": "x", "amount": "100"})
        self.assertEqual(SubscriptionPayment.objects.count(), count)

    @override_settings(MCMS_PLAN_DAYS_MONTHLY=31)
    def test_configured_duration_is_used(self):
        payment = self._request_payment()
        self._decide(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "CONFIRMED")
        sub = Subscription.objects.get(hospital=self.hospital)
        self.assertAlmostEqual((sub.paid_until - timezone.now()).days, 31, delta=1)
        self.assertTrue(SubscriptionEvent.objects.filter(hospital=self.hospital, event="PAYMENT_CONFIRMED", details__contains="مهيّأة للباقة").exists())

    def test_currency_without_price_rejected(self):
        self.client.force_login(self.mgr)
        self.client.post(reverse("subscriptions:my_subscription"), {"plan": self.plan.pk, "currency": "SYP", "reference": "x"})
        self.assertFalse(SubscriptionPayment.objects.exists())

    def test_plan_form_saves_both_prices(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("platform_console:plan_add"), {
            "name": "سنوي", "period": "YEARLY", "description": "", "is_active": "on", "price_usd": "400", "price_syp": "5000000"})
        plan = Plan.objects.get(name="سنوي")
        self.assertEqual(plan.prices.count(), 2)

    def test_owner_switch_sets_hospital_context(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("platform_console:switch", args=[self.hospital.pk]))
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.session.get("mc_hospital"), self.hospital.pk)

    def test_suspend_makes_read_only(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("platform_console:suspend", args=[self.hospital.pk]))
        self.assertTrue(Subscription.objects.get(hospital=self.hospital).is_read_only())


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class OwnerNoClinicalAccessTests(TestCase):
    """مالك المنصة (V5) بلا مستشفى مختار: لا بيانات؛ تحويل للوحة المنصة (Fail Closed)."""

    def setUp(self):
        self.owner = user("pc_owner_strict", is_superuser=True)

    def test_owner_without_context_redirected_from_clinical_pages(self):
        self.client.force_login(self.owner)
        for name in ("patients:patient_list", "appointments:appointment_list", "billing:invoice_list"):
            self.assertRedirects(self.client.get(reverse(name)), reverse("platform_console:overview"), fetch_redirect_response=False)

    def test_owner_home_redirects_to_console(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("platform_console:overview"), fetch_redirect_response=False)
