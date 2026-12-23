from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User, UserRole
from medical_records.models import AuditLog
from patients.models import Patient
from .models import Medication, Prescription, StockBatch, StockMovement
from .services import create_prescription, dispense_prescription_item, receive_stock


class PharmacyWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pharmacist", password="SafePass123!", role=UserRole.PHARMACIST)
        self.doctor = User.objects.create_user(username="doctor_rx", password="SafePass123!", role=UserRole.DOCTOR)
        self.patient = Patient.objects.create(full_name="مريض تجريبي", birth_date=timezone.localdate() - timedelta(days=9000), gender="MALE", phone="0000000")
        self.medication = Medication.objects.create(code="MED-001", name="دواء اختباري", unit="قرص", sale_price=Decimal("4.00"))

    def test_receive_stock_and_audit(self):
        batch = receive_stock(medication_id=self.medication.pk, batch_number="B-001", expiry_date=timezone.localdate() + timedelta(days=90), quantity=20, purchase_unit_cost=Decimal("1.25"), received_by=self.user)
        self.assertEqual(batch.quantity, 20)
        self.assertEqual(self.medication.available_quantity, 20)
        self.assertTrue(AuditLog.objects.filter(model_name="StockBatch", object_id=str(batch.pk)).exists())
        movement = StockMovement.objects.get(batch=batch)
        self.assertEqual((movement.movement_type, movement.direction, movement.quantity, movement.recorded_by_id), (StockMovement.MovementType.RECEIPT, StockMovement.Direction.IN, 20, self.user.pk))

    def test_stock_movement_is_immutable_through_instance_and_queryset_orm(self):
        batch = receive_stock(
            medication_id=self.medication.pk, batch_number="IMMUTABLE-B",
            expiry_date=timezone.localdate() + timedelta(days=90), quantity=7,
            purchase_unit_cost=Decimal("1.00"), received_by=self.user,
        )
        movement = StockMovement.objects.get(batch=batch)

        movement.quantity = 99
        with self.assertRaises(ValidationError):
            movement.save()
        with self.assertRaises(ValidationError):
            movement.delete()
        with self.assertRaises(ValidationError):
            StockMovement.objects.filter(pk=movement.pk).update(quantity=99)
        with self.assertRaises(ValidationError):
            StockMovement.objects.filter(pk=movement.pk).delete()

        movement.refresh_from_db()
        self.assertEqual(movement.quantity, 7)
        self.assertEqual(batch.__class__.objects.get(pk=batch.pk).quantity, 7)

    @skipUnless(connection.vendor == "postgresql", "يتطلب PostgreSQL فعلياً لاختبار Trigger سجل المخزون")
    def test_stock_movement_is_immutable_even_through_direct_sql(self):
        batch = receive_stock(
            medication_id=self.medication.pk, batch_number="SQL-IMMUTABLE-B",
            expiry_date=timezone.localdate() + timedelta(days=90), quantity=7,
            purchase_unit_cost=Decimal("1.00"), received_by=self.user,
        )
        movement = StockMovement.objects.get(batch=batch)
        table = connection.ops.quote_name(StockMovement._meta.db_table)

        # A nested savepoint keeps the surrounding TestCase transaction usable
        # after PostgreSQL rejects each direct-SQL mutation.
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"UPDATE {table} SET quantity = %s WHERE id = %s",
                        [99, movement.pk],
                    )

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"DELETE FROM {table} WHERE id = %s", [movement.pk]
                    )

        movement.refresh_from_db()
        self.assertEqual(movement.quantity, 7)
        self.assertTrue(StockMovement.objects.filter(pk=movement.pk).exists())

    def test_expired_batch_rejected(self):
        with self.assertRaises(ValidationError):
            receive_stock(medication_id=self.medication.pk, batch_number="OLD", expiry_date=timezone.localdate(), quantity=10, purchase_unit_cost=Decimal("1.00"), received_by=self.user)

    def test_receive_stock_rejects_integer_field_overflow_without_mutation(self):
        batch = StockBatch.objects.create(
            medication=self.medication, batch_number="MAX-STOCK",
            expiry_date=timezone.localdate() + timedelta(days=90),
            quantity=2_147_483_647, purchase_unit_cost=Decimal("1.00"),
        )
        with self.assertRaises(ValidationError):
            receive_stock(
                medication_id=self.medication.pk, batch_number="MAX-STOCK",
                expiry_date=batch.expiry_date, quantity=1,
                purchase_unit_cost=Decimal("1.00"), received_by=self.user,
            )
        batch.refresh_from_db()
        self.assertEqual(batch.quantity, 2_147_483_647)

    def test_receive_stock_rejects_missing_or_unauthorized_actor(self):
        common = {
            "medication_id": self.medication.pk,
            "batch_number": "UNAUTHORIZED-BATCH",
            "expiry_date": timezone.localdate() + timedelta(days=90),
            "quantity": 5,
            "purchase_unit_cost": Decimal("1.00"),
        }
        with self.assertRaises(ValidationError):
            receive_stock(**common, received_by=None)
        with self.assertRaises(ValidationError):
            receive_stock(**common, received_by=self.doctor)
        self.assertEqual(StockBatch.objects.count(), 0)

    def test_dispense_uses_earliest_expiry_and_updates_stock(self):
        today = timezone.localdate()
        late = StockBatch.objects.create(medication=self.medication, batch_number="LATE", expiry_date=today + timedelta(days=120), quantity=10)
        early = StockBatch.objects.create(medication=self.medication, batch_number="EARLY", expiry_date=today + timedelta(days=30), quantity=4)
        prescription = create_prescription(patient=self.patient, prescribed_by=self.doctor, items=[{"medication_id": self.medication.pk, "dose": "قرص واحد", "frequency": "مرتين يومياً", "duration": "5 أيام", "quantity_prescribed": 6}])
        item = prescription.items.get()
        records = dispense_prescription_item(prescription_item_id=item.pk, quantity=6, dispensed_by=self.user)
        early.refresh_from_db(); late.refresh_from_db(); item.refresh_from_db(); prescription.refresh_from_db()
        self.assertEqual(early.quantity, 0)
        self.assertEqual(late.quantity, 8)
        self.assertEqual(item.quantity_dispensed, 6)
        self.assertEqual(prescription.status, Prescription.Status.DISPENSED)
        self.assertEqual(sum(record.quantity for record in records), 6)
        movements = StockMovement.objects.filter(dispense_record__in=records, movement_type=StockMovement.MovementType.DISPENSE, direction=StockMovement.Direction.OUT)
        self.assertEqual(movements.count(), len(records))
        self.assertEqual(sum(m.quantity for m in movements), 6)
        from billing.models import Invoice, InvoiceItem
        invoice = Invoice.objects.get(patient=self.patient)
        self.assertEqual(invoice.total_amount, Decimal("24.00"))
        self.assertEqual(InvoiceItem.objects.filter(invoice=invoice, source_key__startswith="pharmacy-dispense:").count(), len(records))

    def test_cannot_dispense_more_than_prescribed_or_available(self):
        prescription = create_prescription(patient=self.patient, prescribed_by=self.doctor, items=[{"medication_id": self.medication.pk, "dose": "قرص", "frequency": "يومياً", "duration": "3 أيام", "quantity_prescribed": 3}])
        item = prescription.items.get()
        with self.assertRaises(ValidationError):
            dispense_prescription_item(prescription_item_id=item.pk, quantity=4, dispensed_by=self.user)
        self.assertEqual(StockBatch.objects.count(), 0)


class PharmacyPurchaseOrderTests(TestCase):
    def setUp(self):
        from .models import Supplier
        self.pharmacist = User.objects.create_user(username="pharm_po", password="SafePass123!", role=UserRole.PHARMACIST)
        self.supplier = Supplier.objects.create(name="مورد تجريبي", phone="000000")
        self.medication = Medication.objects.create(code="PO-MED-01", name="دواء مشتريات", unit="علبة")

    def _items(self, batch="PO-BATCH-01"):
        return [{
            "medication_id": self.medication.pk,
            "batch_number": batch,
            "expiry_date": timezone.localdate() + timedelta(days=180),
            "quantity": 25,
            "unit_cost": Decimal("2.75"),
        }]

    def test_create_order_does_not_change_stock_until_receipt(self):
        from .services import create_purchase_order
        order = create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=self._items())
        self.assertEqual(order.status, "DRAFT")
        self.assertEqual(self.medication.available_quantity, 0)

    def test_receiving_order_creates_stock_once_and_audit(self):
        from .services import create_purchase_order, receive_purchase_order
        order = create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=self._items())
        batches = receive_purchase_order(order_id=order.pk, received_by=self.pharmacist)
        order.refresh_from_db()
        self.assertEqual(order.status, "RECEIVED")
        self.assertEqual(len(batches), 1)
        self.assertEqual(self.medication.available_quantity, 25)
        self.assertEqual(batches[0].supplier_id, self.supplier.pk)
        movement = StockMovement.objects.get(batch=batches[0])
        self.assertEqual(movement.movement_type, StockMovement.MovementType.PURCHASE_RECEIPT)
        self.assertEqual(movement.direction, StockMovement.Direction.IN)
        self.assertEqual(movement.quantity, 25)
        self.assertEqual(movement.purchase_order_item_id, order.items.get().pk)
        self.assertTrue(hasattr(order, "supplier_bill"))
        self.assertEqual(order.supplier_bill.total_amount, Decimal("68.75"))
        self.assertTrue(AuditLog.objects.filter(model_name="PurchaseOrder", object_id=str(order.pk)).exists())
        with self.assertRaises(ValidationError):
            receive_purchase_order(order_id=order.pk, received_by=self.pharmacist)
        self.assertEqual(self.medication.available_quantity, 25)

    def test_expired_order_line_prevents_receipt_without_partial_stock(self):
        from .models import PurchaseOrder, PurchaseOrderItem
        from .services import receive_purchase_order
        order = PurchaseOrder.objects.create(supplier=self.supplier, created_by=self.pharmacist)
        PurchaseOrderItem.objects.create(order=order, medication=self.medication, batch_number="EXPIRED-PO", expiry_date=timezone.localdate(), quantity=10, unit_cost=Decimal("1.00"))
        with self.assertRaises(ValidationError):
            receive_purchase_order(order_id=order.pk, received_by=self.pharmacist)
        self.assertEqual(StockBatch.objects.count(), 0)

    def test_non_pharmacist_cannot_create_purchase_order(self):
        from .services import create_purchase_order
        with self.assertRaises(ValidationError):
            create_purchase_order(supplier_id=self.supplier.pk, created_by=self.doctor_user(), items=self._items())

    def test_duplicate_batch_is_rejected_across_unreceived_purchase_orders(self):
        from .models import PurchaseOrder
        from .services import create_purchase_order
        first = create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=self._items())
        with self.assertRaises(ValidationError):
            create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=self._items())
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertEqual(first.items.count(), 1)
        self.assertEqual(StockBatch.objects.count(), 0)

    def test_purchase_order_rejects_fractional_quantity_without_truncation(self):
        from .models import PurchaseOrder
        from .services import create_purchase_order
        data = self._items()
        data[0]["quantity"] = Decimal("2.5")
        with self.assertRaises(ValidationError):
            create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=data)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_stock_receipt_rejects_fractional_quantity_without_truncation(self):
        with self.assertRaises(ValidationError):
            receive_stock(
                medication_id=self.medication.pk, batch_number="FRACTIONAL",
                expiry_date=timezone.localdate() + timedelta(days=90),
                quantity=Decimal("2.5"), purchase_unit_cost=Decimal("1.00"),
                received_by=self.pharmacist,
            )
        self.assertEqual(StockBatch.objects.count(), 0)

    def test_purchase_order_rejects_excess_decimal_precision(self):
        from .models import PurchaseOrder
        from .services import create_purchase_order
        data = self._items()
        data[0]["unit_cost"] = Decimal("2.751")
        with self.assertRaises(ValidationError):
            create_purchase_order(supplier_id=self.supplier.pk, created_by=self.pharmacist, items=data)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def doctor_user(self):
        return User.objects.create_user(username="doctor_po", password="SafePass123!", role=UserRole.DOCTOR)


class PharmacyBillingIntegrationTests(TestCase):
    def test_repeated_billing_call_for_same_dispense_returns_existing_item(self):
        from billing.services import add_pharmacy_dispense_item
        from billing.models import InvoiceItem
        from .models import DispenseRecord

        pharmacist = User.objects.create_user(
            username="pharm_idempotent", password="SafePass123!", role=UserRole.PHARMACIST
        )
        doctor = User.objects.create_user(
            username="doctor_idempotent", password="SafePass123!", role=UserRole.DOCTOR
        )
        patient = Patient.objects.create(
            full_name="مريض اختبار التكرار",
            birth_date=timezone.localdate() - timedelta(days=9000),
            gender="MALE", phone="0000099",
        )
        medication = Medication.objects.create(
            code="MED-IDEMPOTENT", name="دواء اختبار التكرار", unit="قرص", sale_price=Decimal("4.00")
        )
        prescription = create_prescription(
            patient=patient, prescribed_by=doctor,
            items=[{"medication_id": medication.pk, "dose": "قرص", "frequency": "يومياً",
                    "duration": "يوم واحد", "quantity_prescribed": 1}],
        )
        prescription_item = prescription.items.get()
        batch = StockBatch.objects.create(
            medication=medication, batch_number="IDEMPOTENT-B",
            expiry_date=timezone.localdate() + timedelta(days=90), quantity=1,
        )
        dispense = DispenseRecord.objects.create(
            prescription_item=prescription_item, batch=batch, quantity=1, dispensed_by=pharmacist
        )

        first = add_pharmacy_dispense_item(
            patient=patient, visit=None, dispense_record=dispense, medication=medication,
            quantity=1, unit_price=medication.sale_price, recorded_by=pharmacist,
        )
        second = add_pharmacy_dispense_item(
            patient=patient, visit=None, dispense_record=dispense, medication=medication,
            quantity=1, unit_price=medication.sale_price, recorded_by=pharmacist,
        )

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(InvoiceItem.objects.filter(source_key=f"pharmacy-dispense:{dispense.pk}").count(), 1)

    def test_dispensing_requires_explicit_sale_price(self):
        user = User.objects.create_user(username="pharm_unpriced", password="SafePass123!", role=UserRole.PHARMACIST)
        doctor = User.objects.create_user(username="doctor_unpriced", password="SafePass123!", role=UserRole.DOCTOR)
        patient = Patient.objects.create(full_name="مريض بلا سعر", birth_date=timezone.localdate() - timedelta(days=9000), gender="MALE", phone="0000001")
        medication = Medication.objects.create(code="MED-NOPRICE", name="دواء دون تسعير", unit="قرص", sale_price=Decimal("0.00"))
        batch = StockBatch.objects.create(medication=medication, batch_number="NOPRICE-B", expiry_date=timezone.localdate() + timedelta(days=60), quantity=5)
        prescription = create_prescription(patient=patient, prescribed_by=doctor, items=[{"medication_id": medication.pk, "dose": "قرص", "frequency": "يومياً", "duration": "يومان", "quantity_prescribed": 2}])
        item = prescription.items.get()
        with self.assertRaises(ValidationError):
            dispense_prescription_item(prescription_item_id=item.pk, quantity=1, dispensed_by=user)
        batch.refresh_from_db()
        self.assertEqual(batch.quantity, 5)

    def test_price_change_is_service_controlled_and_audited(self):
        from .services import set_medication_sale_price
        accountant = User.objects.create_user(username="pricing_accountant", password="SafePass123!", role=UserRole.ACCOUNTANT)
        medication = Medication.objects.create(code="MED-PRICE", name="دواء التسعير", sale_price=Decimal("2.00"))
        set_medication_sale_price(medication_id=medication.pk, sale_price=Decimal("3.25"), updated_by=accountant)
        medication.refresh_from_db()
        self.assertEqual(medication.sale_price, Decimal("3.25"))
        self.assertTrue(AuditLog.objects.filter(model_name="Medication", object_id=str(medication.pk)).exists())


class PurchaseOrderCancelTests(TestCase):
    def setUp(self):
        from .models import PurchaseOrder, Supplier
        from .services import create_purchase_order

        self.user = User.objects.create_user(username="po_pharm", password="SafePass123!", role=UserRole.PHARMACIST)
        supplier = Supplier.objects.create(name="مورد اختباري")
        med = Medication.objects.create(code="PO-1", name="دواء")
        self.order = create_purchase_order(
            supplier_id=supplier.pk, created_by=self.user,
            items=[{"medication_id": med.pk, "batch_number": "B1", "expiry_date": timezone.localdate() + timedelta(days=100), "quantity": 5, "unit_cost": Decimal("1.00")}],
        )
        self.PurchaseOrder = PurchaseOrder

    def test_cancel_requires_reason_then_cancels(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        url = reverse("pharmacy:purchase_order_cancel", args=[self.order.pk])
        self.client.post(url, {"reason": ""})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.PurchaseOrder.Status.DRAFT)
        self.client.post(url, {"reason": "خطأ في الطلب"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.PurchaseOrder.Status.CANCELLED)
        self.assertEqual(StockBatch.objects.count(), 0)
        self.assertTrue(AuditLog.objects.filter(model_name="PurchaseOrder", object_id=str(self.order.pk)).exists())
