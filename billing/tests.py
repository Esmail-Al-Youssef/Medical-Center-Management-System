"""
اختبارات تطبيق billing. تحذير معتاد: مكتوبة، غير مُشغَّلة فعلياً.
تُشغَّل عبر: python manage.py test billing
"""
import datetime
from uuid import uuid4
from decimal import Decimal

from django.test import TestCase

from patients.models import Patient

from .forms import InvoiceItemForm, PaymentForm
from .models import Invoice, InvoiceItem, Payment, PaymentMethod


class InvoiceCalculationTests(TestCase):
    """
    جوهر اختبارات هذا التطبيق: التحقق من دقة الحسابات المالية
    بـDecimal، وأن total_amount/total_paid/balance_due محسوبة
    ديناميكياً فعلياً من البيانات الحالية (وليست قيماً ثابتة).
    """

    def setUp(self):
        self.patient = Patient.objects.create(
            full_name="مريض الفوترة", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0531"
        )
        self.invoice = Invoice.objects.create(patient=self.patient)

    def test_total_amount_is_zero_with_no_items(self):
        self.assertEqual(self.invoice.total_amount, Decimal("0.00"))

    def test_total_amount_sums_items_correctly(self):
        InvoiceItem.objects.create(invoice=self.invoice, description="كشف", quantity=1, unit_price=Decimal("150.00"))
        InvoiceItem.objects.create(invoice=self.invoice, description="تحليل", quantity=2, unit_price=Decimal("50.00"))
        # 150.00 + (2 × 50.00) = 250.00
        self.assertEqual(self.invoice.total_amount, Decimal("250.00"))

    def test_balance_due_decreases_after_payment(self):
        InvoiceItem.objects.create(invoice=self.invoice, description="كشف", quantity=1, unit_price=Decimal("200.00"))
        Payment.objects.create(invoice=self.invoice, amount=Decimal("80.00"), method=PaymentMethod.CASH)
        self.assertEqual(self.invoice.total_paid, Decimal("80.00"))
        self.assertEqual(self.invoice.balance_due, Decimal("120.00"))

    def test_voided_payment_is_excluded_from_total_paid(self):
        """يتحقق أن دفعة ملغاة (is_voided=True) لا تُحتسَب في total_paid — جوهر قرار 'لا حذف، بل إلغاء موثَّق'."""
        InvoiceItem.objects.create(invoice=self.invoice, description="كشف", quantity=1, unit_price=Decimal("100.00"))
        payment = Payment.objects.create(invoice=self.invoice, amount=Decimal("100.00"), method=PaymentMethod.CASH)
        payment.is_voided = True
        payment.void_reason = "خطأ في الإدخال"
        payment.save()
        self.assertEqual(self.invoice.total_paid, Decimal("0.00"))
        self.assertEqual(self.invoice.balance_due, Decimal("100.00"))


class InvoiceItemFormTests(TestCase):
    def test_zero_unit_price_is_rejected(self):
        form = InvoiceItemForm(data={"description": "عنصر", "quantity": 1, "unit_price": "0.00"})
        self.assertFalse(form.is_valid())

    def test_negative_unit_price_is_rejected(self):
        form = InvoiceItemForm(data={"description": "عنصر", "quantity": 1, "unit_price": "-10.00"})
        self.assertFalse(form.is_valid())

    def test_positive_unit_price_is_valid(self):
        form = InvoiceItemForm(data={"description": "عنصر", "quantity": 1, "unit_price": "50.00"})
        self.assertTrue(form.is_valid())


class PaymentFormTests(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(
            full_name="مريض دفعة", birth_date=datetime.date(1985, 1, 1), gender="FEMALE", phone="0542"
        )
        self.invoice = Invoice.objects.create(patient=self.patient)
        InvoiceItem.objects.create(invoice=self.invoice, description="كشف", quantity=1, unit_price=Decimal("100.00"))

    def test_payment_form_requires_idempotency_key(self):
        form = PaymentForm(data={"amount": "50.00", "method": PaymentMethod.CASH}, invoice=self.invoice)
        self.assertFalse(form.is_valid())
        self.assertIn("idempotency_key", form.errors)

    def test_payment_form_accepts_a_valid_idempotency_key(self):
        form = PaymentForm(data={
            "amount": "100.00", "method": PaymentMethod.CASH,
            "idempotency_key": str(uuid4()),
        }, invoice=self.invoice)
        self.assertTrue(form.is_valid())

    def test_payment_form_defers_balance_check_to_locked_service(self):
        # قد يكون هذا POST إعادة محاولة بعد نجاح الطلب الأول؛ الخدمة تفحص المفتاح أولاً.
        form = PaymentForm(data={
            "amount": "150.00", "method": PaymentMethod.CASH,
            "idempotency_key": str(uuid4()),
        }, invoice=self.invoice)
        self.assertTrue(form.is_valid())


class PaymentAdminDeletionTests(TestCase):
    def test_payment_admin_has_delete_permission_disabled(self):
        """
        يتحقق برمجياً من أن PaymentAdmin.has_delete_permission() تُعيد
        False دائماً، بدل الاعتماد فقط على القراءة البصرية للكود
        (الدورة 68) — اختبار فعلي للسلوك، وليس للكود المصدري.
        """
        from django.contrib.admin.sites import site

        payment_admin = site._registry[Payment]
        self.assertFalse(payment_admin.has_delete_permission(request=None))


class BillingAccessTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.admin = User.objects.create_user(username="billing_admin", password="StrongPass123!", role=UserRole.ADMIN)
        self.accountant = User.objects.create_user(username="billing_accountant", password="StrongPass123!", role=UserRole.ACCOUNTANT)
        self.receptionist = User.objects.create_user(username="billing_reception", password="StrongPass123!", role=UserRole.RECEPTIONIST)
        self.patient = Patient.objects.create(full_name="مريض صلاحيات", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0500")
        self.invoice = Invoice.objects.create(patient=self.patient)

    def test_financial_report_is_for_accountant_and_admin(self):
        from django.urls import reverse
        from django.test import Client
        client = Client()
        client.force_login(self.accountant)
        self.assertEqual(client.get(reverse("billing:financial_report")).status_code, 200)
        client.force_login(self.receptionist)
        self.assertEqual(client.get(reverse("billing:financial_report")).status_code, 403)

    def test_receptionist_invoice_detail_hides_financial_breakdown(self):
        from django.urls import reverse
        from django.test import Client
        client = Client()
        client.force_login(self.receptionist)
        response = client.get(reverse("billing:invoice_detail", kwargs={"pk": self.invoice.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_view_financial_details"])


class AtomicBillingServiceTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.user = User.objects.create_user(
            username="billing_service_user", password="StrongPass123!", role=UserRole.ACCOUNTANT
        )
        self.patient = Patient.objects.create(
            full_name="مريض الخدمة المالية", birth_date=datetime.date(1992, 2, 2), gender="MALE", phone="0555"
        )
        self.invoice = Invoice.objects.create(patient=self.patient)
        InvoiceItem.objects.create(
            invoice=self.invoice, description="خدمة", quantity=1, unit_price=Decimal("100.00")
        )

    def test_record_payment_updates_invoice_status(self):
        from .services import record_payment
        payment = record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("40.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("40.00"))
        self.assertEqual(self.invoice.status, "PARTIALLY_PAID")
        self.assertEqual(self.invoice.balance_due, Decimal("60.00"))
        from medical_records.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(model_name="Payment", object_id=str(payment.pk), action="CREATE").exists())

    def test_service_rejects_payment_above_current_balance(self):
        from django.core.exceptions import ValidationError
        from .services import record_payment
        record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("70.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        with self.assertRaises(ValidationError):
            record_payment(
                invoice_id=self.invoice.pk, amount=Decimal("40.00"),
                method=PaymentMethod.CASH, recorded_by=self.user,
            )
        self.assertEqual(self.invoice.payments.count(), 1)

    def test_void_payment_preserves_record_and_restores_balance(self):
        from .services import record_payment, void_payment
        payment = record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("100.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        void_payment(payment_id=payment.pk, reason="إدخال خاطئ", voided_by=self.user)
        payment.refresh_from_db()
        self.invoice.refresh_from_db()
        self.assertTrue(payment.is_voided)
        self.assertEqual(payment.void_reason, "إدخال خاطئ")
        self.assertEqual(self.invoice.payments.count(), 1)
        self.assertEqual(self.invoice.total_paid, Decimal("0.00"))
        self.assertEqual(self.invoice.balance_due, Decimal("100.00"))
        self.assertEqual(self.invoice.status, "UNPAID")
        from medical_records.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(model_name="Payment", object_id=str(payment.pk), action="UPDATE").exists())

    def test_void_requires_reason_and_cannot_be_repeated(self):
        from django.core.exceptions import ValidationError
        from .services import record_payment, void_payment
        payment = record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("20.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        with self.assertRaises(ValidationError):
            void_payment(payment_id=payment.pk, reason="   ", voided_by=self.user)
        void_payment(payment_id=payment.pk, reason="تصحيح", voided_by=self.user)
        with self.assertRaises(ValidationError):
            void_payment(payment_id=payment.pk, reason="إلغاء ثانٍ", voided_by=self.user)

    def test_void_payment_voids_cash_movement_and_restores_expected_cash(self):
        from accounting.services import open_cash_session
        from billing.services import record_payment, void_payment
        session = open_cash_session(user=self.user, opening_balance=Decimal("10.00"))
        payment = record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("25.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        session.refresh_from_db()
        self.assertEqual(session.expected_balance, Decimal("35.00"))
        movement = payment.cash_movement
        void_payment(payment_id=payment.pk, reason="تحصيل مسجل بالخطأ", voided_by=self.user)
        movement.refresh_from_db()
        session.refresh_from_db()
        self.assertTrue(movement.is_voided)
        self.assertEqual(session.expected_balance, Decimal("10.00"))

    def test_non_cash_payment_does_not_increase_physical_cash_session(self):
        from accounting.models import CashMovement
        from accounting.services import open_cash_session
        from billing.services import record_payment

        for method in (PaymentMethod.CARD, PaymentMethod.BANK_TRANSFER, PaymentMethod.INSURANCE):
            session = open_cash_session(user=self.user, opening_balance=Decimal("10.00")) if not hasattr(self, "session") else self.session
            self.session = session
            payment = record_payment(
                invoice_id=self.invoice.pk, amount=Decimal("10.00"),
                method=method, recorded_by=self.user,
            )
            self.assertFalse(CashMovement.objects.filter(payment=payment).exists())
            session.refresh_from_db()
            self.assertEqual(session.expected_balance, Decimal("10.00"))
            # Reuse the same open session in subsequent loop iterations.

    def test_record_payment_rejects_unknown_method(self):
        from django.core.exceptions import ValidationError
        from billing.services import record_payment
        with self.assertRaises(ValidationError):
            record_payment(
                invoice_id=self.invoice.pk, amount=Decimal("10.00"),
                method="UNRECOGNIZED", recorded_by=self.user,
            )
        self.assertEqual(self.invoice.payments.count(), 0)

    def test_cash_movement_creation_is_idempotent_for_same_payment(self):
        from accounting.services import open_cash_session, record_payment_cash_movement
        from billing.services import record_payment
        session = open_cash_session(user=self.user, opening_balance=Decimal("0.00"))
        payment = record_payment(
            invoice_id=self.invoice.pk, amount=Decimal("20.00"),
            method=PaymentMethod.CASH, recorded_by=self.user,
        )
        first = record_payment_cash_movement(payment=payment, user=self.user)
        second = record_payment_cash_movement(payment=payment, user=self.user)
        session.refresh_from_db()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(session.movements.filter(payment=payment).count(), 1)
        self.assertEqual(session.expected_balance, Decimal("20.00"))


class PaymentIdempotencyTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.user = User.objects.create_user(
            username="payment_idempotency_user", password="StrongPass123!", role=UserRole.ACCOUNTANT
        )
        self.patient = Patient.objects.create(
            full_name="مريض منع التكرار", birth_date=datetime.date(1993, 3, 3), gender="MALE", phone="0566"
        )
        self.invoice = Invoice.objects.create(patient=self.patient)
        InvoiceItem.objects.create(
            invoice=self.invoice, description="خدمة", quantity=1, unit_price=Decimal("100.00")
        )

    def test_replayed_payment_request_returns_original_payment(self):
        from billing.services import record_payment
        key = uuid4()
        first = record_payment(
            invoice_id=self.invoice.pk, amount="60.00", method=PaymentMethod.CASH,
            recorded_by=self.user, idempotency_key=key,
        )
        replay = record_payment(
            invoice_id=self.invoice.pk, amount="60.00", method=PaymentMethod.CASH,
            recorded_by=self.user, idempotency_key=key,
        )
        self.assertEqual(first.pk, replay.pk)
        self.assertEqual(Payment.objects.filter(invoice=self.invoice).count(), 1)

    def test_reusing_key_for_different_payment_is_rejected(self):
        from django.core.exceptions import ValidationError
        from billing.services import record_payment
        key = uuid4()
        record_payment(
            invoice_id=self.invoice.pk, amount="60.00", method=PaymentMethod.CASH,
            recorded_by=self.user, idempotency_key=key,
        )
        with self.assertRaises(ValidationError):
            record_payment(
                invoice_id=self.invoice.pk, amount="50.00", method=PaymentMethod.CASH,
                recorded_by=self.user, idempotency_key=key,
            )
        self.assertEqual(Payment.objects.filter(invoice=self.invoice).count(), 1)

    def test_reusing_key_for_another_invoice_is_rejected(self):
        from django.core.exceptions import ValidationError
        from billing.services import record_payment
        other_patient = Patient.objects.create(
            full_name="مريض آخر", birth_date=datetime.date(1994, 4, 4), gender="FEMALE", phone="0577"
        )
        other_invoice = Invoice.objects.create(patient=other_patient)
        InvoiceItem.objects.create(invoice=other_invoice, description="خدمة", quantity=1, unit_price=Decimal("100.00"))
        key = uuid4()
        record_payment(
            invoice_id=self.invoice.pk, amount="20.00", method=PaymentMethod.CASH,
            recorded_by=self.user, idempotency_key=key,
        )
        with self.assertRaises(ValidationError):
            record_payment(
                invoice_id=other_invoice.pk, amount="20.00", method=PaymentMethod.CASH,
                recorded_by=self.user, idempotency_key=key,
            )
        self.assertEqual(Payment.objects.count(), 1)


class FinancialReportTotalsTests(TestCase):
    def test_report_context_calculates_billed_and_outstanding_totals(self):
        from django.urls import reverse
        from django.test import Client
        from accounts.models import User, UserRole
        user = User.objects.create_user(username="billing_report_admin", password="Pass123!", role=UserRole.ADMIN)
        patient = Patient.objects.create(full_name="مريض تقرير مالي", birth_date=datetime.date(1991, 1, 1), gender="MALE", phone="0599")
        invoice = Invoice.objects.create(patient=patient)
        InvoiceItem.objects.create(invoice=invoice, description="كشف", quantity=2, unit_price=Decimal("75.00"))
        Payment.objects.create(invoice=invoice, amount=Decimal("50.00"), method=PaymentMethod.CASH)
        client = Client()
        client.force_login(user)
        response = client.get(reverse("billing:financial_report"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["billed_total"], Decimal("150.00"))
        self.assertEqual(response.context["outstanding_balance"], Decimal("100.00"))



class BillingServiceInputValidationTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.user = User.objects.create_user(username="billing_validation", password="StrongPass123!", role=UserRole.ACCOUNTANT)
        self.patient = Patient.objects.create(full_name="مريض تحقق المدخلات", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0599")
        self.invoice = Invoice.objects.create(patient=self.patient)
        InvoiceItem.objects.create(invoice=self.invoice, description="خدمة", quantity=1, unit_price=Decimal("100.00"))

    def test_payment_rejects_fractional_cent_and_non_finite_amounts(self):
        from django.core.exceptions import ValidationError
        from billing.services import record_payment
        for amount in ("1.001", "NaN", "Infinity", "100000000.00", True):
            with self.subTest(amount=amount):
                with self.assertRaises(ValidationError):
                    record_payment(invoice_id=self.invoice.pk, amount=amount, method=PaymentMethod.CASH, recorded_by=self.user)
        self.assertEqual(self.invoice.payments.count(), 0)

    def test_invoice_item_service_rejects_fractional_quantity_and_price_precision(self):
        from django.core.exceptions import ValidationError
        from billing.services import add_invoice_item
        for quantity, price in ((1.5, "2.00"), (True, "2.00"), (1, "2.001"), (1, "NaN"), (1, "100000000.00")):
            with self.subTest(quantity=quantity, price=price):
                with self.assertRaises(ValidationError):
                    add_invoice_item(invoice_id=self.invoice.pk, description="بند", quantity=quantity, unit_price=price)
        self.assertEqual(self.invoice.items.count(), 1)

    def test_invoice_item_service_accepts_valid_decimal_input(self):
        from billing.services import add_invoice_item
        item = add_invoice_item(invoice_id=self.invoice.pk, description=" تحليل ", quantity="2", unit_price="3.25")
        self.assertEqual(item.description, "تحليل")
        self.assertEqual(item.subtotal, Decimal("6.50"))
