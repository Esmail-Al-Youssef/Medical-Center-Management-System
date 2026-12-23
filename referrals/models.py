"""
نماذج تطبيق referrals: التحويل الطبي وسجل تغييرات حالته.

يعتمد على medical_records (Visit)، departments (Doctor، Specialty)،
patients (Patient)، accounts — متوافق مع سلسلة الاعتماديات
(referrals أعلى من medical_records في docs/ARCHITECTURE.md).

جدول الحالات والانتقالات المسموحة معرَّف هنا كبيانات (REFERRAL_
TRANSITIONS)، لكن **تطبيق هذا الجدول فعلياً** (التحقق من الصلاحية،
رفع الاستثناء عند انتقال غير مسموح، تسجيل التاريخ) يتم في
referrals/state_machine.py (الملف التالي)، وليس هنا — فصل بين
"البيانات الوصفية للحالات" (هنا) و"منطق تطبيقها" (هناك)، تماشياً مع
فصل النماذج عن منطق الأعمال المعقَّد.
"""
from django.conf import settings
from django.db import models

from appointments.models import Appointment
from departments.models import Doctor, Specialty
from medical_records.models import Visit
from patients.models import Patient


class ReferralStatus(models.TextChoices):
    DRAFT = "DRAFT", "مسوَّدة"
    SENT = "SENT", "مُرسَل"
    ACCEPTED = "ACCEPTED", "مقبول"
    NEEDS_INFORMATION = "NEEDS_INFORMATION", "يحتاج معلومات إضافية"
    DECLINED = "DECLINED", "مرفوض"
    SCHEDULED = "SCHEDULED", "مجدول"
    IN_PROGRESS = "IN_PROGRESS", "قيد التنفيذ"
    COMPLETED = "COMPLETED", "مكتمل"
    CLOSED = "CLOSED", "مغلق"
    CANCELLED = "CANCELLED", "ملغى"


class ReferralPriority(models.TextChoices):
    ROUTINE = "ROUTINE", "عادية"
    URGENT = "URGENT", "عاجلة"
    EMERGENCY = "EMERGENCY", "طارئة"


# جدول الانتقالات المسموحة، مطابق حرفياً لجدول آلة الحالات المعتمد في
# docs/ARCHITECTURE.md. المفتاح هو الحالة الحالية، والقيمة
# قائمة الحالات التالية المسموحة منها. DECLINED وCANCELLED نهائيتان
# (لا تظهران كمفاتيح هنا لأنه لا يُسمح بالانتقال منهما لأي حالة أخرى).
REFERRAL_TRANSITIONS = {
    ReferralStatus.DRAFT: [ReferralStatus.SENT, ReferralStatus.CANCELLED],
    ReferralStatus.SENT: [
        ReferralStatus.ACCEPTED,
        ReferralStatus.DECLINED,
        ReferralStatus.NEEDS_INFORMATION,
        ReferralStatus.CANCELLED,
    ],
    ReferralStatus.NEEDS_INFORMATION: [ReferralStatus.SENT],
    ReferralStatus.ACCEPTED: [ReferralStatus.SCHEDULED, ReferralStatus.CANCELLED],
    ReferralStatus.SCHEDULED: [ReferralStatus.IN_PROGRESS, ReferralStatus.CANCELLED],
    ReferralStatus.IN_PROGRESS: [ReferralStatus.COMPLETED],
    ReferralStatus.COMPLETED: [ReferralStatus.CLOSED],
    # DECLINED وCLOSED وCANCELLED: قوائم فارغة ضمنياً (غير موجودة
    # كمفاتيح)، أي لا يوجد أي انتقال مسموح منها — نهائية فعلاً.
}


class Referral(models.Model):
    """
    لا يرث TimeStampedModel مباشرة؛ بدلاً من ذلك يُعرِّف created_at
    وsent_at بشكل صريح منفصل (وليس created_at/updated_at فقط)، لأن
    "تاريخ الإنشاء" و"تاريخ الإرسال الفعلي" حدثان مختلفان منطقياً
    هنا تحديداً (تحويل قد يبقى DRAFT لفترة قبل إرساله فعلياً) —
    التمييز بينهما مهم طبياً وإدارياً، فلا يكفي حقل created_at وحده.
    """
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="referrals", verbose_name="الفرع"
    )

    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="referrals", verbose_name="المريض"
    )
    referring_doctor = models.ForeignKey(
        Doctor, on_delete=models.PROTECT, related_name="referrals_sent", verbose_name="الطبيب المحوِّل"
    )
    target_doctor = models.ForeignKey(
        Doctor,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="referrals_received",
        verbose_name="الطبيب المستقبِل",
        help_text="قد لا يُحدَّد طبيب بعينه عند الإنشاء، بل تخصص فقط؛ يُحدَّد لاحقاً.",
    )
    target_specialty = models.ForeignKey(
        Specialty, on_delete=models.PROTECT, related_name="referrals", verbose_name="التخصص المطلوب"
    )
    source_visit = models.ForeignKey(
        Visit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="referrals_created",
        verbose_name="الزيارة المصدر",
    )

    reason = models.TextField(verbose_name="سبب التحويل")
    priority = models.CharField(
        max_length=10, choices=ReferralPriority.choices, default=ReferralPriority.ROUTINE, verbose_name="الأولوية"
    )
    clinical_details = models.TextField(blank=True, verbose_name="التفاصيل السريرية الضرورية")

    status = models.CharField(
        max_length=20, choices=ReferralStatus.choices, default=ReferralStatus.DRAFT, verbose_name="الحالة الحالية"
    )
    decline_reason = models.TextField(blank=True, verbose_name="سبب الرفض")
    additional_info_request = models.TextField(blank=True, verbose_name="المعلومات الإضافية المطلوبة")

    resulting_appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="originating_referral",
        verbose_name="الموعد الناتج",
    )
    resulting_visit = models.ForeignKey(
        Visit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="originating_referral",
        verbose_name="الزيارة الناتجة",
    )
    return_report = models.TextField(blank=True, verbose_name="تقرير العودة للطبيب المحوِّل")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    sent_at = models.DateTimeField(null=True, blank=True, verbose_name="تاريخ الإرسال الفعلي")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")

    class Meta:
        verbose_name = "تحويل طبي"
        verbose_name_plural = "التحويلات الطبية"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["referring_doctor", "status"]),
            models.Index(fields=["target_doctor", "status"]),
        ]

    def __str__(self):
        return f"تحويل {self.patient} — {self.referring_doctor} ← {self.target_specialty} ({self.get_status_display()})"


class ReferralStatusHistory(models.Model):
    """سجل زمني لكل تغيير حالة فعلي لتحويل — وليس فقط الحالة الحالية."""

    referral = models.ForeignKey(
        Referral, on_delete=models.CASCADE, related_name="status_history", verbose_name="التحويل"
    )
    from_status = models.CharField(max_length=20, choices=ReferralStatus.choices, verbose_name="من حالة")
    to_status = models.CharField(max_length=20, choices=ReferralStatus.choices, verbose_name="إلى حالة")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="referral_status_changes", verbose_name="غيَّره"
    )
    changed_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ التغيير")
    note = models.TextField(blank=True, verbose_name="ملاحظة")

    class Meta:
        verbose_name = "سجل تغيير حالة تحويل"
        verbose_name_plural = "سجلات تغييرات حالات التحويلات"
        ordering = ["-changed_at"]

    def __str__(self):
        return f"{self.referral} — {self.from_status} → {self.to_status} ({self.changed_at:%Y-%m-%d %H:%M})"
