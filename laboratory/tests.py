from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from departments.models import Doctor
from patients.models import Patient
from .models import LabOrder, LabOrderItem, LabTest


class LaboratoryAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="labadmin", password="SafePass123!", role=UserRole.ADMIN)
        self.lab_user = User.objects.create_user(username="labtech", password="SafePass123!", role=UserRole.LAB_TECHNICIAN)
        self.doctor_user = User.objects.create_user(username="doclab", password="SafePass123!", role=UserRole.DOCTOR)
        self.doctor = Doctor.objects.create(user=self.doctor_user, license_number="LIC-LAB-001")
        self.patient = Patient.objects.create(full_name="مريض تجريبي", birth_date="1990-01-01", gender="MALE", phone="0900000000")
        self.test = LabTest.objects.create(code="CBC", name="تعداد دم كامل", specimen="دم", unit="10^9/L", reference_range="4-10")

    def test_lab_technician_can_open_order_queue(self):
        self.client.force_login(self.lab_user)
        response = self.client.get(reverse("laboratory:order_list"))
        self.assertEqual(response.status_code, 200)

    def test_receptionist_cannot_open_lab_queue(self):
        receptionist = User.objects.create_user(username="receptionlab", password="SafePass123!", role=UserRole.RECEPTIONIST)
        self.client.force_login(receptionist)
        response = self.client.get(reverse("laboratory:order_list"))
        self.assertEqual(response.status_code, 403)

    def test_lab_technician_cannot_create_orders(self):
        self.client.force_login(self.lab_user)
        response = self.client.get(reverse("laboratory:order_create"))
        self.assertEqual(response.status_code, 403)

    def test_doctor_only_sees_own_orders(self):
        other_user = User.objects.create_user(username="otherdoclab", password="SafePass123!", role=UserRole.DOCTOR)
        other_doctor = Doctor.objects.create(user=other_user, license_number="LIC-LAB-002")
        own_order = LabOrder.objects.create(patient=self.patient, ordered_by=self.doctor, created_by=self.doctor_user)
        other_order = LabOrder.objects.create(patient=self.patient, ordered_by=other_doctor, created_by=other_user)
        self.client.force_login(self.doctor_user)
        response = self.client.get(reverse("laboratory:order_list"))
        self.assertContains(response, f"#{own_order.pk}")
        self.assertNotContains(response, f"#{other_order.pk}")

    def test_doctor_can_verify_result_for_own_order(self):
        from .models import LabOrderItem
        from django.utils import timezone
        order = LabOrder.objects.create(patient=self.patient, ordered_by=self.doctor, created_by=self.doctor_user, collected_at=timezone.now(), status=LabOrder.Status.PROCESSING)
        item = LabOrderItem.objects.create(order=order, test=self.test, result_value="7.2", status=LabOrderItem.Status.RESULTED)
        self.client.force_login(self.doctor_user)
        response = self.client.post(reverse("laboratory:verify_result", kwargs={"pk": order.pk, "item_pk": item.pk}))
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.status, LabOrderItem.Status.VERIFIED)
        self.assertEqual(item.verified_by, self.doctor_user)

    def test_doctor_cannot_verify_another_doctors_result(self):
        from .models import LabOrderItem
        other_user = User.objects.create_user(username="isolateddoc", password="SafePass123!", role=UserRole.DOCTOR)
        other_doctor = Doctor.objects.create(user=other_user, license_number="LIC-LAB-003")
        from django.utils import timezone
        order = LabOrder.objects.create(patient=self.patient, ordered_by=other_doctor, created_by=other_user, collected_at=timezone.now(), status=LabOrder.Status.PROCESSING)
        item = LabOrderItem.objects.create(order=order, test=self.test, result_value="7.2", status=LabOrderItem.Status.RESULTED)
        self.client.force_login(self.doctor_user)
        response = self.client.post(reverse("laboratory:verify_result", kwargs={"pk": order.pk, "item_pk": item.pk}))
        self.assertEqual(response.status_code, 404)

class LaboratoryPrintReportTests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            username="reportdoctor", password="SafePass123!", role=UserRole.DOCTOR
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user, license_number="LIC-REPORT-001"
        )
        self.patient = Patient.objects.create(
            full_name="مريض التقرير", birth_date="1988-05-10",
            gender="MALE", phone="0911111111",
        )
        self.test = LabTest.objects.create(
            code="REPORT-CBC", name="تعداد دم للتقرير", unit="g/L",
            reference_range="120-160",
        )
        self.order = LabOrder.objects.create(
            patient=self.patient, ordered_by=self.doctor,
            created_by=self.doctor_user,
        )
        self.item = LabOrderItem.objects.create(
            order=self.order, test=self.test, result_value="145",
            status=LabOrderItem.Status.RESULTED,
            entered_by=self.doctor_user,
        )

    def test_doctor_can_print_own_order_as_non_final_until_verified(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get(
            reverse("laboratory:print_report", kwargs={"pk": self.order.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_final"])
        self.assertContains(response, "نسخة غير نهائية")

    def test_report_is_not_accessible_to_receptionist(self):
        receptionist = User.objects.create_user(
            username="reportreception", password="SafePass123!",
            role=UserRole.RECEPTIONIST,
        )
        self.client.force_login(receptionist)
        response = self.client.get(
            reverse("laboratory:print_report", kwargs={"pk": self.order.pk})
        )
        self.assertEqual(response.status_code, 403)


class LaboratoryBillingIntegrationTests(TestCase):
    def setUp(self):
        from decimal import Decimal
        self.user = User.objects.create_user(username="billinglab", password="SafePass123!", role=UserRole.ADMIN)
        self.patient = Patient.objects.create(full_name="مريض فوترة المختبر", birth_date="1991-02-03", gender="MALE", phone="0922222222")
        self.test = LabTest.objects.create(code="BILL-CBC", name="تحليل فوترة", price=Decimal("125.50"))
        self.order = LabOrder.objects.create(patient=self.patient, created_by=self.user)
        self.item = LabOrderItem.objects.create(order=self.order, test=self.test)

    def test_lab_order_creates_invoice_once_and_keeps_price_snapshot(self):
        from decimal import Decimal
        from billing.models import Invoice, InvoiceItem
        from .services import sync_order_invoice

        self.test.price = Decimal("200.00")
        self.test.save(update_fields=["price", "updated_at"])
        self.assertEqual(self.item.price_snapshot, Decimal("125.50"))

        invoice = sync_order_invoice(self.order.pk)
        second_result = sync_order_invoice(self.order.pk)
        self.assertEqual(invoice.pk, second_result.pk)
        self.assertEqual(Invoice.objects.filter(pk=invoice.pk).count(), 1)
        self.assertEqual(InvoiceItem.objects.filter(invoice=invoice).count(), 1)
        self.assertEqual(invoice.total_amount, Decimal("125.50"))


class LaboratoryCancellationTests(TestCase):
    def setUp(self):
        from billing.models import Invoice, InvoiceItem
        from decimal import Decimal
        self.admin = User.objects.create_user(
            username="labcanceladmin", password="SafePass123!", role=UserRole.ADMIN
        )
        self.patient = Patient.objects.create(
            full_name="مريض إلغاء المختبر", birth_date="1992-04-05",
            gender="FEMALE", phone="0933333333",
        )
        self.test = LabTest.objects.create(
            code="CANCEL-CBC", name="تحليل قابل للإلغاء", price=Decimal("75.00")
        )
        self.order = LabOrder.objects.create(patient=self.patient, created_by=self.admin)
        self.item = LabOrderItem.objects.create(order=self.order, test=self.test)
        self.invoice = Invoice.objects.create(patient=self.patient, created_by=self.admin)
        InvoiceItem.objects.create(
            invoice=self.invoice, description="تحليل قابل للإلغاء",
            quantity=1, unit_price=Decimal("75.00"),
            source_key=f"laboratory-order-item:{self.item.pk}",
        )
        self.order.invoice = self.invoice
        self.order.save(update_fields=["invoice", "updated_at"])

    def test_admin_can_cancel_uncollected_unpaid_order_and_invoice(self):
        from .services import cancel_lab_order
        from billing.models import InvoiceStatus
        cancel_lab_order(order_id=self.order.pk, reason="طلب مكرر", cancelled_by=self.admin)
        self.order.refresh_from_db()
        self.invoice.refresh_from_db()
        self.assertEqual(self.order.status, LabOrder.Status.CANCELLED)
        self.assertEqual(self.invoice.status, InvoiceStatus.CANCELLED)

    def test_cancellation_is_blocked_when_active_payment_exists(self):
        from decimal import Decimal
        from django.core.exceptions import ValidationError
        from billing.models import Payment, PaymentMethod, InvoiceStatus
        from .services import cancel_lab_order
        Payment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"),
            method=PaymentMethod.CASH, recorded_by=self.admin,
        )
        with self.assertRaises(ValidationError):
            cancel_lab_order(order_id=self.order.pk, reason="إلغاء", cancelled_by=self.admin)
        self.order.refresh_from_db()
        self.invoice.refresh_from_db()
        self.assertEqual(self.order.status, LabOrder.Status.ORDERED)
        self.assertNotEqual(self.invoice.status, InvoiceStatus.CANCELLED)

    def test_cancellation_requires_reason(self):
        from django.core.exceptions import ValidationError
        from .services import cancel_lab_order
        with self.assertRaises(ValidationError):
            cancel_lab_order(order_id=self.order.pk, reason="  ", cancelled_by=self.admin)


class LaboratoryAtomicWorkflowTests(TestCase):
    """اختبارات خدمات الانتقالات الحساسة التي تستخدم أقفال الصفوف."""

    def setUp(self):
        from decimal import Decimal
        from django.utils import timezone
        self.admin = User.objects.create_user(
            username="atomiclabadmin", password="SafePass123!", role=UserRole.ADMIN
        )
        self.patient = Patient.objects.create(
            full_name="مريض سير العمل الذري", birth_date="1993-06-07",
            gender="MALE", phone="0944444444",
        )
        self.test = LabTest.objects.create(
            code="ATOMIC-CBC", name="تحليل سير العمل", price=Decimal("10.00")
        )
        self.order = LabOrder.objects.create(patient=self.patient, created_by=self.admin)
        self.item = LabOrderItem.objects.create(order=self.order, test=self.test)

    def test_sample_collection_is_audited_and_cannot_be_repeated(self):
        from django.core.exceptions import ValidationError
        from medical_records.models import AuditLog
        from .services import collect_lab_sample

        collect_lab_sample(order_id=self.order.pk, collected_by=self.admin)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, LabOrder.Status.COLLECTED)
        self.assertIsNotNone(self.order.collected_at)
        self.assertTrue(AuditLog.objects.filter(model_name="LabOrder", object_id=str(self.order.pk)).exists())
        with self.assertRaises(ValidationError):
            collect_lab_sample(order_id=self.order.pk, collected_by=self.admin)

    def test_result_verification_is_atomic_and_cannot_be_repeated(self):
        from django.core.exceptions import ValidationError
        from django.utils import timezone
        from .services import verify_lab_result

        self.order.collected_at = timezone.now()
        self.order.status = LabOrder.Status.PROCESSING
        self.order.save(update_fields=["collected_at", "status", "updated_at"])
        self.item.result_value = "6.8"
        self.item.status = LabOrderItem.Status.RESULTED
        self.item.save(update_fields=["result_value", "status", "updated_at"])

        verified = verify_lab_result(
            order_id=self.order.pk, item_id=self.item.pk, verified_by=self.admin
        )
        self.assertEqual(verified.status, LabOrderItem.Status.VERIFIED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, LabOrder.Status.COMPLETED)
        with self.assertRaises(ValidationError):
            verify_lab_result(order_id=self.order.pk, item_id=self.item.pk, verified_by=self.admin)


class LaboratoryPatientVisitConsistencyTests(TestCase):
    """يمنع ربط طلب مختبر بمريض وزيارة لا تخصه قبل إنشاء الفاتورة."""

    def test_invoice_sync_rejects_visit_belonging_to_another_patient(self):
        from decimal import Decimal
        from django.core.exceptions import ValidationError
        from departments.models import Doctor
        from medical_records.models import Visit
        from billing.models import Invoice
        from .services import sync_order_invoice

        user = User.objects.create_user(
            username="lab_visit_guard", password="SafePass123!", role=UserRole.ADMIN
        )
        doctor_user = User.objects.create_user(
            username="lab_visit_guard_doctor", password="SafePass123!", role=UserRole.DOCTOR
        )
        doctor = Doctor.objects.create(user=doctor_user, license_number="LIC-LAB-GUARD")
        patient_a = Patient.objects.create(
            full_name="مريض الطلب", birth_date="1990-01-01", gender="MALE", phone="0901000001"
        )
        patient_b = Patient.objects.create(
            full_name="مريض الزيارة", birth_date="1991-01-01", gender="FEMALE", phone="0901000002"
        )
        visit = Visit.objects.create(
            patient=patient_b, doctor=doctor, chief_complaint="فحص", diagnosis="قيد التقييم"
        )
        test = LabTest.objects.create(
            code="VISIT-GUARD", name="تحليل تحقق الزيارة", price=Decimal("12.00")
        )
        order = LabOrder.objects.create(patient=patient_a, visit=visit, created_by=user)
        LabOrderItem.objects.create(order=order, test=test)

        with self.assertRaises(ValidationError):
            sync_order_invoice(order.pk)
        self.assertEqual(Invoice.objects.count(), 0)


class LaboratoryResultWriteIntegrityTests(TestCase):
    def setUp(self):
        from django.utils import timezone
        self.admin = User.objects.create_user(
            username="lab_result_writer", password="SafePass123!", role=UserRole.ADMIN
        )
        self.patient = Patient.objects.create(
            full_name="مريض سلامة النتائج", birth_date="1994-07-08",
            gender="MALE", phone="0955555555",
        )
        self.test = LabTest.objects.create(
            code="RESULT-LOCK", name="تحليل قفل النتيجة", unit="mmol/L"
        )
        self.order = LabOrder.objects.create(
            patient=self.patient, created_by=self.admin,
            collected_at=timezone.now(), status=LabOrder.Status.COLLECTED,
        )
        self.item = LabOrderItem.objects.create(order=self.order, test=self.test)

    def test_result_write_persists_actor_and_moves_order_to_partial(self):
        from .services import record_lab_result
        result = record_lab_result(
            order_id=self.order.pk, item_id=self.item.pk,
            result_value="5.4", result_notes="ضمن العينة الحالية", entered_by=self.admin,
        )
        self.assertEqual(result.status, LabOrderItem.Status.RESULTED)
        self.assertEqual(result.entered_by, self.admin)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, LabOrder.Status.PARTIAL)

    def test_empty_result_is_rejected_at_service_boundary(self):
        from django.core.exceptions import ValidationError
        from .services import record_lab_result
        with self.assertRaises(ValidationError):
            record_lab_result(
                order_id=self.order.pk, item_id=self.item.pk,
                result_value="  ", entered_by=self.admin,
            )

    def test_verified_result_cannot_be_overwritten(self):
        from django.core.exceptions import ValidationError
        from django.utils import timezone
        from .services import record_lab_result
        self.item.result_value = "4.2"
        self.item.status = LabOrderItem.Status.VERIFIED
        self.item.verified_by = self.admin
        self.item.verified_at = timezone.now()
        self.item.save()
        with self.assertRaises(ValidationError):
            record_lab_result(
                order_id=self.order.pk, item_id=self.item.pk,
                result_value="9.9", entered_by=self.admin,
            )
        self.item.refresh_from_db()
        self.assertEqual(self.item.result_value, "4.2")

    def test_result_cannot_be_written_for_cancelled_order(self):
        from django.core.exceptions import ValidationError
        from .services import record_lab_result
        self.order.status = LabOrder.Status.CANCELLED
        self.order.save(update_fields=["status", "updated_at"])
        with self.assertRaises(ValidationError):
            record_lab_result(
                order_id=self.order.pk, item_id=self.item.pk,
                result_value="5.4", entered_by=self.admin,
            )
