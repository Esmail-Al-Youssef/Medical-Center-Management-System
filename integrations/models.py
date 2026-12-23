import hashlib
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel

SCOPES = ("appointments:read", "patients:read")
EVENTS = ("appointment.created", "appointment.cancelled", "payment.recorded")


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


class ApiKey(TimeStampedModel):
    """مفتاح للواجهة البرمجية (قراءة فقط). يُعرض نصّه مرة واحدة عند الإنشاء ويُخزَّن مجزّأً."""

    name = models.CharField(max_length=120, verbose_name="اسم الجهة/النظام")
    prefix = models.CharField(max_length=12, unique=True, editable=False, verbose_name="بادئة المفتاح")
    key_hash = models.CharField(max_length=64, editable=False)
    scopes = models.CharField(max_length=200, default="appointments:read", verbose_name="الصلاحيات (مفصولة بفواصل)",
                              help_text="المتاح: appointments:read, patients:read")
    hospital = models.ForeignKey(
        "core.Hospital", on_delete=models.PROTECT, null=True, blank=True, related_name="api_keys",
        verbose_name="المستشفى",
    )
    is_active = models.BooleanField(default=True, verbose_name="فعال")
    last_used_at = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="آخر استخدام")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, editable=False,
                                   related_name="api_keys", verbose_name="أنشأه")

    class Meta:
        verbose_name = "مفتاح API"
        verbose_name_plural = "مفاتيح API"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hospital__isnull=False) | models.Q(is_active=False), name="apikey_active_requires_hospital"
            ),
        ]

    def save(self, *args, **kwargs):
        if self.hospital_id is None and self.is_active:
            raise ValidationError("مفتاح API الفعّال يتطلب مستشفى؛ لا مفاتيح بلا نطاق.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.prefix}…)"

    def has_scope(self, scope):
        return scope in {s.strip() for s in self.scopes.split(",")}

    @classmethod
    def issue(cls, *, name, scopes="appointments:read", created_by=None, hospital=None):
        if hospital is None:
            from core.branches import legacy_compat, sole_hospital

            hospital = sole_hospital() if legacy_compat() else None  # الإسناد التلقائي لوضع التوافق فقط
        if hospital is None:
            raise ValidationError("حدّد المستشفى صراحةً لمفتاح API (لا مفاتيح بلا مستشفى).")
        prefix = secrets.token_hex(4)
        raw = f"mcms_{prefix}_{secrets.token_urlsafe(32)}"
        obj = cls.objects.create(name=name, prefix=prefix, key_hash=_hash(raw), scopes=scopes, created_by=created_by,
                                 hospital=hospital)
        return obj, raw

    @classmethod
    def authenticate(cls, raw):
        parts = (raw or "").split("_", 2)
        if len(parts) != 3 or parts[0] != "mcms":
            return None
        obj = cls.objects.filter(prefix=parts[1], is_active=True).first()
        if obj and secrets.compare_digest(obj.key_hash, _hash(raw)):
            return obj
        return None


class WebhookEndpoint(TimeStampedModel):
    name = models.CharField(max_length=120, verbose_name="الاسم")
    url = models.URLField(max_length=300, verbose_name="العنوان (https)")
    secret = models.CharField(max_length=80, verbose_name="السر المشترك للتوقيع")
    hospital = models.ForeignKey(
        "core.Hospital", on_delete=models.PROTECT, null=True, blank=True, related_name="webhook_endpoints",
        verbose_name="المستشفى",
    )
    events = models.CharField(max_length=200, default=",".join(EVENTS), verbose_name="الأحداث (مفصولة بفواصل)",
                              help_text="المتاح: appointment.created, appointment.cancelled, payment.recorded")
    is_active = models.BooleanField(default=True, verbose_name="فعال")

    class Meta:
        verbose_name = "نقطة Webhook"
        verbose_name_plural = "نقاط Webhook"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hospital__isnull=False) | models.Q(is_active=False), name="webhook_active_requires_hospital"
            ),
        ]

    def save(self, *args, **kwargs):
        if self.hospital_id is None and self.is_active:
            raise ValidationError("نقطة Webhook الفعّالة تتطلب مستشفى.")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    def wants(self, event):
        return event in {e.strip() for e in self.events.split(",")}


class WebhookDelivery(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "بانتظار الإرسال"
        SENT = "SENT", "أُرسل"
        FAILED = "FAILED", "فشل نهائياً"

    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries", verbose_name="النقطة")
    event = models.CharField(max_length=60, verbose_name="الحدث")
    payload = models.JSONField(verbose_name="المحتوى")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True, verbose_name="الحالة")
    attempts = models.PositiveSmallIntegerField(default=0, verbose_name="المحاولات")
    next_attempt_at = models.DateTimeField(null=True, blank=True, verbose_name="المحاولة التالية")
    last_error = models.CharField(max_length=300, blank=True, verbose_name="آخر خطأ")
    delivered_at = models.DateTimeField(null=True, blank=True, verbose_name="وقت التسليم")

    class Meta:
        verbose_name = "عملية تسليم Webhook"
        verbose_name_plural = "عمليات تسليم Webhook"
        ordering = ["-id"]
