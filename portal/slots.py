"""حساب المواعيد المتاحة للحجز الذاتي من البوابة (يعتمد على WorkSchedule والمواعيد القائمة وفترات عدم التوفر)."""
import datetime

from django.utils import timezone

from appointments.models import ACTIVE_APPOINTMENT_STATUSES, Appointment
from departments.models import Unavailability

BOOKING_HORIZON_DAYS = 14      # أبعد يوم يمكن الحجز له
MIN_LEAD_HOURS = 2             # أقل مهلة قبل الموعد
CANCEL_LEAD_HOURS = 12         # آخر مهلة يستطيع فيها المريض الإلغاء
MAX_ACTIVE_UPCOMING = 3        # أقصى عدد مواعيد قادمة فعّالة للمريض
_PY_TO_SCHEDULE = {5: 0, 6: 1, 0: 2, 1: 3, 2: 4, 3: 5, 4: 6}


def _aware(day, time):
    return timezone.make_aware(datetime.datetime.combine(day, time))


def available_slots(doctor, day, now=None):
    """قائمة (clinic, start_time, end_time) المتاحة لهذا الطبيب في هذا اليوم."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    if day < today or day > today + datetime.timedelta(days=BOOKING_HORIZON_DAYS):
        return []
    if Unavailability.objects.filter(doctor=doctor, date_from__lte=day, date_to__gte=day).exists():
        return []
    duration = datetime.timedelta(minutes=doctor.default_appointment_duration_minutes or 20)
    taken = list(
        Appointment.objects.filter(doctor=doctor, date=day, status__in=ACTIVE_APPOINTMENT_STATUSES)
        .values_list("start_time", "end_time")
    )
    earliest = now + datetime.timedelta(hours=MIN_LEAD_HOURS)
    slots = []
    schedules = doctor.work_schedules.filter(weekday=_PY_TO_SCHEDULE[day.weekday()], clinic__is_active=True).select_related("clinic")
    for schedule in schedules.order_by("start_time"):
        cursor = datetime.datetime.combine(day, schedule.start_time)
        limit = datetime.datetime.combine(day, schedule.end_time)
        while cursor + duration <= limit:
            start, end = cursor.time(), (cursor + duration).time()
            overlaps = any(start < t_end and end > t_start for t_start, t_end in taken)
            if not overlaps and _aware(day, start) >= earliest:
                slots.append((schedule.clinic, start, end))
            cursor += duration
    return slots
