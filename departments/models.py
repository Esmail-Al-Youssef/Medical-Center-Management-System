"""
نماذج تطبيق departments: التخصصات، العيادات، الأطباء، جداول العمل،
فترات عدم التوفر، والممرضون.

يعتمد هذا التطبيق على accounts (settings.AUTH_USER_MODEL) وcore
(TimeStampedModel) فقط، تماشياً مع سلسلة الاعتماديات أحادية الاتجاه
المعتمدة في docs/ARCHITECTURE.md. لا يستورد أي شيء من
patients أو appointments أو ما بعدهما.
"""
from django.conf import settings
from django.db import models

from core.branches import catalog_manager
from core.models import TimeStampedModel


class Specialty(TimeStampedModel):
    """
    التخصص الطبي. البنية مصمَّمة لتكون قابلة لإضافة تخصصات جديدة
    مستقبلاً دون إعادة بناء المشروع (متطلب صريح في
    docs/ARCHITECTURE.md.3) — ببساطة عبر إضافة سجل جديد، لا
    عبر تعديل الكود.
    """

    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="specialties", verbose_name="الفرع"
    )
    name = models.CharField(max_length=100, verbose_name="اسم التخصص")
    description = models.TextField(blank=True, verbose_name="وصف التخصص")
    is_active = models.BooleanField(default=True, verbose_name="تخصص نشط")

    objects = catalog_manager()

    class Meta:
        verbose_name = "تخصص طبي"
        verbose_name_plural = "التخصصات الطبية"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["branch", "name"], name="uniq_specialty_branch_name")]

    def __str__(self):
        return self.name


class Clinic(TimeStampedModel):
    """العيادة الفيزيائية ضمن المركز الطبي (قد تستضيف أكثر من تخصص وأكثر من طبيب)."""
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="clinics", verbose_name="الفرع"
    )

    name = models.CharField(max_length=100, verbose_name="اسم العيادة")
    location = models.CharField(max_length=200, blank=True, verbose_name="الموقع داخل المركز")
    is_active = models.BooleanField(default=True, verbose_name="عيادة نشطة")

    class Meta:
        verbose_name = "عيادة"
        verbose_name_plural = "العيادات"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["branch", "name"], name="uniq_clinic_branch_name")]

    def __str__(self):
        return self.name


class Doctor(TimeStampedModel):
    """
    ملف الطبيب. يرتبط بمستخدم واحد فقط (OneToOneField إلى
    settings.AUTH_USER_MODEL وليس استيراداً مباشراً لـaccounts.User،
    وفق ممارسة Django الموصى بها رسمياً لتفادي استيراد دائري عند
    تخصيص نموذج المستخدم). الربط بالتخصصات والعيادات عبر M2M لأن
    طبيباً واحداً قد يعمل في أكثر من تخصص (نادر لكن ممكن، مثل طبيب
    باطني له اهتمام فرعي بالقلب) وأكثر من عيادة.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="doctor_profile",
        verbose_name="حساب المستخدم",
    )
    specialties = models.ManyToManyField(
        Specialty, related_name="doctors", verbose_name="التخصصات"
    )
    clinics = models.ManyToManyField(Clinic, related_name="doctors", verbose_name="العيادات")
    license_number = models.CharField(
        max_length=50, unique=True, verbose_name="رقم الترخيص الطبي"
    )
    default_appointment_duration_minutes = models.PositiveSmallIntegerField(
        default=20,
        verbose_name="المدة الافتراضية للموعد (دقيقة)",
        help_text="تُستخدم كقيمة مبدئية عند حجز موعد جديد لهذا الطبيب في تطبيق appointments لاحقاً.",
    )

    class Meta:
        verbose_name = "طبيب"
        verbose_name_plural = "الأطباء"

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class Nurse(TimeStampedModel):
    """ملف الممرض، مرتبط بمستخدم واحد وعيادة/أكثر."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="nurse_profile",
        verbose_name="حساب المستخدم",
    )
    clinics = models.ManyToManyField(Clinic, related_name="nurses", verbose_name="العيادات")

    class Meta:
        verbose_name = "ممرض"
        verbose_name_plural = "الممرضون"

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class WorkSchedule(TimeStampedModel):
    """
    جدول عمل أسبوعي متكرر للطبيب ضمن عيادة محددة (يوم الأسبوع + وقت
    البداية والنهاية). يُستخدم من تطبيق appointments لاحقاً للتحقق
    من توفر الطبيب عند الحجز — القيود الفعلية لمنع التعارض (مثل
    select_for_update) ستُكتب هناك، وليس هنا؛ هذا النموذج يوفّر
    فقط بيانات "ساعات العمل المعتادة".
    """

    class Weekday(models.IntegerChoices):
        SATURDAY = 0, "السبت"
        SUNDAY = 1, "الأحد"
        MONDAY = 2, "الاثنين"
        TUESDAY = 3, "الثلاثاء"
        WEDNESDAY = 4, "الأربعاء"
        THURSDAY = 5, "الخميس"
        FRIDAY = 6, "الجمعة"

    doctor = models.ForeignKey(
        Doctor, on_delete=models.CASCADE, related_name="work_schedules", verbose_name="الطبيب"
    )
    clinic = models.ForeignKey(
        Clinic, on_delete=models.CASCADE, related_name="work_schedules", verbose_name="العيادة"
    )
    weekday = models.IntegerField(choices=Weekday.choices, verbose_name="يوم الأسبوع")
    start_time = models.TimeField(verbose_name="وقت البداية")
    end_time = models.TimeField(verbose_name="وقت النهاية")

    class Meta:
        verbose_name = "جدول عمل"
        verbose_name_plural = "جداول العمل"
        ordering = ["weekday", "start_time"]
        constraints = [
            # يمنع إدخال جدول عمل بوقت نهاية قبل أو يساوي وقت البداية
            # على مستوى قاعدة البيانات فعلياً، وليس فقط في الفورم
            # (وفق قاعدة: "لا تعتمد على التحقق في الواجهة وحدها").
            models.CheckConstraint(
                check=models.Q(end_time__gt=models.F("start_time")),
                name="departments_workschedule_end_after_start",
            )
        ]

    def __str__(self):
        return f"{self.doctor} — {self.get_weekday_display()} ({self.start_time}–{self.end_time})"


class Unavailability(TimeStampedModel):
    """فترة عدم توفر استثنائية للطبيب (إجازة، مؤتمر، إلخ) تتجاوز WorkSchedule المعتاد."""

    doctor = models.ForeignKey(
        Doctor, on_delete=models.CASCADE, related_name="unavailabilities", verbose_name="الطبيب"
    )
    date_from = models.DateField(verbose_name="من تاريخ")
    date_to = models.DateField(verbose_name="إلى تاريخ")
    reason = models.CharField(max_length=200, blank=True, verbose_name="السبب")

    class Meta:
        verbose_name = "فترة عدم توفر"
        verbose_name_plural = "فترات عدم التوفر"
        ordering = ["-date_from"]
        constraints = [
            models.CheckConstraint(
                check=models.Q(date_to__gte=models.F("date_from")),
                name="departments_unavailability_end_after_start",
            )
        ]

    def __str__(self):
        return f"{self.doctor} — {self.date_from} إلى {self.date_to}"
