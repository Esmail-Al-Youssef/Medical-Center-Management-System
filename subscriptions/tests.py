from core.test_utils import make_hospital
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings, tag
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserRole
from core.models import Branch, Hospital

from subscriptions.guard import HospitalReadOnly
from subscriptions.models import (
    GRACE_DAYS, TRIAL_DAYS, Plan, PlanPrice, State, Subscription, SubscriptionEvent, SubscriptionPayment,
)

User = get_user_model()


def make_user(username, role=UserRole.RECEPTIONIST, **extra):
    user = User(username=username, role=role, is_active=True, **extra)
    user.set_password("Aa123456!x")
    user.save()
    return user


class SubscriptionStateTests(TestCase):
    def setUp(self):
        self.hospital = Hospital.objects.create(name="مستشفى الاشتراكات")
        self.sub = Subscription.objects.get(hospital=self.hospital)

    def test_new_hospital_starts_a_trial(self):
        self.assertEqual(self.sub.state(), State.TRIAL)
        self.assertTrue(SubscriptionEvent.objects.filter(hospital=self.hospital, event="TRIAL_STARTED").exists())

    def test_trial_can_only_be_used_once(self):
        with self.assertRaises(ValidationError):
            self.sub.start_trial()

    def test_trial_then_grace_then_read_only(self):
        start = self.sub.trial_started_at
        self.assertEqual(self.sub.state(start + datetime.timedelta(days=TRIAL_DAYS, hours=-1)), State.TRIAL)
        self.assertEqual(self.sub.state(start + datetime.timedelta(days=TRIAL_DAYS + 1)), State.GRACE)
        self.assertEqual(self.sub.state(start + datetime.timedelta(days=TRIAL_DAYS + GRACE_DAYS + 1)), State.READ_ONLY)

    def test_paid_then_grace_then_read_only(self):
        now = timezone.now()
        self.sub.paid_until = now + datetime.timedelta(days=5)
        self.assertEqual(self.sub.state(now), State.ACTIVE)
        self.assertEqual(self.sub.state(now + datetime.timedelta(days=6)), State.GRACE)
        self.assertEqual(self.sub.state(now + datetime.timedelta(days=5 + GRACE_DAYS + 1)), State.READ_ONLY)

    def test_manual_suspension_is_read_only(self):
        self.sub.suspended = True
        self.assertTrue(self.sub.is_read_only())


class PaymentTests(TestCase):
    def setUp(self):
        self.hospital = Hospital.objects.create(name="مستشفى الدفعات")
        self.sub = Subscription.objects.get(hospital=self.hospital)
        self.plan = Plan.objects.create(name="شهري", period="MONTHLY")
        PlanPrice.objects.create(plan=self.plan, currency="USD", amount=Decimal("50"))
        PlanPrice.objects.create(plan=self.plan, currency="SYP", amount=Decimal("700000"))
        self.owner = make_user("sub_owner", UserRole.ADMIN, is_superuser=True)
        self.payment = SubscriptionPayment.objects.create(
            subscription=self.sub, plan=self.plan, currency="USD", amount=Decimal("50"), reference="R1"
        )

    def test_currencies_are_independent(self):
        self.assertEqual(self.plan.prices.count(), 2)

    def test_only_owner_confirms(self):
        manager = make_user("sub_mgr", UserRole.ADMIN, is_branch_manager=True)
        with self.assertRaises(PermissionError):
            self.payment.confirm(manager)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "PENDING")

    def test_confirm_extends_once(self):
        self.payment.confirm(self.owner, days=30)
        self.sub.refresh_from_db()
        first = self.sub.paid_until
        self.assertIsNotNone(first)
        with self.assertRaises(ValidationError):
            self.payment.confirm(self.owner, days=30)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.paid_until, first)

    def test_second_payment_extends_from_current_end(self):
        self.payment.confirm(self.owner, days=30)
        self.sub.refresh_from_db()
        end = self.sub.paid_until
        second = SubscriptionPayment.objects.create(subscription=self.sub, plan=self.plan, currency="SYP", amount=Decimal("700000"))
        second.confirm(self.owner, days=30)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.paid_until, end + datetime.timedelta(days=30))

    def test_rejected_payment_does_not_extend(self):
        self.payment.reject(self.owner)
        self.sub.refresh_from_db()
        self.assertIsNone(self.sub.paid_until)
        with self.assertRaises(ValidationError):
            self.payment.confirm(self.owner, days=30)

    @override_settings(MCMS_PLAN_DAYS_MONTHLY=31)
    def test_configured_duration_is_used_when_no_days_given(self):
        self.payment.confirm(self.owner)
        self.sub.refresh_from_db()
        self.assertAlmostEqual((self.sub.paid_until - timezone.now()).days, 31, delta=1)

    def test_events_are_append_only(self):
        event = SubscriptionEvent.objects.filter(hospital=self.hospital).first()
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()


class ReadOnlyEnforcementTests(TestCase):
    def setUp(self):
        self.hospital = Hospital.objects.get(name="مركز طبي")
        self.branch = Branch.objects.filter(hospital=self.hospital, is_main=True).first()
        self.user = make_user("ro_reception", UserRole.RECEPTIONIST)
        self.user.branches.add(self.branch)
        self.sub = Subscription.objects.get(hospital=self.hospital)
        self.sub.paid_until = timezone.now() - datetime.timedelta(days=GRACE_DAYS + 2)
        self.sub.save()
        self.client.force_login(self.user)

    def test_state_is_read_only(self):
        self.assertTrue(self.sub.is_read_only())

    def test_reads_allowed_writes_blocked_in_ui(self):
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 200)
        response = self.client.post(reverse("patients:patient_add"), {"full_name": "x"})
        self.assertEqual(response.status_code, 403)

    def test_logout_still_allowed(self):
        self.assertNotEqual(self.client.post(reverse("accounts:logout")).status_code, 403)

    def test_model_guard_blocks_background_writes(self):
        from subscriptions.guard import block_write, set_read_only_hospitals

        set_read_only_hospitals([self.hospital.pk])
        try:
            class Fake:
                branch_id = self.branch.pk

            with self.assertRaises(HospitalReadOnly):
                block_write(None, Fake())
        finally:
            set_read_only_hospitals(())

    def test_active_hospital_can_write(self):
        self.sub.paid_until = timezone.now() + datetime.timedelta(days=3)
        self.sub.save()
        response = self.client.post(reverse("patients:patient_add"), {"full_name": "x"})
        self.assertNotEqual(response.status_code, 403)


@tag("strict")
class CentralSqlGuardTests(TestCase):
    """الحارس المركزي على مستوى SQL: يغطي update/bulk_create/bulk_update/delete دون الاعتماد على Signals."""

    def setUp(self):
        from patients.models import Patient

        self.Patient = Patient
        self.hospital = make_hospital()[0]
        self.branch = Branch.objects.filter(hospital=self.hospital, is_main=True).first()
        self.patient = Patient.objects.create(
            full_name="مريض الحارس", branch=self.branch, birth_date=datetime.date(1990, 1, 1),
            gender=Patient.Gender.MALE, phone="0500000777",
        )

    def test_queryset_update_bulk_and_delete_are_blocked(self):
        from subscriptions.guard import HospitalReadOnly, read_only_scope

        from django.db import transaction

        with read_only_scope():
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                self.Patient.objects.filter(pk=self.patient.pk).update(full_name="تعديل")
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                self.Patient.objects.filter(pk=self.patient.pk).delete()
            self.patient.full_name = "bulk"
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                self.Patient.objects.bulk_update([self.patient], ["full_name"])
            self.assertTrue(self.Patient.objects.filter(pk=self.patient.pk).exists())  # القراءة تعمل

    def test_bulk_create_raw_sql_and_save_are_blocked(self):
        from django.db import connection

        from subscriptions.guard import HospitalReadOnly, read_only_scope

        extra = self.Patient(full_name="جديد", branch=self.branch, hospital=self.hospital, birth_date=datetime.date(1991, 1, 1),
                             gender=self.Patient.Gender.MALE, phone="0500000778", medical_number="MC-RO-1")
        from django.db import transaction

        with read_only_scope():
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                self.Patient.objects.bulk_create([extra])
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(f"DELETE FROM {self.Patient._meta.db_table} WHERE id=%s", [self.patient.pk])
            self.patient.phone = "0500000000"
            with self.assertRaises(HospitalReadOnly), transaction.atomic():
                self.patient.save()
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.phone, "0500000777")

    def test_allowed_tables_still_writable(self):
        from subscriptions.guard import read_only_scope

        with read_only_scope():
            SubscriptionEvent.record(self.hospital, "NOTE", None, "تسجيل مسموح أثناء القراءة فقط")
        self.assertTrue(SubscriptionEvent.objects.filter(event="NOTE").exists())


    def test_db_trigger_blocks_cte_update_that_evades_regex(self):
        """طبقة قاعدة البيانات (مشغّلات PostgreSQL) تمنع ما قد يفلت من فحص النص. يُتخطّى على غير PostgreSQL."""
        from django.db import connection, transaction

        if connection.vendor != "postgresql":
            self.skipTest("المشغّلات تعمل على PostgreSQL فقط")
        from django.db.utils import DatabaseError

        table = self.Patient._meta.db_table
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("SELECT set_config('mcms.read_only','on',true)")
                    cur.execute(f"WITH x AS (SELECT 1) UPDATE {table} SET full_name='x' WHERE id=%s", [self.patient.pk])
        self.patient.refresh_from_db()
        self.assertNotEqual(self.patient.full_name, "x")


@tag("strict")
class SubscriptionPolicyTests(TestCase):
    def setUp(self):
        self.hospital = Hospital.objects.create(name="مستشفى السياسة")
        self.sub = Subscription.objects.get(hospital=self.hospital)
        self.owner = make_user("pol_owner", UserRole.ADMIN, is_superuser=True)
        self.plan = Plan.objects.create(name="باقة", period="MONTHLY")
        self.payment = SubscriptionPayment.objects.create(
            subscription=self.sub, plan=self.plan, currency="USD", amount=Decimal("10"))

    def test_needs_review_has_priority_over_trial_and_paid(self):
        self.sub.paid_until = timezone.now() + datetime.timedelta(days=30)
        self.sub.needs_review = True
        self.assertEqual(self.sub.state(), State.READ_ONLY)

    @override_settings(MCMS_PLAN_DAYS_MONTHLY=None, MCMS_PLAN_DAYS_YEARLY=None)
    def test_confirm_refused_without_approved_duration(self):
        with self.assertRaises(ValidationError):
            self.payment.confirm(self.owner)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "PENDING")
        self.sub.refresh_from_db()
        self.assertIsNone(self.sub.paid_until)

    @override_settings(MCMS_PLAN_DAYS_MONTHLY=None, MCMS_PLAN_DAYS_YEARLY=None)
    def test_owner_entered_days_are_used_and_logged(self):
        self.payment.confirm(self.owner, days=45)
        self.sub.refresh_from_db()
        self.assertAlmostEqual((self.sub.paid_until - timezone.now()).days, 45, delta=1)
        self.assertTrue(SubscriptionEvent.objects.filter(hospital=self.hospital, event="PAYMENT_CONFIRMED", details__contains="45").exists())
