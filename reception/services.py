from django.utils.translation import gettext as _
from django.core.exceptions import ValidationError
from django.db import transaction
from medical_records.models import AuditLog
from .models import CheckIn
from appointments.models import Appointment

@transaction.atomic
def register_arrival(*, patient, appointment=None, chief_complaint="", registered_by):
    if getattr(registered_by, "role", None) not in {"ADMIN", "RECEPTIONIST"}:
        raise ValidationError(_("تسجيل الوصول متاح للاستقبال أو المدير فقط."))
    if appointment:
        appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
        if appointment.patient_id != patient.pk:
            raise ValidationError(_("الموعد المحدد لا يخص هذا المريض."))
        if appointment.status not in {"SCHEDULED", "CONFIRMED"}:
            raise ValidationError(_("لا يمكن تسجيل الوصول لموعد ملغى أو منتهٍ أو لم يحضر صاحبه."))
        existing = CheckIn.objects.filter(appointment=appointment).first()
        if existing:
            raise ValidationError(_("تم تسجيل وصول هذا الموعد مسبقاً."))
    checkin = CheckIn.objects.create(patient=patient, appointment=appointment, chief_complaint=chief_complaint.strip(), registered_by=registered_by)
    AuditLog.objects.create(model_name="CheckIn", object_id=str(checkin.pk), action=AuditLog.Action.CREATE, performed_by=registered_by, details="تسجيل وصول المريض إلى المركز.")
    return checkin

@transaction.atomic
def update_checkin(*, checkin_id, actor, target_status=None, priority=None, triage_notes=None):
    checkin = CheckIn.objects.select_for_update(of=("self",)).select_related("appointment__doctor").get(pk=checkin_id)
    role = getattr(actor, "role", None)
    if role == "DOCTOR":
        doctor = getattr(actor, "doctor_profile", None)
        if doctor is None or checkin.appointment_id is None or checkin.appointment.doctor_id != doctor.pk:
            raise ValidationError(_("يمكن للطبيب تحديث حالة مراجعيه المرتبطين بمواعيده فقط."))
    if priority is not None or triage_notes is not None or target_status == CheckIn.Status.TRIAGED:
        if role not in {"ADMIN", "NURSE", "RECEPTIONIST"}:
            raise ValidationError(_("تحديث الفرز متاح للاستقبال أو التمريض أو المدير فقط."))
        if checkin.status not in {CheckIn.Status.WAITING, CheckIn.Status.TRIAGED}:
            raise ValidationError(_("لا يمكن تعديل الفرز بعد دخول المريض للمعاينة."))
        if priority is not None:
            checkin.priority = priority
        if triage_notes is not None:
            checkin.triage_notes = triage_notes.strip()
        if target_status == CheckIn.Status.TRIAGED:
            checkin.status = target_status
            checkin.triaged_by = actor
    elif target_status in {CheckIn.Status.IN_CONSULTATION, CheckIn.Status.COMPLETED, CheckIn.Status.CANCELLED}:
        allowed = {"ADMIN", "DOCTOR"} if target_status == CheckIn.Status.IN_CONSULTATION else {"ADMIN", "RECEPTIONIST", "DOCTOR"}
        if role not in allowed:
            raise ValidationError(_("لا تملك صلاحية تنفيذ انتقال الحالة المطلوب."))
        allowed_sources = {CheckIn.Status.TRIAGED, CheckIn.Status.WAITING} if target_status == CheckIn.Status.IN_CONSULTATION else {CheckIn.Status.WAITING, CheckIn.Status.TRIAGED, CheckIn.Status.IN_CONSULTATION}
        if checkin.status not in allowed_sources:
            raise ValidationError(_("انتقال الحالة غير مسموح من الحالة الحالية."))
        checkin.status = target_status
    else:
        raise ValidationError(_("لا يوجد تغيير صالح لتطبيقه."))
    checkin.save(update_fields=["status", "priority", "triage_notes", "triaged_by", "updated_at"])
    AuditLog.objects.create(model_name="CheckIn", object_id=str(checkin.pk), action=AuditLog.Action.UPDATE, performed_by=actor, details=f"تحديث حالة/أولوية وصول المريض: {checkin.get_status_display()} / {checkin.get_priority_display()}.")
    return checkin
