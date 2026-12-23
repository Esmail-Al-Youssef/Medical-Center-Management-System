"""
نموذج تطبيق followups: متابعة المريض.

يعتمد على medical_records (Visit) وpatients (Patient) وaccounts،
وفق سلسلة الاعتماديات. لا يعتمد على referrals رغم أن المتابعة قد
تنتج أحياناً عن تحويل مكتمل — هذا الربط (إن احتاجه المشروع لاحقاً)
يُضاف من جانب referrals (الذي هو أعلى في السلسلة) لا من هنا، تفادياً
لعلاقة عكسية تخالف اتجاه الاعتماديات المعتمد.
"""
from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from medical_records.models import Visit
from patients.models import Patient


class FollowUpStatus(models.TextChoices):
    PENDING = "PENDING", "قيد الانتظار"
    DONE = "DONE", "تمت"
    MISSED = "MISSED", "فائتة"
    LATE = "LATE", "متأخرة"


class FollowUp(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="followups", verbose_name="الفرع"
    )
    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="followups", verbose_name="المريض"
    )
    visit = models.ForeignKey(
        Visit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="followups",
        verbose_name="الزيارة ذات الصلة",
    )
    treatment_plan_reference = models.TextField(
        blank=True,
        verbose_name="مرجع الخطة العلاجية",
        help_text="وصف مختصر للخطة العلاجية التي تُتابَع (لا يوجد نموذج TreatmentPlan منفصل في هذا الإصدار؛ هذا نص حر يشير إليها، عادة منسوخاً أو ملخَّصاً من visit.treatment_plan).",
    )

    scheduled_date = models.DateField(verbose_name="تاريخ المتابعة المجدول")
    status = models.CharField(
        max_length=10, choices=FollowUpStatus.choices, default=FollowUpStatus.PENDING, verbose_name="حالة المتابعة"
    )
    outcome = models.TextField(blank=True, verbose_name="نتيجة المتابعة")
    adherence_note = models.TextField(
        blank=True,
        verbose_name="ملاحظة الالتزام بالخطة العلاجية",
        help_text="يُسجَّل فقط عند إتمام المتابعة فعلياً؛ اختياري.",
    )
    no_show_reason = models.CharField(max_length=255, blank=True, verbose_name="سبب عدم الحضور")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="followups_created",
        verbose_name="جدولها",
    )

    class Meta:
        verbose_name = "متابعة"
        verbose_name_plural = "المتابعات"
        ordering = ["scheduled_date"]
        indexes = [
            models.Index(fields=["status", "scheduled_date"]),
            models.Index(fields=["patient", "scheduled_date"]),
        ]

    def __str__(self):
        return f"متابعة {self.patient} — {self.scheduled_date} ({self.get_status_display()})"

    @property
    def is_overdue(self):
        """
        خاصية مساعدة (وليست حقلاً مخزَّناً) لتحديد ما إذا كانت
        المتابعة متأخرة فعلياً — تُحسَب ديناميكياً من scheduled_date
        وstatus، بدل تخزين حالة منفصلة قد تصبح غير متزامنة مع التاريخ
        الفعلي. تُستخدم في dashboard لاحقاً لعرض "المتابعات المتأخرة"
        (docs/ARCHITECTURE.md عشرة).
        """
        from django.utils import timezone

        return self.status == FollowUpStatus.PENDING and self.scheduled_date < timezone.now().date()
