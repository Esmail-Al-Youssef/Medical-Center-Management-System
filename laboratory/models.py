from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.branches import catalog_manager
from core.models import TimeStampedModel
from departments.models import Doctor
from patients.models import Patient


class LabTest(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="lab_tests", verbose_name="الفرع"
    )
    code = models.CharField(max_length=30, verbose_name="رمز التحليل")
    name = models.CharField(max_length=160, verbose_name="اسم التحليل")
    specimen = models.CharField(max_length=100, blank=True, verbose_name="نوع العينة")
    unit = models.CharField(max_length=40, blank=True, verbose_name="وحدة القياس")
    reference_range = models.CharField(max_length=120, blank=True, verbose_name="المجال المرجعي")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)], verbose_name="السعر")
    is_active = models.BooleanField(default=True, verbose_name="نشط")

    objects = catalog_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "تحليل مخبري"
        verbose_name_plural = "التحاليل المخبرية"
        constraints = [
            models.UniqueConstraint(fields=["branch", "code"], name="uniq_labtest_branch_code"),
            models.UniqueConstraint(fields=["branch", "name"], name="uniq_labtest_branch_name"),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class LabOrder(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="lab_orders", verbose_name="الفرع"
    )
    class Priority(models.TextChoices):
        ROUTINE = "ROUTINE", "عادي"
        URGENT = "URGENT", "مستعجل"
        STAT = "STAT", "طارئ جداً"

    class Status(models.TextChoices):
        ORDERED = "ORDERED", "بانتظار سحب العينة"
        COLLECTED = "COLLECTED", "تم سحب العينة"
        PROCESSING = "PROCESSING", "قيد التحليل"
        PARTIAL = "PARTIAL", "نتائج جزئية"
        COMPLETED = "COMPLETED", "مكتمل"
        CANCELLED = "CANCELLED", "ملغى"

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="lab_orders", verbose_name="المريض")
    visit = models.ForeignKey("medical_records.Visit", on_delete=models.SET_NULL, null=True, blank=True, related_name="lab_orders", verbose_name="الزيارة")
    ordered_by = models.ForeignKey(Doctor, on_delete=models.PROTECT, null=True, blank=True, related_name="lab_orders", verbose_name="الطبيب الطالب")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_lab_orders", verbose_name="أنشأ الطلب")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.ROUTINE, verbose_name="الأولوية")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ORDERED, db_index=True, verbose_name="الحالة")
    clinical_notes = models.TextField(blank=True, verbose_name="ملاحظات سريرية")
    collected_at = models.DateTimeField(null=True, blank=True, verbose_name="وقت سحب العينة")
    invoice = models.OneToOneField(
        "billing.Invoice", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="laboratory_order", verbose_name="الفاتورة المرتبطة",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["patient", "status"], name="laboratory_patient_status_idx"), models.Index(fields=["ordered_by", "created_at"], name="laboratory_doctor_created_idx")]
        verbose_name = "طلب تحليل"
        verbose_name_plural = "طلبات التحاليل"

    def __str__(self):
        return f"طلب #{self.pk} - {self.patient}"

    def refresh_status(self):
        items = list(self.items.values_list("status", flat=True))
        if not items or self.status == self.Status.CANCELLED:
            return
        if all(s == LabOrderItem.Status.VERIFIED for s in items):
            self.status = self.Status.COMPLETED
        elif any(s in (LabOrderItem.Status.RESULTED, LabOrderItem.Status.VERIFIED) for s in items):
            self.status = self.Status.PARTIAL
        elif self.collected_at:
            self.status = self.Status.PROCESSING
        else:
            self.status = self.Status.ORDERED
        self.save(update_fields=["status", "updated_at"])


class LabOrderItem(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "بانتظار النتيجة"
        RESULTED = "RESULTED", "أُدخلت النتيجة"
        VERIFIED = "VERIFIED", "تم اعتماد النتيجة"

    order = models.ForeignKey(LabOrder, on_delete=models.CASCADE, related_name="items", verbose_name="طلب التحليل")
    test = models.ForeignKey(LabTest, on_delete=models.PROTECT, related_name="order_items", verbose_name="التحليل")
    result_value = models.CharField(max_length=200, blank=True, verbose_name="النتيجة")
    unit_snapshot = models.CharField(max_length=40, blank=True, verbose_name="وحدة القياس وقت الطلب")
    reference_range_snapshot = models.CharField(max_length=120, blank=True, verbose_name="المجال المرجعي وقت الطلب")
    price_snapshot = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="السعر وقت الطلب")
    result_notes = models.TextField(blank=True, verbose_name="ملاحظات النتيجة")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, verbose_name="حالة النتيجة")
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="entered_lab_results", verbose_name="أدخل النتيجة")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="verified_lab_results", verbose_name="اعتمد النتيجة")
    verified_at = models.DateTimeField(null=True, blank=True, verbose_name="وقت الاعتماد")

    class Meta:
        ordering = ["test__name"]
        constraints = [models.UniqueConstraint(fields=["order", "test"], name="lab_order_test_unique")]
        verbose_name = "عنصر طلب مخبري"
        verbose_name_plural = "عناصر الطلبات المخبرية"

    def save(self, *args, **kwargs):
        if self.test_id:
            if not self.unit_snapshot:
                self.unit_snapshot = self.test.unit
            if not self.reference_range_snapshot:
                self.reference_range_snapshot = self.test.reference_range
            if self.price_snapshot is None:
                self.price_snapshot = self.test.price
        super().save(*args, **kwargs)
