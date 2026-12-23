"""اختبارات تكامل رحلة المريض عبر الوحدات الأساسية.

هذه الاختبارات مكتوبة لتشغيلها على PostgreSQL فعلي؛ لم تُنفَّذ داخل
بيئة إعداد هذه المرحلة لعدم توفر Django/PostgreSQL هنا.
"""
from datetime import date, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User, UserRole
from appointments.models import Appointment
from accounting.models import CashMovement
from accounting.services import open_cash_session
from billing.models import Invoice, InvoiceItem, PaymentMethod, InvoiceStatus
from billing.services import record_payment, add_pharmacy_dispense_item
from departments.models import Clinic, Doctor, Specialty
from laboratory.models import LabOrder, LabOrderItem, LabTest
from laboratory.services import sync_order_invoice, collect_lab_sample, verify_lab_result
from medical_records.models import AuditLog, Visit
from patients.models import Patient
from types import SimpleNamespace
from pharmacy.models import Medication, StockBatch
from pharmacy.services import create_prescription, dispense_prescription_item
from radiology.models import RadiologyOrder
from radiology.services import create_radiology_order, transition_radiology_order
from reception.models import CheckIn
from reception.services import register_arrival, update_checkin


class CompletePatientJourneyIntegrationTests(TestCase):
    """يمرر مريضاً واحداً من الاستقبال حتى التحصيل ويتحقق من ترابط السجلات."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="journey_admin", password="SafePass123!", role=UserRole.ADMIN
        )
        self.receptionist = User.objects.create_user(
            username="journey_reception", password="SafePass123!", role=UserRole.RECEPTIONIST
        )
        self.nurse = User.objects.create_user(
            username="journey_nurse", password="SafePass123!", role=UserRole.NURSE
        )
        self.doctor_user = User.objects.create_user(
            username="journey_doctor", password="SafePass123!", role=UserRole.DOCTOR
        )
        self.pharmacist = User.objects.create_user(
            username="journey_pharmacist", password="SafePass123!", role=UserRole.PHARMACIST
        )
        self.radiology_tech = User.objects.create_user(
            username="journey_radtech", password="SafePass123!", role=UserRole.RADIOLOGY_TECHNICIAN
        )
        self.doctor = Doctor.objects.create(user=self.doctor_user, license_number="LIC-JOURNEY-01")
        self.patient = Patient.objects.create(
            full_name="مريض رحلة تكامل", birth_date=date(1988, 4, 5),
            gender=Patient.Gender.MALE, phone="0999000001",
        )
        self.clinic = Clinic.objects.create(name="عيادة رحلة التكامل")
        self.specialty = Specialty.objects.create(name="تخصص رحلة التكامل")
        self.appointment = Appointment.objects.create(
            patient=self.patient, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
            date=date.today() + timedelta(days=1), start_time=time(10, 0), end_time=time(10, 20),
            created_by=self.receptionist,
        )

    def test_patient_journey_reaches_one_consistent_invoice_and_cash_receipt(self):
        # الاستقبال وتسجيل الوصول والفرز ثم دخول المعاينة.
        checkin = register_arrival(
            patient=self.patient, appointment=self.appointment,
            chief_complaint="صداع", registered_by=self.receptionist,
        )
        update_checkin(
            checkin_id=checkin.pk, actor=self.nurse, target_status=CheckIn.Status.TRIAGED,
            priority=CheckIn.Priority.ROUTINE, triage_notes="فرز أولي",
        )
        update_checkin(
            checkin_id=checkin.pk, actor=self.doctor_user,
            target_status=CheckIn.Status.IN_CONSULTATION,
        )

        # الزيارة الطبية ترتبط بالمريض والطبيب والموعد نفسه.
        visit = Visit.objects.create(
            patient=self.patient, doctor=self.doctor, appointment=self.appointment,
            chief_complaint="صداع", diagnosis="حالة اختبار تكامل",
        )

        # المختبر: طلب، سحب عينة، اعتماد نتيجة، ثم مزامنة فاتورة غير مكررة.
        lab_test = LabTest.objects.create(
            code="JOURNEY-CBC", name="تحليل رحلة التكامل", price=Decimal("45.00"),
        )
        lab_order = LabOrder.objects.create(
            patient=self.patient, visit=visit, ordered_by=self.doctor, created_by=self.doctor_user,
        )
        lab_item = LabOrderItem.objects.create(order=lab_order, test=lab_test)
        collect_lab_sample(order_id=lab_order.pk, collected_by=self.admin)
        lab_item.result_value = "ضمن المجال"
        lab_item.status = LabOrderItem.Status.RESULTED
        lab_item.entered_by = self.admin
        lab_item.save(update_fields=["result_value", "status", "entered_by", "updated_at"])
        verify_lab_result(order_id=lab_order.pk, item_id=lab_item.pk, verified_by=self.admin)
        invoice = sync_order_invoice(lab_order.pk)
        self.assertEqual(sync_order_invoice(lab_order.pk).pk, invoice.pk)

        # الأشعة: انتقالات الحالة لا تسمح بالإكمال قبل تقرير معتمد.
        radiology_order = create_radiology_order(
            patient=self.patient, visit=visit, modality=RadiologyOrder.Modality.XRAY,
            body_site="الصدر", clinical_indication="استطباب اختباري", requested_by=self.doctor_user,
        )
        transition_radiology_order(
            order_id=radiology_order.pk, target_status=RadiologyOrder.Status.IN_PROGRESS,
            actor=self.radiology_tech,
        )
        transition_radiology_order(
            order_id=radiology_order.pk, target_status=RadiologyOrder.Status.COMPLETED,
            actor=self.radiology_tech, report="تقرير أشعة اختباري",
        )

        # الصيدلية: صرف FEFO يضيف بنداً إلى فاتورة الزيارة نفسها دون تكرار.
        medication = Medication.objects.create(
            code="JOURNEY-MED", name="دواء رحلة التكامل", sale_price=Decimal("7.50"),
        )
        batch = StockBatch.objects.create(
            medication=medication, batch_number="JOURNEY-BATCH",
            expiry_date=timezone.localdate() + timedelta(days=120), quantity=10,
        )
        prescription = create_prescription(
            patient=self.patient, visit=visit, prescribed_by=self.doctor_user,
            items=[{
                "medication_id": medication.pk, "dose": "قرص", "frequency": "مرة يومياً",
                "duration": "ثلاثة أيام", "quantity_prescribed": 3,
            }],
        )
        prescription_item = prescription.items.get()
        dispense_prescription_item(
            prescription_item_id=prescription_item.pk, quantity=3, dispensed_by=self.pharmacist,
        )
        invoice.refresh_from_db()
        self.assertEqual(Invoice.objects.filter(patient=self.patient, visit=visit).count(), 1)
        self.assertEqual(InvoiceItem.objects.filter(invoice=invoice).count(), 2)
        self.assertEqual(invoice.total_amount, Decimal("67.50"))
        batch.refresh_from_db()
        self.assertEqual(batch.quantity, 7)

        # المحاسبة: تحصيل كامل الفاتورة ينشئ حركة قبض واحدة في الصندوق المفتوح.
        session = open_cash_session(user=self.admin, opening_balance=Decimal("100.00"))
        payment = record_payment(
            invoice_id=invoice.pk, amount=Decimal("67.50"),
            method=PaymentMethod.CASH, recorded_by=self.admin,
        )
        invoice.refresh_from_db()
        session.refresh_from_db()
        self.assertEqual(invoice.status, InvoiceStatus.PAID)
        self.assertEqual(invoice.balance_due, Decimal("0.00"))
        self.assertEqual(session.expected_balance, Decimal("167.50"))
        self.assertEqual(CashMovement.objects.filter(payment=payment, is_voided=False).count(), 1)

        # أثر التدقيق يغطي نقاط الانتقال الأساسية دون تخزين تفاصيل طبية كاملة.
        self.assertTrue(AuditLog.objects.filter(model_name="CheckIn", object_id=str(checkin.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(model_name="LabOrder", object_id=str(lab_order.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(model_name="RadiologyOrder", object_id=str(radiology_order.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(model_name="Payment", object_id=str(payment.pk)).exists())

    def test_reception_cannot_register_same_appointment_twice(self):
        register_arrival(
            patient=self.patient, appointment=self.appointment, registered_by=self.receptionist,
        )
        with self.assertRaises(ValidationError):
            register_arrival(
                patient=self.patient, appointment=self.appointment, registered_by=self.receptionist,
            )

    def test_pharmacy_billing_rejects_patient_visit_mismatch_before_idempotency_lookup(self):
        other_patient = Patient.objects.create(
            full_name="مريض مختلف لاختبار الربط", birth_date=date(1990, 2, 3),
            gender=Patient.Gender.FEMALE, phone="0999000002",
        )
        visit = Visit.objects.create(
            patient=self.patient, doctor=self.doctor,
            chief_complaint="اختبار عدم تطابق", diagnosis="اختبار تكامل",
        )
        medication = Medication.objects.create(
            code="JOURNEY-MISMATCH-MED", name="دواء اختبار الربط", sale_price=Decimal("5.00"),
        )
        # لا يصل التنفيذ إلى خصائص سجل الصرف بعد اكتشاف عدم التطابق.
        dispense_record = SimpleNamespace(pk=987654)
        with self.assertRaises(ValidationError):
            add_pharmacy_dispense_item(
                patient=other_patient, visit=visit, dispense_record=dispense_record,
                medication=medication, quantity=1, unit_price=Decimal("5.00"),
                recorded_by=self.pharmacist,
            )
        self.assertFalse(Invoice.objects.filter(patient=other_patient).exists())
