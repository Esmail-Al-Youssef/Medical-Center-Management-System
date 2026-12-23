"""
منطق أعمال تطبيق appointments: التحقق من التعارض وساعات العمل.

هذا الملف يوفّر **الطبقة الأولى السريعة** من التحقق (فحص Python عادي
قبل محاولة الحفظ، لإعطاء رسالة خطأ عربية واضحة فوراً للمستخدم) —
وليس الحماية النهائية. الحماية النهائية والحاسمة ضد التزامن الحقيقي
هي ExclusionConstraint على مستوى قاعدة البيانات (appointments/models.py،
الدورة 35)، التي ستُطلِق IntegrityError فعلياً إذا نجح طلبان متزامنان
تماماً في تجاوز هذا الفحص هنا (وهو احتمال نادر لكنه ممكن منطقياً،
ولهذا السبب بالتحديد قاعدة البيانات هي الحكم الفاصل النهائي).

منطق مشترك بين المسارين (الفحص هنا، والقيد في قاعدة البيانات) محتفظ
به بسيط ومتوازياً عمداً، تفادياً لتناقض بين الطبقتين.
"""

from django.utils.translation import gettext as _
from django.core.exceptions import ValidationError
from django.db import transaction

from departments.models import Unavailability, WorkSchedule

from .models import ACTIVE_APPOINTMENT_STATUSES, Appointment


def check_doctor_works_at(doctor, date, start_time, end_time, clinic=None):
    """
    يتحقق من أن الطبيب يعمل فعلياً في العيادة المطلوبة ضمن جدول عمله
    المعتاد (WorkSchedule) في هذا اليوم والوقت، وأنه لا توجد فترة
    عدم توفر (Unavailability) تغطي هذا التاريخ — تطبيق مباشر لمتطلب
    "التحقق من ساعات عمل الطبيب" (docs/ARCHITECTURE.md). يرفع ValidationError برسالة عربية واضحة عند الفشل.
    """
    # تحويل weekday بايثون (الاثنين=0) إلى ترميز WorkSchedule.Weekday
    # المعتمد في departments/models.py (الدورة 21: السبت=0)
    python_weekday_to_schedule = {5: 0, 6: 1, 0: 2, 1: 3, 2: 4, 3: 5, 4: 6}
    schedule_weekday = python_weekday_to_schedule[date.weekday()]

    if clinic is not None and not doctor.clinics.filter(pk=clinic.pk, is_active=True).exists():
        raise ValidationError(_("العيادة المختارة غير مرتبطة بالطبيب أو غير نشطة."))

    schedules = WorkSchedule.objects.filter(
        doctor=doctor,
        weekday=schedule_weekday,
        start_time__lte=start_time,
        end_time__gte=end_time,
    )
    if clinic is not None:
        schedules = schedules.filter(clinic=clinic)
    if not schedules.exists():
        raise ValidationError(
            _("الطبيب لا يعمل في هذا الوقت (%(start_time)s–%(end_time)s) وفق جدول عمله المعتمد.") % {"start_time": start_time, "end_time": end_time}
        )

    is_unavailable = Unavailability.objects.filter(
        doctor=doctor, date_from__lte=date, date_to__gte=date
    ).exists()
    if is_unavailable:
        raise ValidationError(_("الطبيب غير متوفر في هذا التاريخ (إجازة أو فترة عدم توفر مسجَّلة)."))


def check_no_overlap_for_doctor(doctor, date, start_time, end_time, exclude_appointment_id=None):
    """
    فحص Python سريع للتعارض (الطبقة الأولى، كما هو موضَّح في docstring
    الملف أعلاه). exclude_appointment_id يُستخدم عند تعديل موعد موجود
    مسبقاً، لتفادي اعتباره متعارضاً مع نفسه.
    """
    overlapping = Appointment.objects.filter(
        doctor=doctor,
        date=date,
        status__in=ACTIVE_APPOINTMENT_STATUSES,
        start_time__lt=end_time,
        end_time__gt=start_time,
    )
    if exclude_appointment_id:
        overlapping = overlapping.exclude(pk=exclude_appointment_id)

    if overlapping.exists():
        raise ValidationError(_("يوجد موعد آخر متعارض زمنياً لهذا الطبيب في نفس التاريخ."))


@transaction.atomic
def book_appointment(*, patient, doctor, clinic, specialty, date, start_time, end_time, created_by):
    """
    نقطة الدخول الموصى بها لحجز موعد جديد برمجياً (تُستخدم من
    appointments/views.py لاحقاً). تُنفَّذ ضمن معاملة (transaction.atomic)
    مع select_for_update على مواعيد الطبيب النشطة في نفس اليوم، لتضييق
    نافذة التزامن قدر الإمكان على مستوى Python — بالإضافة إلى (وليس
    بديلاً عن) ExclusionConstraint في قاعدة البيانات.
    """
    check_doctor_works_at(doctor, date, start_time, end_time, clinic=clinic)

    # select_for_update يقفل صفوف مواعيد هذا الطبيب في هذا التاريخ
    # فعلياً حتى نهاية المعاملة، فيُجبر أي طلب حجز متزامن آخر لنفس
    # الطبيب/اليوم على الانتظار بدل القراءة المتزامنة غير الآمنة —
    # تضييق حقيقي لنافذة التزامن، وليس ديكوراً.
    # ملاحظة تصحيح: QuerySet كسول (lazy) في Django؛ مجرد استدعاء
    # .filter() دون تقييم فعلي (list() هنا) لا يُصدر استعلام SQL ولا
    # يُطبِّق القفل عملياً. list(...) يفرض التقييم الآن، داخل المعاملة،
    # قبل فحص التعارض التالي مباشرة.
    list(
        Appointment.objects.select_for_update().filter(
            doctor=doctor, date=date, status__in=ACTIVE_APPOINTMENT_STATUSES
        )
    )

    check_no_overlap_for_doctor(doctor, date, start_time, end_time)

    if not doctor.specialties.filter(pk=specialty.pk, is_active=True).exists():
        raise ValidationError(_("التخصص المختار غير مرتبط بالطبيب أو غير نشط."))

    appointment = Appointment(
        patient=patient,
        doctor=doctor,
        clinic=clinic,
        specialty=specialty,
        date=date,
        start_time=start_time,
        end_time=end_time,
        created_by=created_by,
    )
    appointment.full_clean(exclude=["created_by"])  # يُفعِّل CheckConstraint المنطقي أيضاً عبر validators، قبل الحفظ النهائي
    appointment.save()
    return appointment
