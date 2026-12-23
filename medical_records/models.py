"""
نماذج تطبيق medical_records: الزيارة الطبية وسجل التدقيق.

يعتمد على appointments (Appointment)، patients (Patient)، departments
(Doctor)، accounts (settings.AUTH_USER_MODEL)، وcore — متوافق مع
سلسلة الاعتماديات في docs/ARCHITECTURE.md (medical_records
أعلى من appointments في السلسلة).

قرار تصميمي موثَّق: العلامات الحيوية (vital signs) كُتبت كحقول
منفصلة صريحة (وليس JSONField، رغم أن docs/ARCHITECTURE.md ذكر
كلا الخيارين)، لأن الحقول الصريحة تتيح فعلياً: (أ) تحقق Django من
النوع والنطاق لكل قيمة (مثال: لا يمكن أن تكون الحرارة نصاً)، و(ب)
فهرسة واستعلام مباشر لاحقاً (مثل "كل المرضى الذين سجَّلوا حمى" دون
فك تشفير JSON)، وكلاهما أهم هنا من المرونة التي يوفّرها JSON لحقل
طبي ثابت البنية نسبياً.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from appointments.models import Appointment
from core.models import TimeStampedModel
from departments.models import Doctor
from patients.models import Patient


class Visit(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="visits", verbose_name="الفرع"
    )
    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="visits", verbose_name="المريض"
    )
    doctor = models.ForeignKey(
        Doctor, on_delete=models.PROTECT, related_name="visits", verbose_name="الطبيب"
    )
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visit",
        verbose_name="الموعد المرتبط",
        help_text="قد تكون الزيارة ناتجة عن موعد محجوز مسبقاً، أو زيارة طارئة بلا موعد سابق.",
    )

    chief_complaint = models.TextField(verbose_name="الشكوى الرئيسية")
    relevant_history = models.TextField(blank=True, verbose_name="التاريخ المرضي ذو الصلة")

    # العلامات الحيوية — حقول صريحة (انظر توثيق القرار أعلى الملف).
    blood_pressure_systolic = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="ضغط الدم الانقباضي"
    )
    blood_pressure_diastolic = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="ضغط الدم الانبساطي"
    )
    heart_rate = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="معدل النبض")
    temperature_celsius = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True, verbose_name="درجة الحرارة (مئوية)"
    )
    weight_kg = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, verbose_name="الوزن (كجم)"
    )
    height_cm = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="الطول (سم)"
    )

    examination = models.TextField(blank=True, verbose_name="الفحص السريري")
    diagnosis = models.TextField(verbose_name="التشخيص")
    treatment_plan = models.TextField(blank=True, verbose_name="الخطة العلاجية")
    prescription = models.TextField(blank=True, verbose_name="الوصفة الطبية")
    notes = models.TextField(blank=True, verbose_name="ملاحظات إضافية")

    class Meta:
        verbose_name = "زيارة طبية"
        verbose_name_plural = "الزيارات الطبية"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["patient", "-created_at"]),
            models.Index(fields=["doctor", "-created_at"]),
        ]

    def __str__(self):
        return f"زيارة {self.patient} — {self.doctor} — {self.created_at:%Y-%m-%d}"


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("سجل التدقيق للإضافة فقط.")

    def delete(self):
        raise ValidationError("سجل التدقيق للإضافة فقط.")


class AuditLog(TimeStampedModel):
    """
    سجل تدقيق للعمليات الحساسة على السجلات الطبية — تطبيق مباشر
    لمتطلب "حفظ سجل التدقيق للعمليات الحساسة" (انظر docs/ARCHITECTURE.md).

    تصميم عام ومرن (model_name + object_id نصّياً، بدل
    GenericForeignKey من contenttypes) عمداً: يبقي هذا السجل بسيطاً
    وقابلاً للاستخدام من أي تطبيق لاحقاً (referrals، billing) دون
    اعتماد إضافي على framework contenttypes في هذه المرحلة المبكرة؛
    إن احتاج المشروع لاحقاً استعلامات معقدة عبر GenericForeignKey
    فعلياً، يُعاد النظر في هذا القرار صراحة وقتها.
    """

    class Action(models.TextChoices):
        CREATE = "CREATE", "إنشاء"
        UPDATE = "UPDATE", "تعديل"
        DELETE = "DELETE", "حذف"
        VIEW = "VIEW", "عرض"
        PASSWORD = "PASSWORD", "عملية كلمة مرور"

    model_name = models.CharField(max_length=100, verbose_name="اسم النموذج")
    object_id = models.CharField(max_length=50, verbose_name="معرِّف السجل")
    action = models.CharField(max_length=10, choices=Action.choices, verbose_name="الإجراء")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="audit_logs",
        verbose_name="نفَّذه",
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="عنوان IP")
    # نطاق المستشفى/الفرع: يُشتق من عضوية المنفِّذ عند الحفظ إن لم يُمرَّر صراحةً؛ يبقى فارغاً للسجلات القديمة التي لا يمكن تحديد مستشفاها بيقين.
    hospital = models.ForeignKey("core.Hospital", null=True, blank=True, on_delete=models.PROTECT, related_name="+", verbose_name="المستشفى")
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="+", verbose_name="الفرع")
    outcome = models.CharField(max_length=10, default="OK", verbose_name="النتيجة")  # OK | DENIED | ERROR
    details = models.TextField(
        blank=True,
        verbose_name="تفاصيل إضافية",
        help_text="وصف مختصر للتغيير؛ لا يجب أن يحتوي بيانات طبية حساسة كاملة، وفق قاعدة عدم تسجيل معلومات حساسة في السجلات دون ضرورة.",
    )

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        verbose_name = "سجل تدقيق"
        verbose_name_plural = "سجلات التدقيق"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["model_name", "object_id"]),
            models.Index(fields=["created_at"], name="audit_created_idx"),  # شاشة سجل النشاط ترتّب بالأحدث
            models.Index(fields=["hospital", "created_at"], name="audit_hospital_created_idx"),
            models.Index(fields=["hospital", "model_name"], name="audit_hospital_model_idx"),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("سجل التدقيق للإضافة فقط: لا يُعدَّل.")
        if self.hospital_id is None and self.branch_id:
            self.hospital_id = self.branch.hospital_id
        if self.hospital_id is None and self.performed_by_id:
            from core.branches import user_hospital

            hospital = user_hospital(self.performed_by)
            self.hospital_id = hospital.pk if hospital is not None else None
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("سجل التدقيق للإضافة فقط: لا يُحذف.")

    def __str__(self):
        return f"{self.get_action_display()} — {self.model_name}#{self.object_id} — {self.created_at:%Y-%m-%d %H:%M}"


class VitalSigns(TimeStampedModel):
    """قياسات تمريضية مرتبطة بزيارة محددة مع توثيق من أدخلها."""

    visit = models.ForeignKey(Visit, on_delete=models.PROTECT, related_name="vital_signs_records", verbose_name="الزيارة")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="vital_signs_recorded", verbose_name="الممرض المسجل")
    blood_pressure_systolic = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="ضغط الدم الانقباضي")
    blood_pressure_diastolic = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="ضغط الدم الانبساطي")
    heart_rate = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="النبض/دقيقة")
    temperature_celsius = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True, verbose_name="الحرارة °م")
    respiratory_rate = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="معدل التنفس/دقيقة")
    oxygen_saturation = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="تشبع الأكسجين %")
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, verbose_name="الوزن كغ")
    height_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="الطول سم")
    note = models.TextField(blank=True, verbose_name="ملاحظة تمريضية")

    class Meta:
        verbose_name = "قياس علامات حيوية"
        verbose_name_plural = "قياسات العلامات الحيوية"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                check=(models.Q(blood_pressure_systolic__isnull=True) | models.Q(blood_pressure_diastolic__isnull=True) | models.Q(blood_pressure_systolic__gt=models.F("blood_pressure_diastolic"))),
                name="medical_vitals_systolic_gt_diastolic",
            ),
            models.CheckConstraint(
                check=(models.Q(oxygen_saturation__isnull=True) | models.Q(oxygen_saturation__lte=100)),
                name="medical_vitals_spo2_lte_100",
            ),
        ]

    def __str__(self):
        return f"علامات حيوية للزيارة #{self.visit_id} — {self.created_at:%Y-%m-%d %H:%M}"
