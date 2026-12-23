"""
نموذج تطبيق notifications: الإشعار الداخلي.

قرار تصميمي متسق مع medical_records.AuditLog (الدورة 44): الكائن
المرتبط يُشار إليه بحقلين نصّيين بسيطين (related_model_name +
related_object_id) بدل GenericForeignKey من contenttypes — لنفس
السبب (تفادي اعتماد إضافي في هذه المرحلة، وقابلية إعادة النظر لاحقاً
بقرار موثَّق إن احتاج المشروع استعلامات معقدة عبر العلاقة).
"""
from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class NotificationType(models.TextChoices):
    APPOINTMENT = "APPOINTMENT", "موعد"
    REFERRAL = "REFERRAL", "تحويل طبي"
    FOLLOWUP = "FOLLOWUP", "متابعة"
    BILLING = "BILLING", "فوترة"
    GENERAL = "GENERAL", "عام"


class Notification(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications", verbose_name="المستخدم"
    )
    notification_type = models.CharField(max_length=20, choices=NotificationType.choices, verbose_name="النوع")
    message = models.TextField(verbose_name="نص الإشعار")

    related_model_name = models.CharField(max_length=100, blank=True, verbose_name="اسم النموذج المرتبط")
    related_object_id = models.CharField(max_length=50, blank=True, verbose_name="معرِّف الكائن المرتبط")

    is_read = models.BooleanField(default=False, verbose_name="تمت قراءته")

    # ============================================================
    # الفارق الجوهري الموثَّق بوضوح: إنشاء الإشعار داخل النظام شيء،
    # وإرساله فعلياً عبر قناة خارجية (بريد/SMS) شيء آخر مختلف تماماً.
    # is_sent_internally=True دائماً فور الإنشاء (الإشعار موجود في
    # النظام ويظهر للمستخدم عند دخوله). is_sent_externally يبقى
    # False افتراضياً ولا يُغيَّر إلى True إلا من كود تكامل خارجي
    # فعلي (لا يوجد بعد في هذا الإصدار) — تطبيقاً حرفياً لقاعدة "عدم
    # الادعاء بإرسال إشعارات حقيقية دون تكامل فعال"
    # (docs/ARCHITECTURE.md).
    # ============================================================
    is_sent_internally = models.BooleanField(default=True, verbose_name="أُنشئ داخل النظام")
    is_sent_externally = models.BooleanField(
        default=False,
        verbose_name="أُرسل فعلياً عبر قناة خارجية",
        help_text="يبقى False دائماً في هذا الإصدار؛ لا يوجد تكامل بريد/SMS فعلي مُفعَّل.",
    )
    external_send_failed = models.BooleanField(
        default=False,
        verbose_name="فشل الإرسال الخارجي",
        help_text="يُستخدم لاحقاً عند تفعيل تكامل خارجي فعلي، لتسجيل الفشل دون إفساد بيانات الموعد/التحويل المرتبط (docs/ARCHITECTURE.md §13).",
    )

    class Meta:
        verbose_name = "إشعار"
        verbose_name_plural = "الإشعارات"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read"])]

    def __str__(self):
        return f"إشعار [{self.get_notification_type_display()}] — {self.user} — {'مقروء' if self.is_read else 'غير مقروء'}"


class AppointmentReminder(models.Model):
    """سجل تذكيرات المواعيد المُرسلة للمرضى (رسالة قبل الموعد). تذكير واحد لكل موعد ونوع.

    القناة الفعلية يحددها `MCMS_REMINDER_BACKEND` (reminder_backends.py): console = تسجيل فقط، webhook = إرسال لبوابة SMS/واتساب.
    """

    class Status(models.TextChoices):
        SENT = "SENT", "أُرسل"
        LOGGED = "LOGGED", "سُجّل فقط (بلا مزوّد)"
        FAILED = "FAILED", "فشل"

    appointment = models.ForeignKey(
        "appointments.Appointment", on_delete=models.CASCADE, related_name="reminders", verbose_name="الموعد"
    )
    kind = models.CharField(max_length=10, default="H24", verbose_name="النوع")
    status = models.CharField(max_length=10, choices=Status.choices, verbose_name="الحالة")
    phone = models.CharField(max_length=40, blank=True, verbose_name="الهاتف")
    error = models.CharField(max_length=255, blank=True, verbose_name="الخطأ")
    attempts = models.PositiveSmallIntegerField(default=1, verbose_name="عدد المحاولات")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")

    class Meta:
        verbose_name = "تذكير موعد"
        verbose_name_plural = "تذكيرات المواعيد"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["appointment", "kind"], name="reminder_unique_per_kind"),
        ]

    def __str__(self):
        return f"{self.appointment_id} [{self.kind}] {self.status}"
