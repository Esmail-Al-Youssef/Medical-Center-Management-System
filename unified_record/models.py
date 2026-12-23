"""
السجل الطبي الموحّد (المرحلة 4).

- المعلومات الطبية المشتركة بين المستشفيات «مدخلات سريرية منظَّمة» يكتبها طبيب في مستشفاه (ClinicalEntry)،
  ولا تُشارك الحقول الحرة القديمة (allergies/chronic_conditions) لأنها غير موثَّقة المصدر.
- المشاركة بموافقة (MedicalConsent): نطاق + غرض + مستشفى مستلم + تواريخ + قابلة للسحب.
- الطوارئ (BreakGlassEvent): وصول محدود بزمن وسبب، يُراجع لاحقاً.
- التصحيح لا يمحو: مدخل جديد يحلّ محل القديم (supersedes) والقديم يبقى مع سبب.
- أربعة سجلات للإضافة فقط، منفصلة: الوصول، الموافقات، الطوارئ، التغييرات.
"""
import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel

BREAK_GLASS_HOURS = 2


class Scope(models.TextChoices):
    ALLERGIES = "ALLERGIES", "الحساسية"
    CHRONIC = "CHRONIC", "الأمراض المزمنة"
    MEDICATIONS = "MEDICATIONS", "الأدوية الحالية"


class Purpose(models.TextChoices):
    CONTINUITY = "CONTINUITY", "استمرارية الرعاية"
    REFERRAL = "REFERRAL", "تحويل طبي"
    SECOND_OPINION = "SECOND_OPINION", "رأي طبي ثانٍ"


class ConsentMethod(models.TextChoices):
    WRITTEN = "WRITTEN", "موافقة خطية موقّعة"
    VERBAL = "VERBAL", "موافقة شفهية موثَّقة"
    GUARDIAN = "GUARDIAN", "موافقة ولي الأمر"


class MedicalConsent(TimeStampedModel):
    identity = models.ForeignKey("patients.PatientIdentity", on_delete=models.PROTECT, related_name="consents", verbose_name="الهوية")
    from_hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="consents_given", verbose_name="المستشفى المصدر")
    to_hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="consents_received", verbose_name="المستشفى المستلم")
    scopes = models.CharField(max_length=120, verbose_name="النطاق (مفصول بفواصل)")
    purpose = models.CharField(max_length=20, choices=Purpose.choices, verbose_name="الغرض")
    method = models.CharField(max_length=10, choices=ConsentMethod.choices, verbose_name="طريقة أخذ الموافقة")
    guardian_name = models.CharField(max_length=150, blank=True, verbose_name="اسم ولي الأمر")
    valid_from = models.DateField(verbose_name="تبدأ في")
    valid_to = models.DateField(verbose_name="تنتهي في")
    captured_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    withdrawn_at = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="سُحبت في")
    withdrawn_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "موافقة مشاركة"
        verbose_name_plural = "موافقات المشاركة"
        constraints = [
            models.CheckConstraint(condition=models.Q(valid_to__gte=models.F("valid_from")), name="unified_consent_dates_ordered"),
            models.CheckConstraint(condition=~models.Q(from_hospital=models.F("to_hospital")), name="unified_consent_distinct_hospitals"),
        ]

    def scope_list(self):
        return {s.strip() for s in self.scopes.split(",") if s.strip()}

    def scope_display(self):
        labels = dict(Scope.choices)
        return [labels[s] for s in sorted(self.scope_list()) if s in labels]

    def is_active(self, on=None):
        on = on or timezone.localdate()
        return self.withdrawn_at is None and self.valid_from <= on <= self.valid_to


class EntryKind(models.TextChoices):
    ALLERGY = "ALLERGY", "حساسية"
    CHRONIC = "CHRONIC", "مرض مزمن"
    MEDICATION = "MEDICATION", "دواء حالي"


KIND_SCOPE = {EntryKind.ALLERGY: Scope.ALLERGIES, EntryKind.CHRONIC: Scope.CHRONIC, EntryKind.MEDICATION: Scope.MEDICATIONS}


class EntryStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "ساري"
    SUPERSEDED = "SUPERSEDED", "حلّ محله تصحيح"
    ENTERED_IN_ERROR = "ERROR", "أُدخل بالخطأ"


class ClinicalEntry(TimeStampedModel):
    identity = models.ForeignKey("patients.PatientIdentity", on_delete=models.PROTECT, related_name="clinical_entries", verbose_name="الهوية")
    source_hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="clinical_entries", verbose_name="مستشفى المصدر")
    source_patient = models.ForeignKey("patients.Patient", null=True, blank=True, on_delete=models.PROTECT, related_name="clinical_entries", verbose_name="ملف المصدر")
    kind = models.CharField(max_length=12, choices=EntryKind.choices, verbose_name="النوع")
    text = models.CharField(max_length=255, verbose_name="الوصف")
    severity = models.CharField(max_length=40, blank=True, verbose_name="الشدة")
    status = models.CharField(max_length=12, choices=EntryStatus.choices, default=EntryStatus.ACTIVE, verbose_name="الحالة")
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    supersedes = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="superseded_by", editable=False)
    correction_reason = models.CharField(max_length=255, blank=True, verbose_name="سبب التصحيح")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "مدخل سريري"
        verbose_name_plural = "المدخلات السريرية"

    @property
    def scope(self):
        return KIND_SCOPE[self.kind]


class BreakGlassEvent(TimeStampedModel):
    identity = models.ForeignKey("patients.PatientIdentity", on_delete=models.PROTECT, related_name="break_glass_events")
    hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="break_glass_events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField(max_length=255, verbose_name="سبب الطوارئ")
    expires_at = models.DateTimeField()
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def is_open(self, now=None):
        return (now or timezone.now()) <= self.expires_at

    @staticmethod
    def default_expiry():
        from django.conf import settings

        return timezone.now() + datetime.timedelta(hours=int(getattr(settings, "MCMS_BREAK_GLASS_HOURS", BREAK_GLASS_HOURS)))


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("السجل للإضافة فقط.")

    def delete(self):
        raise ValidationError("السجل للإضافة فقط.")


class AppendOnlyLog(models.Model):
    hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="+")
    identity = models.ForeignKey("patients.PatientIdentity", on_delete=models.PROTECT, related_name="+")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    details = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(default=timezone.now, editable=False)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True
        ordering = ["-at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("السجل للإضافة فقط.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("السجل للإضافة فقط.")


class AccessLog(AppendOnlyLog):
    """من اطّلع على معلومات مشتركة، ولأي غرض، وعبر موافقة أم طوارئ."""

    via = models.CharField(max_length=12)  # OWN / CONSENT / BREAK_GLASS
    purpose = models.CharField(max_length=20, blank=True)
    entries_count = models.PositiveIntegerField(default=0)


class ConsentLog(AppendOnlyLog):
    consent = models.ForeignKey(MedicalConsent, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=12)  # GRANTED / WITHDRAWN


class BreakGlassLog(AppendOnlyLog):
    event = models.ForeignKey(BreakGlassEvent, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=12)  # OPENED / REVIEWED


class ChangeLog(AppendOnlyLog):
    entry = models.ForeignKey(ClinicalEntry, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=16)  # CREATED / CORRECTED / ERROR


class IdentityLinkEvent(AppendOnlyLog):
    """سجل ربط/فكّ ربط الهوية الموحّدة (للإضافة فقط): من نفّذ، من أي مستشفى إلى أي مستشفى، وبأي أساس تحقق وموافقة.
    `identity` = الهوية بعد العملية؛ `from_identity` = الهوية قبلها. لا تتضمن بيانات طبية."""

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=8)  # LINK / UNLINK
    from_identity = models.ForeignKey("patients.PatientIdentity", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    source_hospital = models.ForeignKey("core.Hospital", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    verification_basis = models.CharField(max_length=20, blank=True)
    consent_basis = models.CharField(max_length=255, blank=True)
