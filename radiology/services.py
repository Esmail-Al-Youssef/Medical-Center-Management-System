from django.utils.translation import gettext as _
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from pathlib import Path
from uuid import uuid4
from medical_records.models import AuditLog
from .models import RadiologyOrder
from .validators import (
    validate_radiology_extension, validate_radiology_file_size,
    validate_radiology_file_content,
)
from .security import scan_radiology_file_for_malware

@transaction.atomic
def create_radiology_order(*, patient, visit, modality, body_site, clinical_indication, requested_by):
    if getattr(requested_by, "role", None) not in {"ADMIN", "DOCTOR"}:
        raise ValidationError(_("إنشاء طلبات الأشعة متاح للطبيب أو المدير فقط."))
    if getattr(requested_by, "role", None) == "DOCTOR":
        doctor = getattr(requested_by, "doctor_profile", None)
        if doctor is None or visit is None or visit.doctor_id != doctor.pk:
            raise ValidationError(_("يجب ربط طلب الطبيب بزيارة تخصه."))
    if visit and visit.patient_id != patient.pk:
        raise ValidationError(_("الزيارة المحددة لا تخص هذا المريض."))
    if not body_site.strip() or not clinical_indication.strip():
        raise ValidationError(_("موضع التصوير والاستطباب السريري مطلوبان."))
    order = RadiologyOrder.objects.create(patient=patient, visit=visit, modality=modality, body_site=body_site.strip(), clinical_indication=clinical_indication.strip(), requested_by=requested_by)
    AuditLog.objects.create(model_name="RadiologyOrder", object_id=str(order.pk), action=AuditLog.Action.CREATE, performed_by=requested_by, details="إنشاء طلب تصوير طبي.")
    return order

@transaction.atomic
def transition_radiology_order(*, order_id, target_status, actor, report=None, assigned_to=None):
    order = RadiologyOrder.objects.select_for_update().get(pk=order_id)
    role = getattr(actor, "role", None)
    if role == "DOCTOR":
        doctor = getattr(actor, "doctor_profile", None)
        has_access = order.requested_by_id == actor.pk or (doctor is not None and order.visit_id and order.visit.doctor_id == doctor.pk)
        if not has_access:
            raise ValidationError(_("لا تملك صلاحية الوصول إلى طلب الأشعة هذا."))
    if target_status == RadiologyOrder.Status.IN_PROGRESS:
        if role not in {"ADMIN", "RADIOLOGY_TECHNICIAN"}:
            raise ValidationError(_("بدء تنفيذ طلب الأشعة متاح لفني الأشعة أو المدير فقط."))
        if order.status != RadiologyOrder.Status.REQUESTED:
            raise ValidationError(_("لا يمكن بدء هذا الطلب من حالته الحالية."))
        order.status = target_status
        order.assigned_to = assigned_to or actor
        fields = ["status", "assigned_to", "updated_at"]
    elif target_status == RadiologyOrder.Status.COMPLETED:
        # A clinical requester may view the report, but must not author or
        # approve the imaging result. Completion belongs to the assigned
        # radiology technician (or an administrator handling an exception).
        if role not in {"ADMIN", "RADIOLOGY_TECHNICIAN"}:
            raise ValidationError(_("اعتماد تقرير الأشعة متاح لفني الأشعة المسؤول أو مدير النظام فقط."))
        if order.status != RadiologyOrder.Status.IN_PROGRESS:
            raise ValidationError(_("يجب بدء تنفيذ الطلب قبل إكماله."))
        if role == "RADIOLOGY_TECHNICIAN" and order.assigned_to_id != actor.pk:
            raise ValidationError(_("لا يمكنك اعتماد طلب أشعة غير مسند إليك."))
        if not (report or "").strip():
            raise ValidationError(_("يجب إدخال تقرير الأشعة قبل اعتماد النتيجة."))
        order.status = target_status
        order.report = report.strip()
        order.completed_by = actor
        order.completed_at = timezone.now()
        fields = ["status", "report", "completed_by", "completed_at", "updated_at"]
    elif target_status == RadiologyOrder.Status.CANCELLED:
        if role not in {"ADMIN", "DOCTOR"}:
            raise ValidationError(_("إلغاء طلب الأشعة متاح للطبيب أو المدير فقط."))
        if order.status in {RadiologyOrder.Status.COMPLETED, RadiologyOrder.Status.CANCELLED}:
            raise ValidationError(_("لا يمكن إلغاء طلب مكتمل أو ملغى."))
        order.status = target_status
        fields = ["status", "updated_at"]
    else:
        raise ValidationError(_("انتقال الحالة المطلوب غير مدعوم."))
    order.save(update_fields=fields)
    AuditLog.objects.create(model_name="RadiologyOrder", object_id=str(order.pk), action=AuditLog.Action.UPDATE, performed_by=actor, details=f"تغيير حالة طلب الأشعة إلى {order.get_status_display()}.")
    return order


@transaction.atomic
def upload_radiology_attachment(*, order_id, uploaded_file, actor):
    """Validate, scan and privately store an attachment for its assigned order."""
    order = RadiologyOrder.objects.select_for_update().get(pk=order_id)
    role = getattr(actor, "role", None)
    if role == "RADIOLOGY_TECHNICIAN":
        if order.assigned_to_id != actor.pk:
            raise ValidationError(_("رفع المرفقات متاح للفني المسند إليه الطلب فقط."))
    elif role != "ADMIN":
        raise ValidationError(_("لا تملك صلاحية رفع مرفق لهذا الطلب."))
    if order.status != RadiologyOrder.Status.IN_PROGRESS:
        raise ValidationError(_("يجب أن يكون الطلب قيد التنفيذ قبل رفع المرفق."))
    if uploaded_file is None:
        raise ValidationError(_("اختر ملفاً لرفعه."))

    validate_radiology_extension(uploaded_file)
    validate_radiology_file_size(uploaded_file)
    validate_radiology_file_content(uploaded_file)
    scan_radiology_file_for_malware(uploaded_file)

    storage = order.image_file.storage
    previous_name = order.image_file.name
    suffix = Path(uploaded_file.name).suffix.lower()
    safe_name = f"{uuid4().hex}{suffix}"
    new_name = None
    try:
        order.image_file.save(safe_name, uploaded_file, save=False)
        new_name = order.image_file.name
        order.save(update_fields=["image_file", "updated_at"])
        AuditLog.objects.create(
            model_name="RadiologyOrder", object_id=str(order.pk),
            action=AuditLog.Action.UPDATE, performed_by=actor,
            details="رفع مرفق لطلب أشعة بعد التحقق الأمني.",
        )
    except Exception:
        if new_name:
            storage.delete(new_name)
        raise

    if previous_name and previous_name != new_name:
        transaction.on_commit(lambda: storage.delete(previous_name))
    return order
