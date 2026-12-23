"""تكاملات موثوقة بين طلب المختبر والفوترة."""
from django.utils.translation import gettext as _
from django.db import transaction

from billing.models import Invoice, InvoiceItem
from .models import LabOrder, LabOrderItem


@transaction.atomic
def sync_order_invoice(order_id):
    """إنشاء فاتورة طلب المختبر وعناصرها مرة واحدة بصورة آمنة من التكرار.

    يستخدم قفل الطلب ومفتاح مصدر فريداً لكل عنصر؛ إعادة استدعاء الخدمة
    لا تضاعف أي تكلفة. السعر مأخوذ من لقطة السعر وقت إنشاء عنصر الطلب.
    """
    order = LabOrder.objects.select_for_update(of=("self",)).select_related("patient", "visit", "created_by").get(pk=order_id)
    # لا تسمح بإنشاء فاتورة تجمع مريضاً مع زيارة تخص مريضاً آخر.
    # العلاقة موجودة بالفعل في Visit؛ نتحقق منها هنا دون إضافة FK مكرر.
    if order.visit_id and order.visit.patient_id != order.patient_id:
        from django.core.exceptions import ValidationError
        raise ValidationError(_("الزيارة المرتبطة بطلب المختبر لا تخص المريض المحدد."))
    if order.status == LabOrder.Status.CANCELLED:
        return order.invoice if order.invoice_id else None

    if order.invoice_id:
        invoice = order.invoice
    else:
        invoice = Invoice.objects.create(
            patient=order.patient,
            visit=order.visit,
            created_by=order.created_by,
        )
        order.invoice = invoice
        order.save(update_fields=["invoice", "updated_at"])

    for item in order.items.select_related("test").all():
        source_key = f"laboratory-order-item:{item.pk}"
        InvoiceItem.objects.get_or_create(
            source_key=source_key,
            defaults={
                "invoice": invoice,
                "description": _("تحليل مخبري: %(test_name)s") % {"test_name": item.test.name},
                "quantity": 1,
                "unit_price": item.price_snapshot if item.price_snapshot is not None else item.test.price,
            },
        )

    invoice.refresh_status()
    return invoice


@transaction.atomic
def cancel_lab_order(*, order_id, reason, cancelled_by):
    """إلغاء طلب مختبر قبل سحب العينة مع حماية السجل المالي.

    لا يسمح بالإلغاء بعد بدء الإجراء المخبري أو عند وجود دفعات فعالة؛
    لا يدعم النظام حالياً ردّ الأموال، لذلك يجب إجراء التسوية المالية
    المعتمدة قبل إلغاء طلب سبق تحصيل قيمته.
    """
    from django.core.exceptions import ValidationError
    from django.utils import timezone
    from medical_records.models import AuditLog
    from billing.models import InvoiceStatus

    order = LabOrder.objects.select_for_update(of=("self",)).select_related("invoice").get(pk=order_id)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError(_("يجب إدخال سبب إلغاء طلب المختبر."))
    if order.status == LabOrder.Status.CANCELLED:
        raise ValidationError(_("طلب المختبر ملغى مسبقاً."))
    if order.status != LabOrder.Status.ORDERED or order.collected_at:
        raise ValidationError(_("لا يمكن إلغاء الطلب بعد تسجيل سحب العينة أو بدء التحليل."))
    if order.items.exclude(status=LabOrderItem.Status.PENDING).exists():
        raise ValidationError(_("لا يمكن إلغاء طلب يحتوي على نتائج مدخلة أو معتمدة."))

    if order.invoice_id:
        invoice = Invoice.objects.select_for_update().get(pk=order.invoice_id)
        if invoice.payments.filter(is_voided=False).exists():
            raise ValidationError(
                _("توجد دفعة فعالة على فاتورة الطلب. يجب تنفيذ التسوية أو إلغاء الدفعة بسبب موثق أولاً؛ لم يُلغَ الطلب.")
            )
        if invoice.status != InvoiceStatus.CANCELLED:
            invoice.status = InvoiceStatus.CANCELLED
            invoice.save(update_fields=["status", "updated_at"])

    order.status = LabOrder.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    AuditLog.objects.create(
        model_name="LabOrder", object_id=str(order.pk), action=AuditLog.Action.UPDATE,
        performed_by=cancelled_by,
        details=f"إلغاء طلب المختبر قبل سحب العينة. السبب: {reason}",
    )
    return order


@transaction.atomic
def collect_lab_sample(*, order_id, collected_by):
    """تسجيل سحب العينة بقفل الطلب لمنع سباق الإلغاء والسحب."""
    from django.core.exceptions import ValidationError
    from django.utils import timezone
    from medical_records.models import AuditLog

    order = LabOrder.objects.select_for_update().get(pk=order_id)
    if order.status != LabOrder.Status.ORDERED or order.collected_at:
        raise ValidationError(_("لا يمكن تسجيل سحب العينة إلا للطلب الذي ينتظر السحب."))
    order.collected_at = timezone.now()
    order.status = LabOrder.Status.COLLECTED
    order.save(update_fields=["collected_at", "status", "updated_at"])
    AuditLog.objects.create(
        model_name="LabOrder", object_id=str(order.pk), action=AuditLog.Action.UPDATE,
        performed_by=collected_by, details="تسجيل سحب العينة وبدء المعالجة",
    )
    return order


@transaction.atomic
def record_lab_result(*, order_id, item_id, result_value, result_notes="", entered_by):
    """حفظ نتيجة مخبرية بقفل الطلب والعنصر لمنع سباق التعديل مع الاعتماد/الإلغاء."""
    from django.core.exceptions import ValidationError
    from medical_records.models import AuditLog

    order = LabOrder.objects.select_for_update().get(pk=order_id)
    item = LabOrderItem.objects.select_for_update().get(pk=item_id, order=order)
    value = (result_value or "").strip()
    if not value:
        raise ValidationError(_("يجب إدخال نتيجة التحليل."))
    if order.status == LabOrder.Status.CANCELLED or not order.collected_at:
        raise ValidationError(_("لا يمكن إدخال نتيجة قبل سحب العينة أو بعد إلغاء الطلب."))
    if item.status == LabOrderItem.Status.VERIFIED:
        raise ValidationError(_("النتيجة المعتمدة غير قابلة للتعديل."))

    item.result_value = value
    item.result_notes = (result_notes or "").strip()
    item.status = LabOrderItem.Status.RESULTED
    item.entered_by = entered_by
    item.verified_by = None
    item.verified_at = None
    item.save(update_fields=[
        "result_value", "result_notes", "status", "entered_by",
        "verified_by", "verified_at", "updated_at",
    ])
    order.refresh_status()
    AuditLog.objects.create(
        model_name="LabOrderItem", object_id=str(item.pk), action=AuditLog.Action.UPDATE,
        performed_by=entered_by, details=f"إدخال/تحديث نتيجة للطلب #{order.pk}؛ بانتظار الاعتماد",
    )
    return item


@transaction.atomic
def verify_lab_result(*, order_id, item_id, verified_by):
    """اعتماد نتيجة بعد قفل الطلب والعنصر لمنع اعتماد نتيجة متزامنة أو ملغاة."""
    from django.core.exceptions import ValidationError
    from django.utils import timezone
    from medical_records.models import AuditLog

    order = LabOrder.objects.select_for_update().get(pk=order_id)
    item = LabOrderItem.objects.select_for_update().get(pk=item_id, order=order)
    if order.status == LabOrder.Status.CANCELLED or not order.collected_at:
        raise ValidationError(_("لا يمكن اعتماد نتيجة قبل تسجيل سحب العينة أو بعد إلغاء الطلب."))
    if item.status != LabOrderItem.Status.RESULTED:
        raise ValidationError(_("يجب إدخال النتيجة أولاً، ولا يمكن اعتمادها أكثر من مرة."))
    item.status = LabOrderItem.Status.VERIFIED
    item.verified_by = verified_by
    item.verified_at = timezone.now()
    item.save(update_fields=["status", "verified_by", "verified_at", "updated_at"])
    order.refresh_status()
    AuditLog.objects.create(
        model_name="LabOrderItem", object_id=str(item.pk), action=AuditLog.Action.UPDATE,
        performed_by=verified_by, details=f"اعتماد نتيجة التحليل للطلب #{order.pk}",
    )
    return item
