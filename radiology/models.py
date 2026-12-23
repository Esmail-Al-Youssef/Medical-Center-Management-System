from django.conf import settings
from django.db import models
from core.models import TimeStampedModel
from .validators import (
    validate_radiology_extension,
    validate_radiology_file_size,
    validate_radiology_file_content,
)

class RadiologyOrder(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="radiology_orders", verbose_name="الفرع"
    )
    class Modality(models.TextChoices):
        XRAY = "XRAY", "أشعة سينية"
        ULTRASOUND = "ULTRASOUND", "إيكو / موجات فوق صوتية"
        CT = "CT", "طبقي محوري"
        MRI = "MRI", "رنين مغناطيسي"
        OTHER = "OTHER", "أخرى"
    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "مطلوب"
        IN_PROGRESS = "IN_PROGRESS", "قيد التنفيذ"
        COMPLETED = "COMPLETED", "مكتمل"
        CANCELLED = "CANCELLED", "ملغى"

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="radiology_orders", verbose_name="المريض")
    visit = models.ForeignKey("medical_records.Visit", on_delete=models.PROTECT, null=True, blank=True, related_name="radiology_orders", verbose_name="الزيارة")
    modality = models.CharField(max_length=12, choices=Modality.choices, db_index=True, verbose_name="نوع التصوير")
    body_site = models.CharField(max_length=160, verbose_name="موضع التصوير")
    clinical_indication = models.TextField(verbose_name="الاستطباب السريري")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED, db_index=True, verbose_name="الحالة")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="radiology_orders_requested", verbose_name="طلبه")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="radiology_orders_assigned", verbose_name="الفني المسؤول")
    report = models.TextField(blank=True, verbose_name="تقرير الأشعة")
    image_file = models.FileField(upload_to="radiology/%Y/%m/", null=True, blank=True, validators=[validate_radiology_extension, validate_radiology_file_size, validate_radiology_file_content], verbose_name="ملف الصورة أو التقرير")
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="radiology_orders_completed", verbose_name="اعتمد النتيجة")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="وقت الإكمال")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="rad_status_created_idx"), models.Index(fields=["patient", "created_at"], name="rad_patient_created_idx")]
        verbose_name = "طلب أشعة"
        verbose_name_plural = "طلبات الأشعة"

    def __str__(self):
        return f"طلب أشعة #{self.pk} - {self.patient}"
