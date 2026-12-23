"""
مولّدات الإشعارات الداخلية عبر إشارات النماذج (لا تعديل على الـ views).

القواعد:
- لا يُرسَل شيء خارج النظام (بريد/SMS)؛ هذه إشعارات داخلية فقط (انظر models.py).
- الإنشاء بعد نجاح المعاملة (`transaction.on_commit`) وداخل try/except: أي خلل هنا لا يفسد
  العملية الأصلية (حجز، طلب تحليل، فاتورة...).
- لا تكرار: لا يُنشأ إشعار مطابق (نفس المستخدم والنص والكائن) لا يزال غير مقروء.

الإشعارات:
  موعد أُلغي          → الاستقبال + الطبيب
  طلب تحليل جديد      → فنيو المختبر؛ اكتمال التحليل → الطبيب الطالب
  طلب أشعة جديد       → فنيو الأشعة؛ اكتمال الأشعة → الطالب
  وصفة جديدة          → الصيادلة؛ نقص مخزون دواء بعد الصرف → الصيادلة
  فاتورة جديدة        → المحاسبون (إن لم يُنشئها محاسب)
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.utils.translation import gettext as _

from accounts.models import User, UserRole

from .models import Notification, NotificationType

logger = logging.getLogger(__name__)


def _users_with_role(role):
    return list(User.objects.filter(role=role, is_active=True))


def _notify(users, notification_type, message, related_object=None):
    """ينشئ الإشعار لكل مستخدم بعد الـ commit، دون تكرار غير المقروء، ودون كسر العملية الأصلية."""
    recipients = {user.pk: user for user in users if user is not None and getattr(user, "pk", None)}
    if not recipients:
        return
    model_name = related_object.__class__.__name__ if related_object is not None else ""
    object_id = str(related_object.pk) if related_object is not None else ""

    def _create():
        try:
            for user in recipients.values():
                exists = Notification.objects.filter(
                    user=user, is_read=False, message=message, related_model_name=model_name, related_object_id=object_id
                ).exists()
                if not exists:
                    Notification.objects.create(
                        user=user, notification_type=notification_type, message=message,
                        related_model_name=model_name, related_object_id=object_id,
                    )
        except Exception:  # noqa: BLE001 - الإشعار ثانوي ولا يجوز أن يكسر الحجز/الطلب/الفاتورة
            logger.exception("Failed to create notifications")

    transaction.on_commit(_create)


# اسم عام للاستخدام من أوامر الإدارة وغيرها.
notify_users = _notify


def _stash_old_status(sender, instance, **kwargs):
    """يحفظ الحالة السابقة على الكائن لاكتشاف الانتقال في post_save."""
    old = None
    if instance.pk:
        try:
            old = sender.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
        except Exception:  # noqa: BLE001
            old = None
    instance._mc_old_status = old


def _became(instance, created, target):
    return instance.status == target and (created or getattr(instance, "_mc_old_status", None) != target)


# ---- المواعيد ------------------------------------------------------------
def appointment_saved(sender, instance, created, **kwargs):
    from appointments.models import AppointmentStatus
    if created or not _became(instance, created, AppointmentStatus.CANCELLED):
        return
    users = _users_with_role(UserRole.RECEPTIONIST)
    if instance.doctor_id and instance.doctor.user_id:
        users.append(instance.doctor.user)
    message = _("أُلغي موعد %(patient)s بتاريخ %(date)s الساعة %(time)s.") % {
        "patient": instance.patient.full_name, "date": instance.date, "time": instance.start_time}
    _notify(users, NotificationType.APPOINTMENT, message, instance)


# ---- المختبر -------------------------------------------------------------
def lab_order_saved(sender, instance, created, **kwargs):
    from laboratory.models import LabOrder
    if created:
        message = _("طلب تحليل جديد للمريض %(patient)s (الأولوية: %(priority)s).") % {
            "patient": instance.patient.full_name, "priority": instance.get_priority_display()}
        _notify(_users_with_role(UserRole.LAB_TECHNICIAN), NotificationType.GENERAL, message, instance)
    elif _became(instance, created, LabOrder.Status.COMPLETED):
        target = instance.ordered_by.user if instance.ordered_by_id else instance.created_by
        message = _("اكتملت نتائج التحليل للمريض %(patient)s.") % {"patient": instance.patient.full_name}
        _notify([target], NotificationType.GENERAL, message, instance)
        patient_user = getattr(instance.patient, "user", None)
        if patient_user is not None and patient_user.is_active:
            _notify([patient_user], NotificationType.GENERAL, _("نتائج تحاليلك جاهزة. يمكنك الاطلاع عليها من بوابتك."), instance)


# ---- الأشعة --------------------------------------------------------------
def radiology_order_saved(sender, instance, created, **kwargs):
    from radiology.models import RadiologyOrder
    if created:
        message = _("طلب أشعة جديد للمريض %(patient)s.") % {"patient": instance.patient.full_name}
        _notify(_users_with_role(UserRole.RADIOLOGY_TECHNICIAN), NotificationType.GENERAL, message, instance)
    elif _became(instance, created, RadiologyOrder.Status.COMPLETED):
        message = _("اكتملت دراسة الأشعة للمريض %(patient)s.") % {"patient": instance.patient.full_name}
        _notify([instance.requested_by], NotificationType.GENERAL, message, instance)


# ---- الصيدلية ------------------------------------------------------------
def prescription_saved(sender, instance, created, **kwargs):
    if not created:
        return
    message = _("وصفة جديدة بانتظار الصرف للمريض %(patient)s.") % {"patient": instance.patient.full_name}
    _notify(_users_with_role(UserRole.PHARMACIST), NotificationType.GENERAL, message, instance)


def stock_movement_saved(sender, instance, created, **kwargs):
    if not created or instance.direction != "OUT":
        return
    medication = instance.batch.medication
    if medication.reorder_level and medication.needs_reorder:
        message = _("المخزون منخفض للدواء %(name)s (الكمية المتاحة %(qty)s).") % {
            "name": str(medication), "qty": medication.available_quantity}
        _notify(_users_with_role(UserRole.PHARMACIST), NotificationType.GENERAL, message, medication)


# ---- الفوترة -------------------------------------------------------------
def invoice_saved(sender, instance, created, **kwargs):
    if not created:
        return
    creator = instance.created_by
    if creator is not None and creator.role == UserRole.ACCOUNTANT:
        return
    message = _("فاتورة جديدة رقم %(number)s للمريض %(patient)s.") % {
        "number": instance.pk, "patient": instance.patient.full_name}
    _notify(_users_with_role(UserRole.ACCOUNTANT), NotificationType.BILLING, message, instance)


def connect():
    """يُستدعى من NotificationsConfig.ready(). المراجع نصية كسولة لتفادي استيراد دائري."""
    for model in ("appointments.Appointment", "laboratory.LabOrder", "radiology.RadiologyOrder"):
        pre_save.connect(_stash_old_status, sender=model, dispatch_uid=f"mc_stash_{model}")
    post_save.connect(appointment_saved, sender="appointments.Appointment", dispatch_uid="mc_appt_saved")
    post_save.connect(lab_order_saved, sender="laboratory.LabOrder", dispatch_uid="mc_lab_saved")
    post_save.connect(radiology_order_saved, sender="radiology.RadiologyOrder", dispatch_uid="mc_rad_saved")
    post_save.connect(prescription_saved, sender="pharmacy.Prescription", dispatch_uid="mc_rx_saved")
    post_save.connect(stock_movement_saved, sender="pharmacy.StockMovement", dispatch_uid="mc_stock_saved")
    post_save.connect(invoice_saved, sender="billing.Invoice", dispatch_uid="mc_invoice_saved")
