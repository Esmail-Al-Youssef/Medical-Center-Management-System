from django.utils.translation import gettext as _
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from medical_records.models import AuditLog
from .models import DispenseRecord, Medication, Prescription, PrescriptionItem, StockBatch, StockMovement


def _validated_integer(value, *, field_name, minimum=1):
    """Validate integer quantities without silently truncating fractions or accepting bools."""
    if isinstance(value, bool):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    try:
        numeric = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    if (not numeric.is_finite() or numeric != numeric.to_integral_value()
            or numeric < minimum or numeric > 2_147_483_647):
        raise ValidationError(_("قيمة %(field_name)s يجب أن تكون عدداً صحيحاً ضمن المجال المسموح.") % {"field_name": field_name})
    return int(numeric)


def _validated_decimal(value, *, field_name, minimum=Decimal("0")):
    try:
        numeric = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    if not numeric.is_finite() or numeric < minimum:
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    # The corresponding model DecimalFields use max_digits=12, decimal_places=2.
    if numeric >= Decimal("10000000000") or numeric.quantize(Decimal("0.01")) != numeric:
        raise ValidationError(_("قيمة %(field_name)s تتجاوز الدقة أو المجال المالي المسموح.") % {"field_name": field_name})
    return numeric


@transaction.atomic
def _stock_branch():
    """فرع المخزون الحالي: الفرع النشط للطلب، وإلا الفرع الرئيسي."""
    from core.branches import get_stamp_branch, main_branch

    return get_stamp_branch() or main_branch()


def receive_stock(*, medication_id, batch_number, expiry_date, quantity, purchase_unit_cost, received_by, supplier_name=""):
    # The actor is mandatory: a missing actor must never bypass the service-layer
    # authorization check, even when this service is called outside an HTTP view.
    if received_by is None or getattr(received_by, "role", None) not in {"PHARMACIST", "ADMIN"}:
        raise ValidationError(_("استلام المخزون متاح للصيدلي أو مدير النظام فقط."))
    medication = Medication.objects.select_for_update().get(pk=medication_id)
    if not medication.is_active:
        raise ValidationError(_("لا يمكن إضافة مخزون لدواء غير فعال."))
    if expiry_date <= timezone.localdate():
        raise ValidationError(_("يجب أن يكون تاريخ انتهاء التشغيلة في المستقبل."))
    quantity = _validated_integer(quantity, field_name=_("الكمية"))
    purchase_unit_cost = _validated_decimal(purchase_unit_cost, field_name=_("تكلفة الوحدة"))
    batch_number = (batch_number or "").strip()
    if not batch_number:
        raise ValidationError(_("رقم التشغيلة مطلوب."))
    batch, created = StockBatch.objects.get_or_create(
        branch=_stock_branch(), medication=medication, batch_number=batch_number,
        defaults={"expiry_date": expiry_date, "quantity": quantity,
                  "purchase_unit_cost": purchase_unit_cost, "supplier_name": supplier_name},
    )
    if not created:
        batch = StockBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.expiry_date != expiry_date:
            raise ValidationError(_("رقم التشغيلة موجود مسبقاً بتاريخ انتهاء مختلف."))
        # PositiveIntegerField is backed by a signed 32-bit integer on the
        # supported PostgreSQL schema. Reject overflow at the service boundary
        # instead of relying on a backend-specific database error.
        if batch.quantity > 2_147_483_647 - quantity:
            raise ValidationError(_("إجمالي كمية التشغيلة يتجاوز الحد الأقصى المسموح."))
        batch.quantity += quantity
        batch.purchase_unit_cost = purchase_unit_cost
        batch.supplier_name = supplier_name
        batch.save(update_fields=["quantity", "purchase_unit_cost", "supplier_name", "updated_at"])
    StockMovement.objects.create(
        batch=batch, movement_type=StockMovement.MovementType.RECEIPT,
        direction=StockMovement.Direction.IN, quantity=quantity, recorded_by=received_by,
    )
    AuditLog.objects.create(model_name="StockBatch", object_id=str(batch.pk), action=AuditLog.Action.CREATE if created else AuditLog.Action.UPDATE,
                            performed_by=received_by, details=f"تحديث مخزون الدواء #{medication.pk} للتشغيلة {batch_number}.")
    return batch


@transaction.atomic
def create_prescription(*, patient, prescribed_by, items, visit=None, notes=""):
    if getattr(prescribed_by, "role", None) not in {"DOCTOR", "ADMIN"}:
        raise ValidationError(_("إنشاء الوصفات متاح للطبيب المخول أو مدير النظام فقط."))
    if visit and visit.patient_id != patient.pk:
        raise ValidationError(_("الزيارة المحددة لا تخص المريض."))
    if not items:
        raise ValidationError(_("يجب أن تحتوي الوصفة على دواء واحد على الأقل."))
    if visit and getattr(visit.doctor, "user_id", None) != prescribed_by.pk and prescribed_by.role != "ADMIN":
        raise ValidationError(_("الطبيب الواصف لا يطابق طبيب الزيارة المحددة."))
    prescription = Prescription.objects.create(patient=patient, visit=visit, prescribed_by=prescribed_by, notes=notes)
    seen = set()
    for item in items:
        medication = Medication.objects.get(pk=item["medication_id"], is_active=True)
        if medication.pk in seen:
            raise ValidationError(_("لا يمكن تكرار الدواء نفسه في الوصفة."))
        seen.add(medication.pk)
        quantity = _validated_integer(item["quantity_prescribed"], field_name=_("كمية الوصفة"))
        PrescriptionItem.objects.create(
            prescription=prescription, medication=medication, dose=item["dose"].strip(),
            route=item.get("route", "").strip(), frequency=item["frequency"].strip(),
            duration=item["duration"].strip(), quantity_prescribed=quantity,
            instructions=item.get("instructions", "").strip(),
        )
    AuditLog.objects.create(model_name="Prescription", object_id=str(prescription.pk), action=AuditLog.Action.CREATE,
                            performed_by=prescribed_by, details=f"إنشاء وصفة للمريض #{patient.pk} بعدد {len(seen)} دواء.")
    return prescription


@transaction.atomic
def dispense_prescription_item(*, prescription_item_id, quantity, dispensed_by):
    if getattr(dispensed_by, "role", None) not in {"PHARMACIST", "ADMIN"}:
        raise ValidationError(_("صرف الأدوية متاح للصيدلي أو مدير النظام فقط."))
    item = PrescriptionItem.objects.select_for_update(of=("self",)).select_related("prescription", "medication").get(pk=prescription_item_id)
    prescription = Prescription.objects.select_for_update(of=("self",)).select_related("patient", "visit").get(pk=item.prescription_id)
    item.medication = Medication.objects.select_for_update().get(pk=item.medication_id)
    if prescription.status == Prescription.Status.CANCELLED:
        raise ValidationError(_("لا يمكن صرف وصفة ملغاة."))
    quantity = _validated_integer(quantity, field_name=_("كمية الصرف"))
    if quantity > item.remaining_quantity:
        raise ValidationError(_("الكمية المطلوبة تتجاوز المتبقي في الوصفة."))
    if item.medication.sale_price <= 0:
        raise ValidationError(_("لم يتم تحديد سعر بيع صالح لهذا الدواء؛ يجب على الإدارة ضبط السعر قبل الصرف."))
    remaining = quantity
    batches = list(StockBatch.objects.select_for_update().filter(
        medication=item.medication, expiry_date__gt=timezone.localdate(), quantity__gt=0, branch=_stock_branch()
    ).order_by("expiry_date", "id"))
    available = sum(batch.quantity for batch in batches)
    if available < quantity:
        raise ValidationError(_("المخزون الصالح غير كافٍ. المتاح: %(available)s.") % {"available": available})
    created_records = []
    for batch in batches:
        if not remaining:
            break
        taken = min(batch.quantity, remaining)
        batch.quantity -= taken
        batch.save(update_fields=["quantity", "updated_at"])
        dispense_record = DispenseRecord.objects.create(
            prescription_item=item, batch=batch, quantity=taken, dispensed_by=dispensed_by
        )
        StockMovement.objects.create(
            batch=batch, movement_type=StockMovement.MovementType.DISPENSE,
            direction=StockMovement.Direction.OUT, quantity=taken,
            recorded_by=dispensed_by, dispense_record=dispense_record,
        )
        created_records.append(dispense_record)
        from billing.services import add_pharmacy_dispense_item
        add_pharmacy_dispense_item(
            patient=prescription.patient, visit=prescription.visit,
            dispense_record=dispense_record, medication=item.medication,
            quantity=taken, unit_price=item.medication.sale_price, recorded_by=dispensed_by,
        )
        remaining -= taken
    item.quantity_dispensed += quantity
    item.save(update_fields=["quantity_dispensed", "updated_at"])
    if not prescription.items.filter(quantity_dispensed__lt=F("quantity_prescribed")).exists():
        prescription.status = Prescription.Status.DISPENSED
    elif prescription.items.filter(quantity_dispensed__gt=0).exists():
        prescription.status = Prescription.Status.PARTIAL
    prescription.save(update_fields=["status", "updated_at"])
    AuditLog.objects.create(model_name="Prescription", object_id=str(prescription.pk), action=AuditLog.Action.UPDATE,
                            performed_by=dispensed_by, details=f"صرف {quantity} من الدواء #{item.medication_id} للوصفة #{prescription.pk}.")
    return created_records



@transaction.atomic
def create_purchase_order(*, supplier_id, created_by, items, notes=""):
    """Create a draft pharmacy purchase order; stock is untouched until receipt."""
    if getattr(created_by, "role", None) not in {"PHARMACIST", "ADMIN"}:
        raise ValidationError(_("إنشاء طلبات الشراء متاح للصيدلي أو مدير النظام فقط."))
    items = list(items)
    if not items:
        raise ValidationError(_("يجب أن يحتوي طلب الشراء على بند واحد على الأقل."))
    from .models import PurchaseOrder, PurchaseOrderItem, Supplier
    supplier = Supplier.objects.select_for_update().get(pk=supplier_id, is_active=True)
    # Lock medication rows in a stable order. This serializes competing purchase-order
    # drafts/receipts for the same lot and avoids order-dependent lock cycles.
    medication_ids = []
    for data in items:
        medication_id = data.get("medication_id")
        if medication_id in medication_ids:
            raise ValidationError(_("لا يمكن تكرار الدواء نفسه في طلب الشراء الواحد."))
        medication_ids.append(medication_id)
    locked_medications = list(
        Medication.objects.select_for_update().filter(pk__in=medication_ids, is_active=True).order_by("pk")
    )
    medications = {medication.pk: medication for medication in locked_medications}
    if len(medications) != len(set(medication_ids)):
        raise ValidationError(_("يوجد دواء غير موجود أو غير فعال ضمن طلب الشراء."))
    order = PurchaseOrder.objects.create(supplier=supplier, created_by=created_by, notes=notes, branch=_stock_branch())
    for data in items:
        medication = medications[data["medication_id"]]
        expiry_date = data["expiry_date"]
        quantity = _validated_integer(data["quantity"], field_name=_("كمية طلب الشراء"))
        unit_cost = _validated_decimal(data["unit_cost"], field_name=_("تكلفة الشراء"))
        if expiry_date <= timezone.localdate():
            raise ValidationError(_("لا يمكن طلب تشغيلة منتهية أو تنتهي اليوم."))
        batch_number = (data.get("batch_number") or "").strip()
        if not batch_number:
            raise ValidationError(_("رقم التشغيلة مطلوب."))
        if StockBatch.objects.filter(medication=medication, batch_number=batch_number, branch=_stock_branch()).exists():
            raise ValidationError(_("رقم التشغيلة %(batch_number)s مسجل مسبقاً لهذا الدواء.") % {"batch_number": batch_number})
        if PurchaseOrderItem.objects.filter(
            medication=medication, batch_number=batch_number,
            order__status__in=[PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.RECEIVED],
        ).exists():
            raise ValidationError(_("رقم التشغيلة %(batch_number)s موجود مسبقاً في طلب شراء غير ملغى.") % {"batch_number": batch_number})
        PurchaseOrderItem.objects.create(
            order=order, medication=medication, batch_number=batch_number,
            expiry_date=expiry_date, quantity=quantity, unit_cost=unit_cost,
        )
    AuditLog.objects.create(
        model_name="PurchaseOrder", object_id=str(order.pk), action=AuditLog.Action.CREATE,
        performed_by=created_by, details=f"إنشاء طلب شراء صيدلي #{order.pk} للمورد {supplier.name}.",
    )
    return order


@transaction.atomic
def receive_purchase_order(*, order_id, received_by):
    """Receive every line once, atomically, and create corresponding stock batches."""
    if getattr(received_by, "role", None) not in {"PHARMACIST", "ADMIN"}:
        raise ValidationError(_("استلام طلبات الشراء متاح للصيدلي أو مدير النظام فقط."))
    from .models import PurchaseOrder
    order = PurchaseOrder.objects.select_for_update(of=("self",)).select_related("supplier").get(pk=order_id)
    if order.status != PurchaseOrder.Status.DRAFT:
        raise ValidationError(_("لا يمكن استلام طلب شراء ليس في حالة مسودة."))
    lines = list(order.items.select_related("medication").order_by("medication_id", "pk"))
    if not lines:
        raise ValidationError(_("طلب الشراء فارغ ولا يمكن استلامه."))
    medication_ids = sorted({line.medication_id for line in lines})
    locked_medications = list(Medication.objects.select_for_update().filter(pk__in=medication_ids).order_by("pk"))
    if len(locked_medications) != len(medication_ids):
        raise ValidationError(_("تعذر العثور على جميع الأدوية المرتبطة بطلب الشراء."))
    today = timezone.localdate()
    for line in lines:
        if line.expiry_date <= today:
            raise ValidationError(_("انتهت صلاحية التشغيلة %(batch_number)s قبل الاستلام.") % {"batch_number": line.batch_number})
        if StockBatch.objects.filter(medication=line.medication, batch_number=line.batch_number, branch=order.branch_id).exists():
            raise ValidationError(_("التشغيلة %(batch_number)s مسجلة مسبقاً؛ لم يتم استلام أي بند.") % {"batch_number": line.batch_number})
    created_batches = []
    for line in lines:
        batch = StockBatch.objects.create(
            branch=order.branch, medication=line.medication, batch_number=line.batch_number,
            expiry_date=line.expiry_date, quantity=line.quantity,
            purchase_unit_cost=line.unit_cost, supplier_name=order.supplier.name,
            supplier=order.supplier,
        )
        StockMovement.objects.create(
            batch=batch, movement_type=StockMovement.MovementType.PURCHASE_RECEIPT,
            direction=StockMovement.Direction.IN, quantity=line.quantity,
            recorded_by=received_by, purchase_order_item=line,
        )
        created_batches.append(batch)
    order.status = PurchaseOrder.Status.RECEIVED
    order.received_by = received_by
    order.received_at = timezone.now()
    order.save(update_fields=["status", "received_by", "received_at", "updated_at"])
    # إنشاء الذمة المالية ضمن المعاملة نفسها، عبر خدمة المحاسبة الوحيدة.
    from accounting.services import create_supplier_bill_from_purchase_order
    supplier_bill = create_supplier_bill_from_purchase_order(order_id=order.pk, created_by=received_by)
    AuditLog.objects.create(
        model_name="PurchaseOrder", object_id=str(order.pk), action=AuditLog.Action.UPDATE,
        performed_by=received_by, details=f"استلام طلب الشراء #{order.pk} وإنشاء {len(created_batches)} تشغيلات مخزون.",
    )
    # إرجاع التشغيلات كما كان العقد السابق؛ الذمة متاحة عبر order.supplier_bill.
    return created_batches


@transaction.atomic
def cancel_purchase_order(*, order_id, cancelled_by, reason):
    if getattr(cancelled_by, "role", None) not in {"PHARMACIST", "ADMIN"}:
        raise ValidationError(_("إلغاء طلبات الشراء متاح للصيدلي أو مدير النظام فقط."))
    from .models import PurchaseOrder
    order = PurchaseOrder.objects.select_for_update().get(pk=order_id)
    if order.status != PurchaseOrder.Status.DRAFT:
        raise ValidationError(_("يمكن إلغاء طلب الشراء قبل الاستلام فقط."))
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError(_("يجب إدخال سبب إلغاء طلب الشراء."))
    order.status = PurchaseOrder.Status.CANCELLED
    order.notes = (order.notes + "\n" + _("سبب الإلغاء: %(reason)s") % {"reason": reason}).strip()
    order.save(update_fields=["status", "notes", "updated_at"])
    AuditLog.objects.create(
        model_name="PurchaseOrder", object_id=str(order.pk), action=AuditLog.Action.UPDATE,
        performed_by=cancelled_by, details=f"إلغاء طلب الشراء #{order.pk}. السبب: {reason}",
    )
    return order


@transaction.atomic
def set_medication_sale_price(*, medication_id, sale_price, updated_by):
    if getattr(updated_by, "role", None) not in {"ADMIN", "ACCOUNTANT"}:
        raise ValidationError(_("تعديل أسعار بيع الأدوية متاح لمدير النظام أو المحاسب فقط."))
    medication = Medication.objects.select_for_update().get(pk=medication_id)
    value = _validated_decimal(sale_price, field_name=_("سعر البيع"), minimum=Decimal("0.01"))
    if value <= 0:
        raise ValidationError(_("سعر بيع الدواء يجب أن يكون أكبر من صفر."))
    previous = medication.sale_price
    medication.sale_price = value
    medication.save(update_fields=["sale_price", "updated_at"])
    AuditLog.objects.create(
        model_name="Medication", object_id=str(medication.pk), action=AuditLog.Action.UPDATE,
        performed_by=updated_by,
        details=f"تعديل سعر بيع الدواء #{medication.pk} من {previous} إلى {value}.",
    )
    return medication
