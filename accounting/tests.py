from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
from accounts.models import User, UserRole
from .models import CashSession, CashMovement
from .services import open_cash_session, record_expense, close_cash_session


class CashSessionServiceTests(TestCase):
    def setUp(self):
        self.accountant = User.objects.create_user(username="cash_accountant", password="test-pass-123", role=UserRole.ACCOUNTANT)
        self.receptionist = User.objects.create_user(username="cash_reception", password="test-pass-123", role=UserRole.RECEPTIONIST)

    def test_only_one_open_session(self):
        open_cash_session(user=self.accountant, opening_balance=Decimal("100.00"))
        with self.assertRaises(ValidationError):
            open_cash_session(user=self.accountant, opening_balance=Decimal("0.00"))

    def test_expense_reduces_expected_cash_and_close_records_count(self):
        session = open_cash_session(user=self.accountant, opening_balance=Decimal("100.00"))
        record_expense(session_id=session.pk, user=self.accountant, category="قرطاسية", description="ورق", amount=Decimal("15.00"))
        session.refresh_from_db()
        self.assertEqual(session.expected_balance, Decimal("85.00"))
        close_cash_session(session_id=session.pk, user=self.accountant, counted_balance=Decimal("84.50"))
        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.Status.CLOSED)
        self.assertEqual(session.closing_balance, Decimal("84.50"))

    def test_reception_cannot_open_cash_session(self):
        with self.assertRaises(ValidationError):
            open_cash_session(user=self.receptionist)

    def test_expense_cannot_be_recorded_after_close(self):
        session = open_cash_session(user=self.accountant)
        close_cash_session(session_id=session.pk, user=self.accountant, counted_balance=Decimal("0.00"))
        with self.assertRaises(ValidationError):
            record_expense(session_id=session.pk, user=self.accountant, category="x", description="y", amount=Decimal("1.00"))


class SupplierPayableWorkflowTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from pharmacy.models import Medication, PurchaseOrder, PurchaseOrderItem, Supplier
        from pharmacy.services import receive_purchase_order
        self.accountant = User.objects.create_user(username="payable_accountant", password="test-pass-123", role=UserRole.ACCOUNTANT)
        self.pharmacist = User.objects.create_user(username="payable_pharmacist", password="test-pass-123", role=UserRole.PHARMACIST)
        supplier = Supplier.objects.create(name="مورد ذمم اختباري")
        medication = Medication.objects.create(code="PAY-001", name="دواء ذمم")
        order = PurchaseOrder.objects.create(supplier=supplier, created_by=self.pharmacist)
        PurchaseOrderItem.objects.create(
            order=order, medication=medication, batch_number="PAY-BATCH",
            expiry_date=timezone.localdate() + timedelta(days=120), quantity=10,
            unit_cost=Decimal("3.50"),
        )
        receive_purchase_order(order_id=order.pk, received_by=self.pharmacist)
        self.bill = order.supplier_bill

    def test_receipt_creates_one_supplier_bill_for_purchase_order(self):
        from accounting.services import create_supplier_bill_from_purchase_order
        bill = create_supplier_bill_from_purchase_order(order_id=self.bill.purchase_order_id, created_by=self.pharmacist)
        self.assertEqual(bill.pk, self.bill.pk)
        self.assertEqual(bill.total_amount, Decimal("35.00"))

    def test_settlement_updates_payable_and_cash_movement(self):
        from accounting.services import open_cash_session, record_supplier_settlement
        session = open_cash_session(user=self.accountant, opening_balance=Decimal("50.00"))
        settlement = record_supplier_settlement(bill_id=self.bill.pk, amount=Decimal("20.00"), user=self.accountant)
        self.bill.refresh_from_db()
        session.refresh_from_db()
        self.assertEqual(self.bill.status, self.bill.Status.PARTIAL)
        self.assertEqual(self.bill.balance_due, Decimal("15.00"))
        self.assertEqual(session.expected_balance, Decimal("30.00"))
        self.assertEqual(settlement.cash_movement.direction, CashMovement.Direction.OUT)

    def test_settlement_cannot_exceed_payable_or_cash(self):
        from accounting.services import open_cash_session, record_supplier_settlement
        open_cash_session(user=self.accountant, opening_balance=Decimal("10.00"))
        with self.assertRaises(ValidationError):
            record_supplier_settlement(bill_id=self.bill.pk, amount=Decimal("11.00"), user=self.accountant)
        with self.assertRaises(ValidationError):
            record_supplier_settlement(bill_id=self.bill.pk, amount=Decimal("36.00"), user=self.accountant)
        self.assertEqual(self.bill.settlements.count(), 0)


class AccountingMoneyValidationTests(TestCase):
    def setUp(self):
        self.accountant = User.objects.create_user(
            username="cash_validation_accountant", password="test-pass-123", role=UserRole.ACCOUNTANT
        )

    def test_opening_balance_rejects_invalid_decimal_inputs(self):
        for value in (True, "NaN", "Infinity", "1.001", "1000000000000.00", "not-money"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    open_cash_session(user=self.accountant, opening_balance=value)
        self.assertFalse(CashSession.objects.exists())

    def test_opening_balance_accepts_zero_and_valid_amount(self):
        session = open_cash_session(user=self.accountant, opening_balance="0.00")
        self.assertEqual(session.opening_balance, Decimal("0.00"))

    def test_expense_rejects_non_finite_and_over_precision_amounts(self):
        session = open_cash_session(user=self.accountant, opening_balance=Decimal("100.00"))
        for value in (True, "NaN", "Infinity", "1.001", "1000000000000.00", "invalid"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    record_expense(
                        session_id=session.pk, user=self.accountant,
                        category="اختبار", description="قيمة غير صالحة", amount=value,
                    )
        self.assertFalse(session.expenses.exists())

    def test_close_rejects_non_finite_and_over_precision_counted_balance(self):
        session = open_cash_session(user=self.accountant, opening_balance=Decimal("0.00"))
        for value in (True, "NaN", "Infinity", "1.001", "1000000000000.00"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    close_cash_session(session_id=session.pk, user=self.accountant, counted_balance=value)
        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.Status.OPEN)


class ExpenseTextValidationTests(TestCase):
    def setUp(self):
        self.accountant = User.objects.create_user(
            username="expense_text_validation", password="test-pass-123", role=UserRole.ACCOUNTANT
        )
        self.session = open_cash_session(user=self.accountant, opening_balance=Decimal("100.00"))

    def test_expense_rejects_missing_blank_and_oversized_text_before_writing(self):
        invalid_values = (
            (None, "وصف صالح"),
            ("   ", "وصف صالح"),
            ("س" * 101, "وصف صالح"),
            ("تصنيف صالح", None),
            ("تصنيف صالح", "   "),
            ("تصنيف صالح", "و" * 256),
        )
        for category, description in invalid_values:
            with self.subTest(category=category, description=description):
                with self.assertRaises(ValidationError):
                    record_expense(
                        session_id=self.session.pk, user=self.accountant,
                        category=category, description=description, amount=Decimal("5.00"),
                    )
        self.assertEqual(self.session.expenses.count(), 0)
        self.assertEqual(self.session.movements.count(), 0)

    def test_expense_trims_valid_text(self):
        expense = record_expense(
            session_id=self.session.pk, user=self.accountant,
            category="  قرطاسية  ", description="  شراء ورق  ", amount=Decimal("5.00"),
        )
        self.assertEqual(expense.category, "قرطاسية")
        self.assertEqual(expense.description, "شراء ورق")
