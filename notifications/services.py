"""
منطق أعمال تطبيق notifications.

create_notification() هي نقطة الدخول الموصى بها لإنشاء إشعار من أي
تطبيق آخر (appointments، referrals، followups، billing) — بدل إنشاء
Notification مباشرة في كل مكان، لضمان اتساق is_sent_internally/
is_sent_externally عبر كل المشروع.
"""
from django.utils.translation import gettext as _
from .models import Notification, NotificationType


def create_notification(*, user, notification_type: str, message: str, related_object=None):
    """
    ينشئ إشعاراً داخلياً فعلياً (is_sent_internally=True تلقائياً عبر
    القيمة الافتراضية في models.py، الدورة 74). لا يحاول إرسال بريد
    أو SMS — هذه الدالة لا تملك ولا تدّعي أي تكامل خارجي.

    related_object اختياري: إن مُرِّر (أي نموذج Django عادي)، يُستخرج
    منه model_name وpk تلقائياً لحقلي related_model_name/
    related_object_id، بدل إجبار المستدعي على استخراجهما يدوياً في
    كل استدعاء.
    """
    related_model_name = ""
    related_object_id = ""
    if related_object is not None:
        related_model_name = related_object.__class__.__name__
        related_object_id = str(related_object.pk)

    return Notification.objects.create(
        user=user,
        notification_type=notification_type,
        message=message,
        related_model_name=related_model_name,
        related_object_id=related_object_id,
    )


def notify_appointment_booked(appointment):
    """إشعار الطبيب بموعد جديد؛ يُستدعى عند إنشاء الموعد داخل معاملة ذرّية."""
    return create_notification(
        user=appointment.doctor.user,
        notification_type=NotificationType.APPOINTMENT,
        message=_("لديك موعد جديد مع %(patient_name)s بتاريخ %(date)s الساعة %(start_time)s.") % {"patient_name": appointment.patient.full_name, "date": appointment.date, "start_time": appointment.start_time},
        related_object=appointment,
    )
