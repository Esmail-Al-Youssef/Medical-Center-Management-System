from django.conf import settings
from django.db import models
from core.models import TimeStampedModel

class CheckIn(TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = "WAITING", "بانتظار الفرز"
        TRIAGED = "TRIAGED", "تم الفرز"
        IN_CONSULTATION = "IN_CONSULTATION", "داخل المعاينة"
        COMPLETED = "COMPLETED", "مكتمل"
        CANCELLED = "CANCELLED", "ملغى"
    class Priority(models.TextChoices):
        ROUTINE = "ROUTINE", "عادي"
        URGENT = "URGENT", "عاجل"
        EMERGENCY = "EMERGENCY", "طارئ"

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="checkins", verbose_name="المريض")
    appointment = models.OneToOneField("appointments.Appointment", on_delete=models.PROTECT, null=True, blank=True, related_name="checkin", verbose_name="الموعد")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WAITING, db_index=True, verbose_name="الحالة")
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.ROUTINE, db_index=True, verbose_name="الأولوية")
    chief_complaint = models.CharField(max_length=255, blank=True, verbose_name="سبب المراجعة")
    triage_notes = models.TextField(blank=True, verbose_name="ملاحظات الفرز")
    arrived_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="وقت الوصول")
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="patient_checkins_registered", verbose_name="سجله")
    triaged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="patient_checkins_triaged", verbose_name="أجرى الفرز")
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="checkins", verbose_name="الفرع"
    )

    class Meta:
        ordering = ["-priority", "arrived_at"]
        indexes = [models.Index(fields=["status", "priority", "arrived_at"], name="recept_queue_idx")]
        verbose_name = "تسجيل وصول مريض"
        verbose_name_plural = "سجل الوصول وقائمة الانتظار"

    def __str__(self):
        return f"وصول #{self.pk} - {self.patient}"
