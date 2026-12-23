"""
نموذج تطبيق appointments: الموعد.

هذا من أكثر الملفات حساسية في المشروع (docs/ARCHITECTURE.md:
"لا تفترض أن فحص التعارض في Python وحده يمنع جميع حالات الحجز
المتزامن"؛ docs/ARCHITECTURE.md: "يجب مراعاة التزامن عندما
يحاول مستخدمان الحجز في الوقت نفسه"). لذلك لا نكتفي بفحص Python عادي
(يُضاف أيضاً كطبقة أولى سريعة في appointments/services.py لاحقاً)،
بل نضيف **قيد حقيقي على مستوى قاعدة البيانات نفسها** عبر
ExclusionConstraint الخاص بـPostgreSQL — يعمل فعلياً حتى لو حاول
طلبان متزامنان تماماً (race condition) الحجز لنفس الطبيب في نفس
اللحظة عبر اتصالين مختلفين بقاعدة البيانات في آنٍ واحد.

ملاحظة مراجعة صادقة: محاولة أولى لهذا الملف استخدمت بناء نطاق زمني
(tsrange) مباشرة داخل تعريف ExclusionConstraint عبر دمج/تحويل نوع
(Concat + Cast) لحقلي date وstart_time/end_time. عند مراجعتي لهذا
الكود قبل اعتماده، تبيّن أن هذا الأسلوب غير قياسي وقد لا يُترجَم إلى
SQL صحيح فعلياً، لأن ExclusionConstraint في توثيق Django الرسمي
مصمَّم للعمل مع **حقل نطاق فعلي مخزَّن** (مثل DateTimeRangeField)
وليس تعبيراً مركَّباً وقت التعريف. لذلك استبدلت ذلك بالنمط الموثَّق
رسمياً: حقل time_range (DateTimeRangeField) يُحسَب ويُخزَّن فعلياً
في save() من date+start_time وdate+end_time، ثم يُستخدم هذا الحقل
المخزَّن مباشرة في ExclusionConstraint. هذا هو النمط الذي يعتمده
توثيق Django نفسه لمثل هذه القيود (قسم Exclusion Constraints في
django.contrib.postgres.constraints).

قرار تقني مهم وموثَّق: ExclusionConstraint يتطلب امتداد PostgreSQL
btree_gist مفعَّلاً على مستوى قاعدة البيانات (عبر migration مخصصة
باستخدام BtreeGistExtension من django.contrib.postgres.operations)،
وهو موجود بالفعل في `appointments/migrations/0001_initial.py`
كأول عملية قبل إنشاء جدول المواعيد. يجب التحقق من تطبيقه على قاعدة
PostgreSQL فعلية؛ لا يمكن إثبات فعاليته التشغيلية دون PostgreSQL.
"""
import datetime

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.timezone import make_aware, is_naive

from core.models import TimeStampedModel
from departments.models import Clinic, Doctor, Specialty
from patients.models import Patient


class AppointmentStatus(models.TextChoices):
    SCHEDULED = "SCHEDULED", "مجدول"
    CONFIRMED = "CONFIRMED", "مؤكَّد"
    CANCELLED = "CANCELLED", "ملغى"
    COMPLETED = "COMPLETED", "منتهٍ"
    NO_SHOW = "NO_SHOW", "لم يحضر"


# الحالات التي "تشغل" وقت الطبيب فعلياً وتُحسب في منع التعارض.
# CANCELLED وNO_SHOW وCOMPLETED لا تمنع حجز موعد آخر في نفس الوقت
# لاحقاً (الموعد انتهى أو لم يعد قائماً فعلياً)، بخلاف SCHEDULED
# وCONFIRMED اللذين يعنيان أن الطبيب "محجوز" فعلياً في هذا الوقت.
ACTIVE_APPOINTMENT_STATUSES = [AppointmentStatus.SCHEDULED, AppointmentStatus.CONFIRMED]


class Appointment(TimeStampedModel):
    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="appointments", verbose_name="المريض"
    )
    doctor = models.ForeignKey(
        Doctor, on_delete=models.PROTECT, related_name="appointments", verbose_name="الطبيب"
    )
    clinic = models.ForeignKey(
        Clinic, on_delete=models.PROTECT, related_name="appointments", verbose_name="العيادة"
    )
    specialty = models.ForeignKey(
        Specialty, on_delete=models.PROTECT, related_name="appointments", verbose_name="التخصص"
    )

    date = models.DateField(verbose_name="تاريخ الموعد")
    start_time = models.TimeField(verbose_name="وقت البداية")
    end_time = models.TimeField(verbose_name="وقت النهاية")

    # حقل مشتق ومخزَّن فعلياً (وليس تعبيراً حسابياً وقت الاستعلام)،
    # يُحسَب في save() أدناه من date+start_time وdate+end_time معاً.
    # هذا هو الحقل الذي يستخدمه ExclusionConstraint مباشرة، وفق
    # النمط القياسي الموثَّق رسمياً في Django.
    time_range = DateTimeRangeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="النطاق الزمني (داخلي)",
        help_text="يُحسَب تلقائياً من التاريخ ووقتي البداية والنهاية؛ لا يُعدَّل مباشرة.",
    )

    status = models.CharField(
        max_length=20,
        choices=AppointmentStatus.choices,
        default=AppointmentStatus.SCHEDULED,
        verbose_name="حالة الموعد",
    )
    cancel_reason = models.CharField(max_length=255, blank=True, verbose_name="سبب الإلغاء")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="appointments_booked",
        verbose_name="حجزه",
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="appointments", verbose_name="الفرع"
    )

    class Meta:
        verbose_name = "موعد"
        verbose_name_plural = "المواعيد"
        ordering = ["date", "start_time"]
        indexes = [
            models.Index(fields=["doctor", "date"]),
            models.Index(fields=["patient", "date"]),
        ]
        constraints = [
            # (1) قيد منطقي بسيط: وقت النهاية بعد البداية (نفس نمط
            # WorkSchedule في departments/models.py، الدورة 21).
            models.CheckConstraint(
                check=models.Q(end_time__gt=models.F("start_time")),
                name="appointments_end_after_start",
            ),
            # (2) القيد الحقيقي لمنع التعارض: لا يُسمح لنفس الطبيب
            # بموعدين متداخلين زمنياً طالما كلاهما بحالة "نشطة"
            # (SCHEDULED أو CONFIRMED)، باستخدام الحقل المخزَّن
            # time_range مباشرة (النمط الموثَّق رسمياً)، وليس تعبيراً
            # مركَّباً وقت التعريف.
            ExclusionConstraint(
                name="appointments_no_overlapping_active_per_doctor",
                expressions=[
                    ("doctor", RangeOperators.EQUAL),
                    ("time_range", RangeOperators.OVERLAPS),
                ],
                condition=Q(status__in=ACTIVE_APPOINTMENT_STATUSES),
            ),
        ]

    def __str__(self):
        return f"{self.patient} — {self.doctor} — {self.date} {self.start_time}"

    def _compute_time_range(self):
        start_dt = datetime.datetime.combine(self.date, self.start_time)
        end_dt = datetime.datetime.combine(self.date, self.end_time)
        if is_naive(start_dt):
            start_dt = make_aware(start_dt)
        if is_naive(end_dt):
            end_dt = make_aware(end_dt)
        return (start_dt, end_dt)

    def save(self, *args, **kwargs):
        # نحسب النطاق من الحقول المصدرية. عند استخدام update_fields يجب
        # إدراج time_range معها إذا تغيّر التاريخ أو أحد الوقتين؛ وإلا
        # سيُحفظ التاريخ/الوقت الجديد بينما يبقى النطاق القديم في قاعدة
        # البيانات، ما قد يسمح بتعارض أو يمنع حجزاً صحيحاً.
        if self.date and self.start_time and self.end_time:
            self.time_range = self._compute_time_range()
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                update_fields = set(update_fields)
                if update_fields.intersection({"date", "start_time", "end_time"}):
                    update_fields.add("time_range")
                    kwargs["update_fields"] = update_fields
        super().save(*args, **kwargs)



class VisitFeedback(TimeStampedModel):
    """تقييم المريض لزيارته (مرة واحدة لكل موعد منتهٍ) عبر بوابة المريض."""

    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, related_name="feedback", verbose_name="الموعد")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)], verbose_name="التقييم")
    comment = models.CharField(max_length=500, blank=True, verbose_name="تعليق")

    class Meta:
        verbose_name = "تقييم زيارة"
        verbose_name_plural = "تقييمات الزيارات"

    def __str__(self):
        return f"{self.appointment_id}: {self.rating}/5"
