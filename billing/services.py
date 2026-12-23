"""خدمات مالية ذرّية: نقطة موحدة للعمليات التي تغيّر رصيد الفاتورة."""
from django.utils.translation import gettext as _
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from medical_records.models import AuditLog

from .models import Invoice, InvoiceItem, InvoiceStatus, Payment, PaymentMethod


def _validated_money(value, *, field_name, max_digits=10, minimum=Decimal("0.01")):
    """Validate a DecimalField value before ORM persistence (no silent DB rounding)."""
    if isinstance(value, bool):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    if not amount.is_finite() or amount < minimum:
        raise ValidationError(_("قيمة %(field_name)s يجب أن تكون موجبة وصالحة.") % {"field_name": field_name})
    if amount.as_tuple().exponent < -2 or amount >= Decimal(10) ** (max_digits - 2):
        raise ValidationError(_("قيمة %(field_name)s تتجاوز الدقة أو المجال المالي المسموح.") % {"field_name": field_name})
    return amount


def _validated_quantity(value):
    if isinstance(value, bool):
        raise ValidationError(_("الكمية يجب أن تكون عدداً صحيحاً موجباً."))
    try:
        quantity = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(_("الكمية يجب أن تكون عدداً صحيحاً موجباً."))
    if (not quantity.is_finite() or quantity != quantity.to_integral_value()
            or quantity < 1 or quantity > 2_147_483_647):
        raise ValidationError(_("الكمية يجب أن تكون عدداً صحيحاً موجباً ضمن المجال المسموح."))
    return int(quantity)


@transaction.atomic
def add_invoice_item(*, invoice_id, description, quantity, unit_price):
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status == InvoiceStatus.CANCELLED:
        raise ValidationError(_("لا يمكن إضافة عناصر إلى فاتورة ملغاة."))
    quantity = _validated_quantity(quantity)
    unit_price = _validated_money(unit_price, field_name=_("سعر الوحدة"))
    description = (description or "").strip()
    if not description or len(description) > 255:
        raise ValidationError(_("وصف بند الفاتورة مطلوب ويجب ألا يتجاوز 255 حرفاً."))
    item = InvoiceItem.objects.create(
        invoice=invoice, description=description, quantity=quantity, unit_price=unit_price
    )
    invoice.refresh_status()
    return item


@transaction.atomic
def record_payment(*, invoice_id, amount, method, recorded_by=None, idempotency_key=None):
    """يسجل دفعة مرة واحدة لكل مفتاح، ويعيد الدفعة ذاتها عند إعادة إرسال الطلب المطابق."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if method not in PaymentMethod.values:
        raise ValidationError(_("طريقة الدفع المحددة غير مدعومة."))
    amount = _validated_money(amount, field_name=_("مبلغ الدفعة"))

    if idempotency_key not in (None, ""):
        try:
            idempotency_key = idempotency_key if isinstance(idempotency_key, UUID) else UUID(str(idempotency_key))
        except (TypeError, ValueError, AttributeError):
            raise ValidationError(_("مفتاح منع التكرار غير صالح."))
        existing = Payment.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            if (existing.invoice_id != invoice.pk or existing.amount != amount
                    or existing.method != method):
                raise ValidationError(_("مفتاح منع التكرار مستخدم مسبقاً لعملية دفع مختلفة."))
            return existing

    if invoice.status == InvoiceStatus.CANCELLED:
        raise ValidationError(_("لا يمكن تسجيل دفعة على فاتورة ملغاة."))
    balance = invoice.balance_due
    if amount > balance:
        raise ValidationError(_("المبلغ يتجاوز الرصيد المتبقي (%(balance)s).") % {"balance": balance})
    payment = Payment.objects.create(
        invoice=invoice, amount=amount, method=method, recorded_by=recorded_by,
        idempotency_key=idempotency_key,
    )
    invoice.refresh_status()
    AuditLog.objects.create(
        model_name="Payment", object_id=str(payment.pk), action=AuditLog.Action.CREATE,
        performed_by=recorded_by, details=f"تسجيل دفعة على الفاتورة #{invoice.pk}.",
    )
    # مزامنة التحصيل مع الصندوق المفتوح إن وُجد، دون تعطيل تسجيل الدفعة عند عدم فتح وردية.
    from accounting.services import record_payment_cash_movement
    record_payment_cash_movement(payment=payment, user=recorded_by)
    return payment


@transaction.atomic
def void_payment(*, payment_id, reason, voided_by=None):
    """إلغاء موثّق دون حذف الدفعة؛ القفل يحمي إعادة الإلغاء وتزامن التسويات."""
    # اتبع ترتيب الأقفال نفسه في record_payment: الفاتورة أولاً ثم الدفعة.
    # عكس الترتيب يفتح احتمال deadlock عند تزامن التحصيل والإلغاء.
    invoice_id = Payment.objects.only("invoice_id").get(pk=payment_id).invoice_id
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    payment = Payment.objects.select_for_update().get(pk=payment_id, invoice=invoice)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError(_("يجب إدخال سبب إلغاء الدفعة."))
    if payment.is_voided:
        raise ValidationError(_("هذه الدفعة ملغاة مسبقاً."))
    payment.is_voided = True
    payment.voided_at = timezone.now()
    payment.void_reason = reason
    payment.save(update_fields=["is_voided", "voided_at", "void_reason"])
    # إبطال حركة القبض المرتبطة حتى لا تبقى ضمن رصيد الصندوق بعد إلغاء الدفعة.
    try:
        movement = payment.cash_movement
    except Exception:
        movement = None
    if movement is not None and not movement.is_voided:
        # قفل الوردية قبل تعديل حركتها حتى لا يتداخل الإلغاء مع إغلاق الصندوق.
        from accounting.models import CashSession
        CashSession.objects.select_for_update().get(pk=movement.session_id)
        movement = type(movement).objects.select_for_update().get(pk=movement.pk)
        if movement.is_voided:
            movement = None
    if movement is not None and not movement.is_voided:
        movement.is_voided = True
        movement.void_reason = _("إلغاء الدفعة: %(reason)s") % {"reason": reason}
        movement.save(update_fields=["is_voided", "void_reason", "updated_at"])
    invoice.refresh_status()
    AuditLog.objects.create(
        model_name="Payment", object_id=str(payment.pk), action=AuditLog.Action.UPDATE,
        performed_by=voided_by, details=f"إلغاء دفعة على الفاتورة #{invoice.pk}. السبب: {reason}",
    )
    return payment


@transaction.atomic
def add_pharmacy_dispense_item(*, patient, visit, dispense_record, medication, quantity, unit_price, recorded_by):
    """إضافة أثر صرف صيدلي إلى فاتورة المريض مع مفتاح مصدر يمنع التكرار."""
    from patients.models import Patient

    quantity = _validated_quantity(quantity)
    unit_price = _validated_money(unit_price, field_name=_("سعر بيع الدواء"), max_digits=10)
    if not getattr(dispense_record, "pk", None):
        raise ValidationError(_("سجل الصرف يجب أن يكون محفوظاً قبل ربطه بالفاتورة."))
    # Verify the complete source relationship, not only the caller-supplied
    # patient/visit arguments. This prevents a valid dispense ID being billed
    # against a different patient, visit, medicine, or quantity.
    source_item = getattr(dispense_record, "prescription_item", None)
    if source_item is None:
        raise ValidationError(_("سجل الصرف غير صالح أو غير مرتبط بوصفة طبية."))
    source_prescription = source_item.prescription
    if (source_prescription.patient_id != patient.pk
            or source_prescription.visit_id != getattr(visit, "pk", None)
            or source_item.medication_id != medication.pk
            or dispense_record.quantity != quantity):
        raise ValidationError(_("بيانات الصرف لا تتطابق مع المريض أو الزيارة أو الدواء أو الكمية المحددة."))
    # لا تسمح بربط صرف دوائي بمريض يختلف عن صاحب الزيارة. يجب إجراء
    # هذا التحقق قبل فحص idempotency حتى لا يؤدي استدعاء خاطئ بمفتاح
    # مصدر سبق استخدامه إلى إخفاء عدم تطابق سياق المريض.
    if visit is not None and visit.patient_id != patient.pk:
        raise ValidationError(_("الزيارة المرتبطة بصرف الدواء لا تخص المريض المحدد."))

    source_key = f"pharmacy-dispense:{dispense_record.pk}"
    existing = InvoiceItem.objects.filter(source_key=source_key).first()
    if existing:
        # حتى عند إعادة المحاولة، لا يجوز أن يكون مفتاح المصدر مرتبطاً
        # بفاتورة تخص سياق مريض/زيارة مختلفاً.
        if existing.invoice.patient_id != patient.pk or existing.invoice.visit_id != getattr(visit, "pk", None):
            raise ValidationError(_("عملية الصرف مرتبطة مسبقاً بفاتورة لمريض أو زيارة مختلفة."))
        return existing
    # قفل سجل المريض يمنع إنشاء فاتورتين مفتوحتين متزامنتين لمسار الصرف نفسه.
    # أعد فحص مفتاح المصدر بعد الحصول على القفل: قد يكون طلب متزامن آخر
    # قد أنشأ بند الفاتورة أثناء انتظار هذا الطلب للقفل. الفحص الأول وحده
    # لا يكفي لتحقيق idempotency تحت التزامن.
    Patient.objects.select_for_update().get(pk=patient.pk)
    existing = InvoiceItem.objects.select_related("invoice").filter(source_key=source_key).first()
    if existing:
        if existing.invoice.patient_id != patient.pk or existing.invoice.visit_id != getattr(visit, "pk", None):
            raise ValidationError(_("عملية الصرف مرتبطة مسبقاً بفاتورة لمريض أو زيارة مختلفة."))
        return existing

    invoice_query = Invoice.objects.select_for_update().filter(
        patient=patient, status__in=[InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID]
    )
    if visit:
        invoice_query = invoice_query.filter(visit=visit)
    else:
        invoice_query = invoice_query.filter(visit__isnull=True)
    invoice = invoice_query.order_by("-created_at", "-pk").first()
    if invoice is None:
        invoice = Invoice.objects.create(patient=patient, visit=visit, created_by=recorded_by)
    item = InvoiceItem.objects.create(
        invoice=invoice,
        description=_("صرف دواء: %(medication_name)s (وصفة #%(prescription_id)s)") % {"medication_name": medication.name, "prescription_id": dispense_record.prescription_item.prescription_id},
        quantity=quantity,
        unit_price=unit_price,
        source_key=source_key,
    )
    invoice.refresh_status()
    AuditLog.objects.create(
        model_name="InvoiceItem", object_id=str(item.pk), action=AuditLog.Action.CREATE,
        performed_by=recorded_by,
        details=f"إضافة صرف صيدلي #{dispense_record.pk} إلى الفاتورة #{invoice.pk}.",
    )
    return item
